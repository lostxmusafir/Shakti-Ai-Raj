"""The rows of the person's own file that an answer was worked out from.

The query behind an answer is turned back into "every row it read": same tables and
conditions, without the grouping, ordering and limit. Works on any schema.
"""
import copy
import json
import os
import threading
from collections import OrderedDict
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import duckdb

from app.ai.planning.schemas import AnalysisPlan, Condition, DatasetRef
from app.analysis.execution.compiler import QueryCompiler, escape_identifier
from app.analysis.execution.duckdb_engine import DuckDBEngine
from app.analysis.execution.sanitizer import SQLSanitizer
from app.models.file import StoredFile

ROW_NUMBER = "__row"
MAX_PAGE = 200
MAX_GROUPS = 200

# Scrolling asks for many pages of the same data, so the last few loaded tables stay open.
_open: "OrderedDict[tuple, duckdb.DuckDBPyConnection]" = OrderedDict()
_open_lock = threading.Lock()
_MAX_OPEN = 2

_WORDS = {
    "equals": "is", "not_equals": "is not", "greater_than": "above", "less_than": "below",
    "greater_than_or_equal": "at least", "less_than_or_equal": "at most", "in": "is one of",
    "not_in": "is none of", "contains": "contains", "not_contains": "does not contain",
    "is_null": "is empty", "is_not_null": "is filled in",
}


def _connection(datasets: List[DatasetRef], files_map: Dict[str, StoredFile], paths: Dict[str, str]):
    key = tuple((ds.alias, paths[ds.file_id], os.path.getmtime(paths[ds.file_id])) for ds in datasets)
    with _open_lock:
        con = _open.get(key)
        if con is None:
            con = DuckDBEngine.connect(datasets, files_map, paths, row_numbers=ROW_NUMBER)
            _open[key] = con
            while len(_open) > _MAX_OPEN:
                # Not closed here: another request may still be reading from it.
                _open.popitem(last=False)
        _open.move_to_end(key)
        return con.cursor()


def _describe(condition: Condition) -> str:
    if condition.operator == "date_range" and isinstance(condition.value, dict):
        return f"{condition.column} from {condition.value.get('start')} until {condition.value.get('end')}"
    words = _WORDS.get(condition.operator, condition.operator.replace("_", " "))
    if condition.operator in ("is_null", "is_not_null"):
        return f"{condition.column} {words}"
    value = ", ".join(map(str, condition.value)) if isinstance(condition.value, (list, tuple)) else condition.value
    return f"{condition.column} {words} {value}"


def _nodes(tree: Any):
    if isinstance(tree, dict):
        yield tree
        for value in tree.values():
            yield from _nodes(value)
    elif isinstance(tree, list):
        for value in tree:
            yield from _nodes(value)


def _plain_tables(table: Any) -> bool:
    if not isinstance(table, dict):
        return False
    if table.get("type") == "JOIN":
        return _plain_tables(table.get("left")) and _plain_tables(table.get("right"))
    return table.get("type") == "BASE_TABLE"


class _Source:
    """SQL for the rows read, with one hidden column for each thing the result is grouped by."""

    def __init__(
        self,
        sql: str,
        params: Optional[List[Any]] = None,
        groups: Optional[List[Tuple[str, str]]] = None,
        used: Optional[set] = None,
        conditions: Optional[List[str]] = None,
        narrowed: bool = False,
    ):
        self.sql = sql
        self.params = params or []
        self.groups = groups or []  # (hidden column, column in the result)
        self.used = used or set()
        self.conditions = conditions or []
        self.narrowed = narrowed


def _from_plan(plan: AnalysisPlan) -> _Source:
    bare = plan.model_copy(deep=True)
    bare.group_by, bare.aggregations, bare.having, bare.sort, bare.limit = [], [], [], [], None
    sql, params = QueryCompiler.compile(bare)
    hidden = [(f"__g{index}", column) for index, column in enumerate(plan.group_by)]
    if hidden:
        extra = ", ".join(f"{escape_identifier(column)} AS {name}" for name, column in hidden)
        sql = sql.replace("SELECT *", f"SELECT *, {extra}", 1)
    used = {*plan.group_by, *(item.column for item in plan.filters), *(item.column for item in plan.sort)}
    used |= {item.column for item in plan.aggregations if item.column}
    used |= {item.filter_condition.column for item in plan.aggregations if isinstance(item.filter_condition, Condition)}
    return _Source(sql, params, hidden, used, [_describe(item) for item in plan.filters], bool(plan.filters))


