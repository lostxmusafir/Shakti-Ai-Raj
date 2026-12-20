"""The figures behind a dataset overview, all computed, for any schema."""
import re
from typing import Any, Dict, List, Optional

from app.ai.planning.schemas import AggregateOperation, AnalysisPlan, DatasetRef, SortRule
from app.analysis.execution.compiler import escape_identifier as quote
from app.analysis.execution.duckdb_engine import DuckDBEngine
from app.models.file import StoredFile

# Adding these up means nothing, so they get an average and never a total.
_NOT_ADDITIVE = re.compile(
    r"rate|percent|pct|ratio|score|rating|index|average|avg|mean|median|price|margin|share|%|"
    r"(?:^|[\W_])(?:age|temp|temperature|speed|pressure|humidity|density|level|grade|rank|year|month|day|"
    r"lat|lon|latitude|longitude)(?:$|[\W_])",
    re.IGNORECASE,
)


def _moment(column: str) -> str:
    return f"TRY_CAST({quote(column)} AS TIMESTAMP)"


def _share(part: Any, whole: Any) -> Optional[float]:
    return round(100 * float(part) / float(whole), 1) if whole else None


def build_overview(file_id: str, file: StoredFile, path: str) -> Dict[str, Any]:
    """Computed facts about one dataset, and a plan for the chart that sums it up best."""
    profile = file.schema_profile or {}
    columns = [column for column in profile.get("columns", []) if column.get("name")]
    unique = {column["name"]: column.get("unique_count") or 0 for column in columns}
    varied = [column for column in columns if unique[column["name"]] > 1]
    measures = [column["name"] for column in varied if column.get("role") in ("measure", "sparse_measure")]
    measures.sort(key=lambda name: bool(_NOT_ADDITIVE.search(name)))
    dimensions = [
        column["name"] for column in varied
        if column.get("role") in ("dimension", "status")
        and column.get("inferred_type") == "string"
        and unique[column["name"]] <= 50
    ]
    dates = [column["name"] for column in varied if column.get("role") == "timestamp"]
    main = next((name for name in measures if not _NOT_ADDITIVE.search(name)), None)

    con = DuckDBEngine.connect([DatasetRef(file_id=file_id, alias="ds_1")], {file_id: file}, {file_id: path})
    try:
        def one(sql: str) -> tuple:
            return con.execute(sql).fetchone()

        rows = one('SELECT COUNT(*) FROM "ds_1"')[0]
        facts: Dict[str, Any] = {"file": file.original_name, "rows": rows, "columns": len(columns)}
        if not rows:
            return {"facts": facts, "plan": None}

        for date in dates:
            month = f"date_trunc('month', {_moment(date)})"
            first, last, months = one(
                f'SELECT MIN({_moment(date)}), MAX({_moment(date)}), COUNT(DISTINCT {month}) FROM "ds_1"'
            )
            if not first:
                continue
            facts["period"] = {"column": date, "from": first.date().isoformat(), "to": last.date().isoformat()}
            if main and 3 <= months <= 120:
                trend = con.execute(
                    f"SELECT strftime({month}, '%Y-%m'), SUM({quote(main)}) FROM \"ds_1\" WHERE {_moment(date)} IS NOT NULL "
                    f"GROUP BY 1 HAVING SUM({quote(main)}) IS NOT NULL ORDER BY 2 DESC"
                ).fetchall()
                if len(trend) >= 3:
                    facts["months"] = {
                        "measure": main,
                        "highest": {"month": trend[0][0], "total": round(float(trend[0][1]), 2)},
                        "lowest": {"month": trend[-1][0], "total": round(float(trend[-1][1]), 2)},
                    }
            break

        facts["measures"] = []
        for name in measures[:5]:
            total, average, low, high = one(
                f'SELECT SUM({quote(name)}), AVG({quote(name)}), MIN({quote(name)}), MAX({quote(name)}) FROM "ds_1"'
            )
            if average is None:
                continue
            item = {
                "column": name, "average": round(float(average), 2),
                "lowest": round(float(low), 2), "highest": round(float(high), 2),
            }
            if not _NOT_ADDITIVE.search(name):
                item["total"] = round(float(total), 2)
            facts["measures"].append(item)

        facts["largest_groups"] = []
        for name in dimensions[:6]:
            top = one(
                f'SELECT {quote(name)}, COUNT(*) FROM "ds_1" WHERE {quote(name)} IS NOT NULL '
                "GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 1"
            )
            if not top:
                continue
            item = {
                "column": name, "different_values": unique[name],
                "most_rows": {"value": str(top[0]), "rows": top[1], "percent_of_rows": _share(top[1], rows)},
            }
            if main:
                best = one(
                    f'SELECT {quote(name)}, SUM({quote(main)}), (SELECT SUM({quote(main)}) FROM "ds_1") FROM "ds_1" '
                    f"WHERE {quote(name)} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC NULLS LAST, 1 LIMIT 1"
                )
                if best and best[1] is not None:
                    item[f"highest_{main}"] = {
                        "value": str(best[0]), "total": round(float(best[1]), 2),
                        "percent_of_total": _share(best[1], best[2]),
                    }
            facts["largest_groups"].append(item)

        facts["mostly_empty_columns"] = sorted(
            (
                {"column": c["name"], "percent_empty": _share(c["null_count"], rows)}
                for c in columns if (c.get("null_count") or 0) >= 0.2 * rows
            ),
            key=lambda item: -item["percent_empty"],
        )[:5]
        facts["always_the_same"] = [c["name"] for c in columns if unique[c["name"]] == 1 and not c.get("null_count")][:5]
        facts["repeated_rows"] = rows - one('SELECT COUNT(*) FROM (SELECT DISTINCT * FROM "ds_1")')[0]
    finally:
        con.close()

    plan = None
    if dimensions:
        group = next((name for name in dimensions if unique[name] >= 3), dimensions[0])
        if main:
            alias = "total_" + (re.sub(r"\W+", "_", main).strip("_").lower() or "value")
            aggregate = AggregateOperation(function="sum", column=main, alias=alias)
        else:
            aggregate = AggregateOperation(function="count", column="*", alias="records")
        plan = AnalysisPlan(
            intent="top_n", result_shape="ranked_rows",
            question=f"Total {main} by {group}" if main else f"Number of records by {group}",
            datasets=[DatasetRef(file_id=file_id, alias="ds_1")], group_by=[group], aggregations=[aggregate],
            sort=[SortRule(column=aggregate.alias, ascending=False)], limit=60,
        )
    return {"facts": facts, "plan": plan}


