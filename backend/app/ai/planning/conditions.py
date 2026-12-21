"""Conditions a question states in so many words: a calendar period, a value, a threshold.

Dropping one of these gives a confident answer to a different question ("total in March"
answered with the yearly total), so they are read from the question itself and compared
with the plan. Everything comes from the column profile; no dataset is known by name.
"""
import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from app.ai.planning.schemas import AggregateOperation, AnalysisPlan, Condition, DatasetRef, SortRule

_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_MONTH = r"(?:january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)"
_YEAR = r"(?:19|20)\d{2}"
# "may" and "march" are also verbs, so a bare month needs a word that makes it a period.
_PERIOD_WORD = r"(?:in|during|for|of|from|since|until|till|to|through|between|and|month of)"
_MONTH_YEAR = re.compile(rf"\b({_MONTH})\.?,?\s+({_YEAR})\b")
_BARE_MONTH = re.compile(rf"\b{_PERIOD_WORD}\s+({_MONTH})\b(?!\s+{_YEAR})|\b({_MONTH})\s+(?:me|mein|ka|ki|ke|month|mahine)\b")
_QUARTER = re.compile(rf"\bq([1-4])\s*,?\s*(?:of\s+)?({_YEAR})\b")
_BARE_YEAR = re.compile(rf"\b(?:in|during|for|of|year|since|from)\s+({_YEAR})\b|\b({_YEAR})\s+(?:me|mein|ka|ki|ke)\b")
_ISO_DAY = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")

_AMOUNT = r"[^\w\s]?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|m|lakhs?|lac|cr|crores?|million|thousand|billion|days?|weeks?|months?|years?)?\b"
_THRESHOLDS = (
    re.compile(r"\b(?:above|over|below|under|more than|greater than|higher than|less than|lower than|fewer than|at least|at most|exceed(?:s|ing)?|between)\s+" + _AMOUNT),
    re.compile(r"(?:>=|<=|>|<)\s*" + _AMOUNT),
    re.compile(r"\b" + _AMOUNT + r"\s*se\s+(?:zyada|jyada|kam|upar|neeche|niche|adhik)\b"),
)

_NOT = r"(?:excluding|except|without|other than|not|apart from)"
_BEFORE_VALUE = rf"(?:\b(?:for|in|of|from|only|at|with|is|are|equals|about|{_NOT})\s+|[=:]\s*)[\"'“]?(?:the\s+)?"
_AFTER_VALUE = r"\s+(?:only|ka|ki|ke|me|mein|wale|wali|wala)\b"

_HIGH = r"highest|largest|biggest|maximum|max|most|top|sabse (?:zyada|jyada|bada|badi|bade|adhik)"
_LOW = r"lowest|smallest|minimum|min|least|fewest|sabse (?:kam|chhota|chhoti|chota|choti)"
_WHICH = re.compile(r"\b(?:which|who|whose|kaun\w*|kon\w*|kis\w*)\b")
_EXTREME = re.compile(rf"\b(?:({_HIGH})|({_LOW}))\b")


def _month_number(name: str) -> int:
    return next(index for index, month in enumerate(_MONTHS, 1) if month.startswith(name[:3]))


def _month_after(year: int, month: int) -> date:
    return date(year + (month == 12), month % 12 + 1, 1)


def calendar_mentions(question: str) -> List[Optional[Tuple[date, date]]]:
    """Each calendar period named, as (start, exclusive end), or None where the year is not given."""
    text = question.lower()
    found: List[Optional[Tuple[date, date]]] = []
    for name, year in _MONTH_YEAR.findall(text):
        month = _month_number(name)
        found.append((date(int(year), month, 1), _month_after(int(year), month)))
    rest = _MONTH_YEAR.sub(" ", text)
    for quarter, year in _QUARTER.findall(rest):
        first = 3 * int(quarter) - 2
        found.append((date(int(year), first, 1), _month_after(int(year), first + 2)))
    rest = _QUARTER.sub(" ", rest)
    for year, month, day in _ISO_DAY.findall(rest):
        try:
            found.append((date(int(year), int(month), int(day)), date(int(year), int(month), int(day))))
        except ValueError:
            continue
    rest = _ISO_DAY.sub(" ", rest)
    bare = _BARE_MONTH.findall(rest)
    found += [None] * len(bare)
    if not bare:
        for before, after in _BARE_YEAR.findall(rest):
            year = int(before or after)
            found.append((date(year, 1, 1), date(year + 1, 1, 1)))
    return found


