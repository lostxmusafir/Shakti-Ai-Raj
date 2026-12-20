"""Keep only statements whose numbers come from the data."""
import re
from itertools import combinations
from typing import Any, Dict, Iterable, List, Tuple

_SCALE = {
    "k": 1e3, "thousand": 1e3, "hazaar": 1e3, "l": 1e5, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "m": 1e6, "mn": 1e6,
    "million": 1e6, "cr": 1e7, "crore": 1e7, "crores": 1e7, "b": 1e9, "bn": 1e9, "billion": 1e9,
}
_NUMBER = re.compile(
    r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)\s*(%|(?:" + "|".join(sorted(_SCALE, key=len, reverse=True)) + r")\b)?",
    re.IGNORECASE,
)
_DATE = re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?(?:[T ]\d{2}:\d{2}(?::\d{2})?)?\b|\b\d{1,2}:\d{2}\b")
_SENTENCE = re.compile(r"(?<=[.!?।])\s+(?=[^\W\d_]|[*_`\"“])")


def numbers_in(text: str) -> List[Tuple[float, float, bool]]:
    """Every figure in the text, the rounding its writing implies, and whether it is a percentage."""
    found = []
    for digits, unit in _NUMBER.findall(_DATE.sub(" ", text)):
        plain = digits.replace(",", "")
        decimals = len(plain.split(".")[1]) if "." in plain else 0
        scale = _SCALE.get(unit.lower(), 1.0)
        found.append((float(plain) * scale, 0.5 * 10**-decimals * scale, unit == "%"))
    return found


def figures_from_rows(rows: List[Dict[str, Any]]) -> List[float]:
    """The values in a result and what can fairly be worked out from them: totals, shares, gaps."""
    figures: List[float] = [float(len(rows))]
    for column in rows[0] if rows else []:
        values = [
            float(row[column]) for row in rows
            if isinstance(row.get(column), (int, float)) and not isinstance(row.get(column), bool)
        ]
        figures += values
        if len(values) < 2:
            continue
        total = sum(values)
        figures += [total, total / len(values)]
        if total:
            running = 0.0
            for value in values:
                running += value
                figures += [100 * value / total, running, 100 * running / total]
        for a, b in combinations(values[:40], 2):
            figures.append(a - b)
            for high, low in ((a, b), (b, a)):
                if low:
                    figures += [high / low, 100 * (high - low) / low]
    return figures


def keep_grounded(text: str, figures: Iterable[float], source: str) -> Tuple[str, int]:
    """Drop each sentence that states a figure found neither in `figures` nor in `source`."""
    known = [abs(value) for value in figures] + [value for value, _, _ in numbers_in(source)]
    # Codes such as "BU-03" contain digits but are names.
    tokens = set(re.findall(r"[\w./-]*\d[\w./-]*", source))
    codes = sorted((token for token in tokens if re.search(r"[^\W\d_]", token)), key=len, reverse=True)

    def grounded(sentence: str) -> bool:
        for code in codes:
            sentence = sentence.replace(code, " ")
        for value, rounding, percent in numbers_in(sentence):
            whole = value == int(value)
            # Small counts ("top 3") and years are wording, not findings.
            if not percent and whole and (value <= 12 or 1900 <= value <= 2100):
                continue
            if not any(abs(value - item) <= rounding * 1.01 + 1e-9 * item for item in known):
                return False
        return True

    dropped = 0
    lines = []
    for line in text.split("\n"):
        mark = re.match(r"\s*(?:[-*+]\s+|\d+[.)]\s+|#+\s+)?", line).group(0)
        sentences = _SENTENCE.split(line[len(mark):])
        kept = [item for item in sentences if grounded(item)]
        dropped += len(sentences) - len(kept)
        if kept:
            lines.append(mark + " ".join(kept))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip(), dropped