def _same(left: Any, right: Any) -> bool:
    def strip(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: strip(v) for k, v in value.items() if k not in ("alias", "query_location", "query_location_length")}
        return [strip(item) for item in value] if isinstance(value, list) else value

    return strip(left) == strip(right)


def _from_sql(con, sql: str, columns: List[str]) -> _Source:
    """Rewrite a written query through DuckDB's own parser. Raises when its shape cannot be undone."""

    def parse(text: str) -> Dict[str, Any]:
        return json.loads(con.execute("SELECT json_serialize_sql(?::VARCHAR)", [text]).fetchone()[0])

    tree = parse(sql)
    star = parse("SELECT * FROM t")["statements"][0]["node"]["select_list"][0]
    top = tree["statements"][0]["node"]
    used = {
        str(node["column_names"][-1])
        for node in _nodes(top)
        if node.get("class") == "COLUMN_REF" and node.get("column_names")
    }
    simple = (
        top.get("type") == "SELECT_NODE"
        and not (top.get("cte_map") or {}).get("map")
        and _plain_tables(top.get("from_table"))
    )
    node = top
    if not simple:
        inner = [item for item in _nodes(top) if item.get("type") == "SELECT_NODE" and _plain_tables(item.get("from_table"))]
        # A query reading its own intermediate tables looks plain too; only a real dataset is wanted.
        own = {str(item.get("key", "")).lower() for item in (top.get("cte_map") or {}).get("map", [])}
        inner = [item for item in inner if str(item["from_table"].get("table_name", "")).lower() not in own]
        if len(inner) != 1:
            raise ValueError("The query reads its data in more than one place")
        node = inner[0]

    selected = node["select_list"]
    groups: List[Tuple[str, str]] = []
    hidden = []
    if simple and not any(item.get("class") == "STAR" for item in selected):
        for expression in node.get("group_expressions") or []:
            position = None
            if expression.get("class") == "CONSTANT":
                position = int(expression["literal"]["text"]) - 1
            else:
                names = expression.get("column_names") or []
                for index, item in enumerate(selected):
                    if _same(item, expression) or (len(names) == 1 and item.get("alias") and item["alias"] == names[0]):
                        position = index
                        break
            if position is None or position >= min(len(selected), len(columns)):
                continue
            item = copy.deepcopy(selected[position])
            item["alias"] = f"__g{len(hidden)}"
            groups.append((item["alias"], columns[position]))
            hidden.append(item)

    source = copy.deepcopy(node)
    source.update(
        select_list=[star, *hidden], group_expressions=[], group_sets=[], having=None, qualify=None,
        modifiers=[], aggregate_handling="STANDARD_HANDLING",
    )
    tree["statements"][0]["node"] = source
    text = con.execute("SELECT json_deserialize_sql(?::JSON)", [json.dumps(tree)]).fetchone()[0].rstrip().rstrip(";")
    return _Source(text, None, groups, used, None, bool(node.get("where_clause")))


def _cell(value: Any) -> Any:
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, float):
        return value if value == value and abs(value) != float("inf") else None
    if isinstance(value, int):
        return value if abs(value) < 2**53 else str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat(sep=" ") if hasattr(value, "hour") and hasattr(value, "year") else value.isoformat()
    return str(value)


def _as_text(con, value: Any) -> str:
    """The text DuckDB would give this value, so stored results can be matched with live rows."""
    if isinstance(value, str):
        stamp = len(value) > 10 and value[4:5] == "-" and value[10:11] == "T"
        return value.replace("T", " ", 1) if stamp else value
    return con.execute("SELECT CAST(? AS VARCHAR)", [value]).fetchone()[0]