def describe_overview(facts: Dict[str, Any]) -> str:
    """The overview in plain sentences, used when no AI provider answers."""
    opening = f"**{facts['file']}** has **{facts['rows']:,} rows** and **{facts['columns']} columns**."
    if period := facts.get("period"):
        opening += f" It covers {period['from']} to {period['to']}."
    points: List[str] = []
    for item in facts.get("measures", [])[:2]:
        total = f"adds up to **{item['total']:,}** and " if "total" in item else ""
        points.append(f"`{item['column']}` {total}averages {item['average']:,}, from {item['lowest']:,} to {item['highest']:,}.")
    if months := facts.get("months"):
        high, low = months["highest"], months["lowest"]
        points.append(
            f"`{months['measure']}` was highest in {high['month']} ({high['total']:,}) and lowest in {low['month']} ({low['total']:,})."
        )
    for item in facts.get("largest_groups", [])[:2]:
        top = item["most_rows"]
        points.append(f"**{top['value']}** is the most common `{item['column']}`, with {top['rows']:,} rows ({top['percent_of_rows']}%).")
    for item in facts.get("mostly_empty_columns", [])[:2]:
        points.append(f"`{item['column']}` is empty in {item['percent_empty']}% of rows.")
    if facts.get("repeated_rows"):
        points.append(f"{facts['repeated_rows']:,} rows are exact repeats.")
    return "\n\n".join([opening, "\n".join(f"- {point}" for point in points)]).strip()