def _timestamps(columns: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [column for column in columns if column.get("role") == "timestamp"]


def _covers(window: Tuple[date, date], column: Dict[str, Any]) -> bool:
    """All of the data already lies in this period."""
    first, last = column.get("earliest"), column.get("latest")
    return bool(first and last and window[0].isoformat() <= first[:10] and last[:10] < window[1].isoformat())


def _filters(plan: AnalysisPlan) -> List[Condition]:
    own = [item.filter_condition for item in plan.aggregations if isinstance(item.filter_condition, Condition)]
    return [*plan.filters, *own]


def _named_values(q: str, columns: List[Dict[str, Any]]) -> List[Tuple[str, List[str], bool]]:
    """Values from the data that the question uses as a condition: (value, its columns, excluded)."""
    words = {word for column in columns for word in re.findall(r"[^\W_]+", str(column.get("name", "")).lower())}
    owners: Dict[str, List[str]] = {}
    for column in columns:
        for value in column.get("top_values") or {}:
            text = str(value).strip()
            if len(text) >= 3 and not text.replace(".", "").isdigit() and text.lower() not in words:
                owners.setdefault(text, []).append(str(column["name"]))
    found = []
    for value, names in owners.items():
        said = re.escape(value.lower())
        before = re.search(rf"({_BEFORE_VALUE}){said}(?!\w)", q)
        if before or re.search(rf"(?<!\w){said}{_AFTER_VALUE}", q):
            found.append((value, names, bool(before and re.match(rf"{_NOT}\b", before.group(1)))))
    return found


def _numbers(value: Any) -> List[float]:
    if isinstance(value, (list, tuple)):
        return [number for item in value for number in _numbers(item)]
    if isinstance(value, dict):
        return _numbers(list(value.values()))
    return [float(item) for item in re.findall(r"\d+(?:\.\d+)?", str(value).replace(",", ""))]


def missing_condition(question: str, plan: AnalysisPlan, columns: List[Dict[str, Any]]) -> Optional[str]:
    """The first condition the question states and the plan does not apply, or None."""
    q = re.sub(r"\s+", " ", question.lower())
    sql = (plan.sql_query or "").lower()
    conditional = bool(re.search(r"\b(?:where|filter|case|having)\b", sql))
    filters = _filters(plan)

    dates = _timestamps(columns)
    mentions = calendar_mentions(question)
    if dates and mentions:
        names = {str(column["name"]).lower() for column in dates}
        applied = any(item.column.lower() in names for item in filters) or (conditional and any(name in sql for name in names))
        whole = any(all(window and _covers(window, column) for window in mentions) for column in dates)
        # Files profiled before date ranges were recorded cannot show that a year covers everything.
        unknown = bool(sql) and not any(column.get("earliest") for column in dates) and not _BARE_MONTH.search(q)
        if not applied and not whole and not unknown:
            return "The question names a period, and the query does not limit the dates to it"

    for value, names, _ in _named_values(q, columns):
        stated = any(value.lower() in str(item.value).lower() for item in filters) or value.lower() in sql
        if not stated and not any(name in plan.group_by for name in names):
            return f"The question is about '{value}', and the query does not filter on it"

    for pattern in _THRESHOLDS:
        for digits, unit in pattern.findall(q):
            if unit.startswith(("day", "week", "month", "year")):
                continue
            wanted = float(digits.replace(",", ""))
            used = [number for item in [*filters, *plan.having] for number in _numbers(item.value)] + _numbers(sql)
            if not (used if unit else any(abs(number - wanted) < 1e-9 for number in used)):
                return f"The question sets a limit of {digits}{unit}, which the query does not use"
    return None


def add_stated_conditions(question: str, plan: AnalysisPlan, columns: List[Dict[str, Any]]) -> AnalysisPlan:
    """Add the period and values the question names to a plan built without them."""
    if plan.sql_query:
        return plan
    q = re.sub(r"\s+", " ", question.lower())
    dates, mentions = _timestamps(columns), calendar_mentions(question)
    if len(dates) == 1 and len(mentions) == 1 and mentions[0] and mentions[0][0] < mentions[0][1]:
        if not any(item.column == dates[0]["name"] for item in plan.filters):
            start, end = mentions[0]
            plan.filters.append(
                Condition(column=dates[0]["name"], operator="date_range", value={"start": start.isoformat(), "end": end.isoformat()})
            )
    for value, names, excluded in _named_values(q, columns):
        if len(names) == 1 and not any(value.lower() in str(item.value).lower() for item in plan.filters):
            plan.filters.append(Condition(column=names[0], operator="not_equals" if excluded else "equals", value=value))
    return plan


def asks_which_is_extreme(question: str) -> Optional[str]:
    """"high" or "low" for questions such as "which order has the lowest amount"."""
    q = question.lower()
    match = _EXTREME.search(q)
    if not match or not _WHICH.search(q):
        return None
    return "high" if match.group(1) else "low"


def extreme_plan(
    question: str, datasets: List[DatasetRef], measure: Optional[str], group: Optional[str]
) -> Optional[AnalysisPlan]:
    """The group, or else the single record, where a measure is highest or lowest."""
    direction = asks_which_is_extreme(question)
    if not direction or not measure or len(datasets) != 1:
        return None
    ascending = direction == "low"
    if group:
        alias = "total_" + (re.sub(r"\W+", "_", measure).strip("_").lower() or "value")
        return AnalysisPlan(
            intent="top_n", result_shape="ranked_rows", question=question, datasets=datasets, group_by=[group],
            requested_concepts=[measure, group],
            aggregations=[AggregateOperation(function="sum", column=measure, alias=alias)],
            sort=[SortRule(column=alias, ascending=ascending)], limit=1,
        )
    return AnalysisPlan(
        intent="top_n", result_shape="ranked_rows", question=question, datasets=datasets, requested_concepts=[measure],
        filters=[Condition(column=measure, operator="is_not_null")],
        sort=[SortRule(column=measure, ascending=ascending)], limit=1,
    )


_SHOW = re.compile(r"\b(?:show|list|display|dikha\w*|give me|which values|kaunse? (?:rows?|values?))\b")
_ROWS = re.compile(r"\b(?:rows?|records?|entries|values|transactions?)\b")
_EMPTY = re.compile(r"\b(?:null|nulls|missing|blank|empty|khali)\b")


def asks_to_list_rows(question: str) -> bool:
    q = question.lower()
    return bool(_SHOW.search(q) and _ROWS.search(q))


def _quoted(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def list_rows_plan(question: str, datasets: List[DatasetRef], columns: List[Dict[str, Any]]) -> Optional[AnalysisPlan]:
    """The rows where the columns the question names are empty (and any value it names holds)."""
    q = re.sub(r"[*`]", "", question.lower())
    if len(datasets) != 1 or not asks_to_list_rows(q) or not _EMPTY.search(q):
        return None
    values = _named_values(q, columns)
    owners_of_values = {name for _, owners, _ in values if len(owners) == 1 for name in owners}

    def mentioned(name: str) -> bool:
        lower = name.lower()
        if re.search(rf"(?<![a-z0-9_]){re.escape(lower)}(?![a-z0-9_])", q):
            return True
        return "_" in lower and bool(re.search(rf"(?<![a-z0-9]){re.escape(lower.replace('_', ' '))}(?![a-z0-9])", q))

    # A column that only carries a stated value (region = "Delhi") is a filter, not a column to check for gaps.
    named = [
        str(column["name"]) for column in columns
        if mentioned(str(column["name"])) and str(column["name"]) not in owners_of_values
        and not re.search(rf"{re.escape(str(column['name']).lower())}\s*(?:=|==|<>|!=)", q)
    ]
    if not named:
        return None
    alias = datasets[0].alias
    empty = " OR ".join(f'"{name}" IS NULL OR TRIM(CAST("{name}" AS VARCHAR)) = \'\'' for name in named)
    where = [f"({empty})"]
    for value, owners, excluded in values:
        if len(owners) == 1 and owners[0] not in named:
            where.append(f'"{owners[0]}" {"<>" if excluded else "="} {_quoted(value)}')
    return AnalysisPlan(
        intent="list_rows", question=question, datasets=datasets, requested_concepts=named, limit=500,
        sql_query=f'SELECT * FROM "{alias}" WHERE {" AND ".join(where)} LIMIT 500',
    )


_LIMIT_NAMES = ("limit", "budget", "cap", "threshold", "quota")
_ABOVE = re.compile(r"\b(?:exceed(?:s|ed|ing)?|over|above|more than|greater than|higher than|upar|zyada|jyada|breach(?:es|ed|ing)?)\b")
_BELOW = re.compile(r"\b(?:under|below|less than|lower than|neeche|niche|kam)\b")
_WITHIN = re.compile(r"\b(?:within|andar)\b")


def _words(name: str) -> List[str]:
    return [w for w in re.split(r"[^a-z]+", name.lower()) if w]


def limit_column_plan(question: str, datasets: List[DatasetRef], columns: List[Dict[str, Any]], intent: str) -> Optional[AnalysisPlan]:
    """Rows compared with a limit kept in another column ("claims over policy limit").

    Without this the comparison is lost and every row gets counted. Returns None unless
    the direction, the limit column and the compared column are each unambiguous.
    """
    q = question.lower().replace("_", " ")
    if len(datasets) != 1 or re.search(r"\d|\bby\b|wise|\bper\b", q):
        return None
    numeric = [
        c["name"] for c in columns
        if any(t in str(c.get("inferred_type", "")).lower() for t in ("int", "float", "double", "decimal", "number", "numeric"))
        and "id" not in _words(c["name"])
    ]
    limits = [n for n in numeric if set(_words(n)) & set(_LIMIT_NAMES)]
    if len(limits) != 1 or not re.search(rf"\b(?:{'|'.join(_LIMIT_NAMES)})s?\b", q):
        return None
    others = [n for n in numeric if n != limits[0]]
    named = [n for n in others if " ".join(_words(n)) in " ".join(_words(q))]
    amounts = [n for n in others if set(_words(n)) & {"amount", "spend", "spent", "actual", "cost", "expense"}]
    measures = next((found for found in (named, amounts, others) if len(found) == 1), None)
    directions = [op for op, pattern in ((">", _ABOVE), ("<", _BELOW), ("<=", _WITHIN)) if pattern.search(q)]
    if not measures or len(directions) != 1:
        return None
    where = f'FROM "{datasets[0].alias}" WHERE "{measures[0]}" {directions[0]} "{limits[0]}"'
    if re.search(r"\b(?:total|sum)\b", q) and set(_words(measures[0])) & set(_words(q)) - set(_words(limits[0])):
        sql = f'SELECT SUM("{measures[0]}") AS total_over_limit {where}' if directions[0] == ">" else f'SELECT SUM("{measures[0]}") AS total_in_limit {where}'
    elif re.search(r"\b(?:how many|count|number of|kitne|kitni|total)\b", q):
        sql = f"SELECT COUNT(*) AS matching_rows {where}"
    else:
        sql = f'SELECT * {where} ORDER BY "{measures[0]}" DESC'
    return AnalysisPlan(intent=intent, question=question, datasets=datasets, sql_query=sql)