def read_source_rows(
    datasets: List[DatasetRef],
    files_map: Dict[str, StoredFile],
    paths: Dict[str, str],
    plan: Optional[AnalysisPlan] = None,
    result: Optional[Dict[str, Any]] = None,
    *,
    offset: int = 0,
    limit: int = 100,
    search: str = "",
    sort: Optional[int] = None,
    descending: bool = False,
    group: Optional[int] = None,
) -> Dict[str, Any]:
    """One page of rows. `sort` is a column position and `group` a row of the result."""
    con = _connection(datasets, files_map, paths)
    result = result or {}
    everything = _Source(f"SELECT * FROM {escape_identifier(datasets[0].alias)}")
    source, exact = everything, False
    if plan and plan.datasets:
        try:
            if plan.sql_query:
                names = [ds.alias for ds in datasets] + ["v", "v0", "incidents", "dataset"]
                SQLSanitizer.validate_sql(plan.sql_query, names)
                source = _from_sql(con, plan.sql_query.strip().rstrip(";"), result.get("columns") or [])
            else:
                source = _from_plan(plan)
            con.execute(f"SELECT * FROM ({source.sql}) LIMIT 0", source.params)
            exact = True
        except Exception:
            # An unusual query: show the whole file instead, and say so through `exact`.
            source = everything

    described = con.execute(f"SELECT * FROM ({source.sql}) LIMIT 0", source.params).description
    names = [item[0] for item in described]
    hidden = {name for name, _ in source.groups}
    shown = [i for i, name in enumerate(names) if name not in hidden and not name.startswith(ROW_NUMBER)]
    read = f"({source.sql}) AS source_rows"

    result_rows = result.get("rows") or []
    groups = []
    if source.groups:
        for index, row in enumerate(result_rows[:MAX_GROUPS]):
            groups.append({"index": index, "values": [_cell(row.get(column)) for _, column in source.groups]})

    where, params = [], list(source.params)
    if group is not None and source.groups and 0 <= group < len(result_rows):
        for name, column in source.groups:
            value = result_rows[group].get(column)
            if value is None:
                where.append(f"{name} IS NULL")
            else:
                where.append(f"CAST({name} AS VARCHAR) = ?")
                params.append(_as_text(con, value))
    needle = search.strip()
    if needle and shown:
        text = " OR ".join(f"CAST({escape_identifier(names[i])} AS VARCHAR) ILIKE ? ESCAPE '\\'" for i in shown)
        where.append(f"({text})")
        escaped = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.extend([f"%{escaped}%"] * len(shown))
    condition = f" WHERE {' AND '.join(where)}" if where else ""

    total = con.execute(f"SELECT COUNT(*) FROM {read}{condition}", params).fetchone()[0]
    order = []
    if sort is not None and 0 <= sort < len(shown):
        order.append(f"{escape_identifier(names[shown[sort]])} {'DESC' if descending else 'ASC'} NULLS LAST")
    if ROW_NUMBER in names:
        order.append(ROW_NUMBER)
    ordering = f" ORDER BY {', '.join(order)}" if order else ""
    limit = max(1, min(limit, MAX_PAGE))
    rows = con.execute(
        f"SELECT * FROM {read}{condition}{ordering} LIMIT {limit} OFFSET {max(0, offset)}", params
    ).fetchall()
    numbers = names.index(ROW_NUMBER) if ROW_NUMBER in names else None

    used = {str(name).lower() for name in source.used if name}
    primary = files_map[datasets[0].file_id]
    return {
        "columns": [{"name": names[i], "type": str(described[i][1]), "used": names[i].lower() in used} for i in shown],
        "rows": [[_cell(row[i]) for i in shown] for row in rows],
        "row_numbers": [row[numbers] for row in rows] if numbers is not None else [],
        "total": total,
        "offset": max(0, offset),
        "file_names": [files_map[ds.file_id].original_name for ds in datasets] if exact else [primary.original_name],
        "exact": exact,
        "narrowed": source.narrowed,
        "conditions": source.conditions,
        "grouped_by": [column for _, column in source.groups],
        "groups": groups,
    }
