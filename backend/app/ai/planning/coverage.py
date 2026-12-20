"""Does a plan actually use what the question names?

A planner can return a valid query that answers a different question: a row count
when the user asked for "total amount by region". The helpers here compare the
question's explicit wording (column names, "by month", "average and highest") with
the plan. They are schema-driven and never look at dataset names or known questions.
"""
import re
from typing import Any, Dict, Iterable, List, Optional

from app.ai.orchestration.temporal import resolve_temporal_window
from app.ai.planning.conditions import asks_to_list_rows, asks_which_is_extreme, extreme_plan, missing_condition
from app.ai.planning.schemas import AggregateOperation, AnalysisPlan, DatasetRef

_GROUP_WORDS = r"(?:by|per|each|every|har)\s+(?:the\s+|ek\s+)?"
# "approved by manager" names an actor, "grouped by manager" a grouping.
_ORDERING_VERBS = {"grouped", "sorted", "ordered", "ranked", "counted", "summed", "split", "broken", "divided"}
_COUNT_WORDS = re.compile(r"\b(?:count|how many|number of|kitne|kitni|unique|distinct|records|rows|entries)\b")
_SIZE_WORDS = re.compile(r"\b(?:total|kitna|kul|ginti|overview|summary|summari[sz]e|describe|size|volume|frequency|often|\w+(?:ions|ents|ers|ips|ases|ims|ies))\b")
_BUCKET = re.compile(rf"\b(?:{_GROUP_WORDS}(day|week|month|quarter|year)|(dai|week|month|quarter|year)ly|month[- ]?wise)\b")
_BUCKET_FORMAT = {"day": "%Y-%m-%d", "week": "%Y-%m-%d", "month": "%Y-%m", "quarter": "%Y-%m", "year": "%Y"}
_DATE_SQL = re.compile(r"date_trunc|strftime|date_part|extract\s*\(|\b(?:year|month|day|week|quarter)\s*\(", re.IGNORECASE)

_STATS = {
    "sum": ("total", "sum"),
    "avg": ("average", "avg", "mean"),
    "median": ("median",),
    "min": ("lowest", "minimum", "min", "smallest"),
    "max": ("highest", "maximum", "max", "largest"),
}
_STAT_OF = {word: function for function, words in _STATS.items() for word in words}
_STAT_LIST = re.compile(
    r"\b(?:{w})\b(?:\s*(?:,\s*and|,|and|&)\s*\b(?:{w})\b)+".format(w="|".join(_STAT_OF))
)
_PREFIX = {"sum": "total", "avg": "avg", "median": "median", "min": "min", "max": "max"}


def _text(value: str) -> str:
    return re.sub(r"[\s_]+", " ", str(value).lower()).strip()


def _columns(profiles: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [column for profile in profiles for column in ((profile or {}).get("columns") or [])]


def _find(question: str, columns: List[Dict[str, Any]], prefix: str = "") -> Optional[Dict[str, Any]]:
    """The longest column whose full name appears in the question, optionally after `prefix`."""
    for column in sorted(columns, key=lambda item: -len(str(item.get("name", "")))):
        name = _text(column.get("name", ""))
        if len(name) < 2:
            continue
        match = re.search(rf"(?:(\w+)\s+)?(?<!\w){prefix}{re.escape(name)}(?!\w)", question)
        if not match:
            continue
        before = match.group(1) or ""
        if prefix and before.endswith("ed") and before not in _ORDERING_VERBS:
            continue
        return column
    return None


def _stats(question: str) -> List[str]:
    """Functions requested as a list, as in "total, average and highest"."""
    match = _STAT_LIST.search(question)
    if not match:
        return []
    words = re.findall(r"[a-z]+", match.group(0))
    return list(dict.fromkeys(_STAT_OF[word] for word in words if word in _STAT_OF))


def _bucket(question: str) -> Optional[str]:
    match = _BUCKET.search(question)
    if not match:
        return None
    unit = match.group(1) or match.group(2) or "month"
    return "day" if unit == "dai" else unit


def _uses(plan: AnalysisPlan, name: str) -> bool:
    wanted = _text(name)
    used = [
        *plan.group_by,
        *(item.column for item in plan.filters),
        *(item.column for item in plan.having),
        *(item.column for item in plan.sort),
        *(item.column or "" for item in plan.aggregations),
        *(side for join in plan.joins for side in (join.left_column, join.right_column)),
    ]
    return any(_text(item) == wanted for item in used) or bool(plan.sql_query and wanted in _text(plan.sql_query))


def find_gap(question: str, plan: AnalysisPlan, profiles: Iterable[Dict[str, Any]]) -> Optional[str]:
    """What the question explicitly asks for and the plan leaves out, or None."""
    q = _text(question)
    columns = _columns(profiles)
    group = _find(q, columns, _GROUP_WORDS)
    if group and not _uses(plan, group["name"]):
        return f"The question asks for results by '{group['name']}', which the query does not use"

    unit = _bucket(q)
    if unit and not group and not plan.group_by and not (plan.sql_query and _DATE_SQL.search(plan.sql_query)):
        if any(column.get("role") == "timestamp" for column in columns):
            return f"The question asks for results by {unit}, which the query does not do"

    measure = _find(q, [column for column in columns if column.get("role") in ("measure", "sparse_measure")])
    if measure and not _COUNT_WORDS.search(q) and not _uses(plan, measure["name"]):
        return f"The question asks about '{measure['name']}', which the query does not use"

    stats = _stats(q)
    if measure and len(stats) > 1 and not plan.sql_query:
        missing = set(stats) - {item.function.lower() for item in plan.aggregations}
        if missing:
            return f"The question asks for several figures and the query leaves out: {', '.join(sorted(missing))}"

    unique = _find(q, columns, r"(?:unique|distinct)\s+")
    if unique and not plan.group_by and not (plan.sql_query and "distinct" in plan.sql_query.lower()):
        if not any(item.function.lower() == "count_distinct" for item in plan.aggregations):
            return f"The question asks for unique '{unique['name']}' values, which the query does not count"

    if measure and asks_which_is_extreme(q) and not plan.sql_query and not plan.group_by and plan.aggregations:
        return f"The question asks which one has the most or least '{measure['name']}', and the query returns one overall figure"
    summarises = bool(plan.aggregations) or bool(re.search(r"\b(?:count|sum|avg|min|max)\s*\(", (plan.sql_query or "").lower()))
    if asks_to_list_rows(q) and summarises and not plan.group_by and not re.search(r"\bgroup by\b", (plan.sql_query or "").lower()):
        return "The question asks to see rows, and the query returns only a summary figure"
    if _answers_only_a_count(plan) and not _COUNT_WORDS.search(q) and not _SIZE_WORDS.search(q):
        return "The question does not ask for a number of rows, and that is all the query returns"
    return missing_condition(question, plan, columns)


def _answers_only_a_count(plan: AnalysisPlan) -> bool:
    return (
        not plan.sql_query and not plan.group_by and not plan.filters and len(plan.aggregations) == 1
        and plan.aggregations[0].function.lower() == "count" and plan.aggregations[0].column in (None, "", "*")
    )


def plan_from_wording(question: str, datasets: List[DatasetRef], profile: Dict[str, Any]) -> Optional[AnalysisPlan]:
    """Build a plan when the question itself names the columns and the calculation.

    Covers shapes the keyword planner lacks: totals over time, several figures for one
    column, and unique counts. Returns None whenever anything else is involved.
    """
    if len(datasets) != 1 or profile.get("is_mixed") or resolve_temporal_window(question):
        return None
    q = _text(question)
    extreme = extreme_plan(
        question, datasets,
        (_find(q, [column for column in _columns([profile]) if column.get("role") in ("measure", "sparse_measure")]) or {}).get("name"),
        (_find(q, [column for column in _columns([profile]) if column.get("role") in ("dimension", "status", "identifier")]) or {}).get("name"),
    )
    if extreme:
        return extreme
    # A condition would be silently dropped here; leave those to the other planners.
    if re.search(r"\b(?:where|only|with|during|between|before|after|since|excluding|except|in \d{4}|last|this|previous|past|pichh?le|is)\b", q):
        return None
    columns = _columns([profile])
    measure = _find(q, [column for column in columns if column.get("role") in ("measure", "sparse_measure")])
    counting = bool(_COUNT_WORDS.search(q))
    alias = datasets[0].alias

    unit = _bucket(q)
    if unit:
        dates = [column for column in columns if column.get("role") == "timestamp"]
        date = _find(q, dates) or (dates[0] if len(dates) == 1 else None)
        other_group = _find(q, [column for column in columns if column is not date], _GROUP_WORDS)
        if not date or other_group or not (measure or counting):
            return None
        function = next((_STAT_OF[word] for word in re.findall(r"[a-z]+", q) if word in _STAT_OF), "sum")
        if measure and not counting:
            name = re.sub(r"\W+", "_", measure["name"]).strip("_").lower()
            value, label = f'{function.upper()}({_quote(measure["name"])})', f"{_PREFIX[function]}_{name}"
        else:
            value, label = "COUNT(*)", "records"
        moment = f"TRY_CAST({_quote(date['name'])} AS TIMESTAMP)"
        return AnalysisPlan(
            intent="time_series", result_shape="grouped_rows", question=question, datasets=datasets,
            requested_concepts=[date["name"], measure["name"] if measure and not counting else "records"],
            sql_query=(
                f"SELECT strftime(date_trunc('{unit}', {moment}), '{_BUCKET_FORMAT[unit]}') AS {unit}, {value} AS {label} "
                f"FROM {_quote(alias)} WHERE {moment} IS NOT NULL GROUP BY 1 ORDER BY 1 LIMIT 400"
            ),
            limit=400,
        )

    if _find(q, columns, _GROUP_WORDS):
        return None

    unique = _find(q, columns, r"(?:unique|distinct)\s+")
    if unique:
        label = "unique_" + re.sub(r"\W+", "_", unique["name"]).strip("_").lower()
        return AnalysisPlan(
            intent="scalar_count", result_shape="scalar_metric", question=question, datasets=datasets,
            requested_concepts=[unique["name"]],
            aggregations=[AggregateOperation(function="count_distinct", column=unique["name"], alias=label)],
        )

    stats = _stats(q)
    if measure and len(stats) > 1 and not counting:
        name = re.sub(r"\W+", "_", measure["name"]).strip("_").lower()
        return AnalysisPlan(
            intent="multi_metric", result_shape="multi_metric", question=question, datasets=datasets,
            requested_concepts=[measure["name"]],
            aggregations=[
                AggregateOperation(function=item, column=measure["name"], alias=f"{_PREFIX[item]}_{name}") for item in stats
            ],
        )
    return None


def _quote(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'
