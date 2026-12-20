"""Keep a written answer to what the data says."""
import re

# Each currency: how a model writes it, and the words that show the data or question really uses it.
_CURRENCIES = (
    (r"₹|\bRs\.?(?=\s*\d)", r"\bINR\b|\b(?:Indian )?rupees?\b", r"₹|(?<![a-z])(?:rs|inr)(?![a-z])|rupee|rupay|rupiya"),
    (r"(?:US)?\$", r"\bUSD\b|\b(?:US )?dollars?\b", r"\$|(?<![a-z])usd(?![a-z])|dollar"),
    (r"€", r"\bEUR\b|\beuros?\b", r"€|(?<![a-z])eur(?![a-z])|euro"),
    (r"£", r"\bGBP\b|\b(?:British )?pounds?\b", r"£|(?<![a-z])gbp(?![a-z])|pound|sterling"),
)


def remove_unstated_currency(answer: str, source: str) -> str:
    """Drop a currency the model added on its own. `source` is the question, column names and values."""
    for symbol, word, evidence in _CURRENCIES:
        if re.search(evidence, source, re.IGNORECASE):
            continue
        answer = re.sub(rf"(?:{symbol})\s*(?=[-\d])", "", answer)
        answer = re.sub(rf"\s*\((?:in )?(?:{symbol}|{word})\)", "", answer, flags=re.IGNORECASE)
        answer = re.sub(rf"\s+in (?:{word})(?!\w)", "", answer, flags=re.IGNORECASE)
        answer = re.sub(rf"(?<=\d)(\**)\s*(?:{word})(?!\w)", r"\1", answer, flags=re.IGNORECASE)
    return answer


_DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def has_wrong_script(question: str, answer: str) -> bool:
    """The question is in Roman letters (English or Hinglish) and the answer came back in Devanagari."""
    return bool(_DEVANAGARI.search(answer)) and not _DEVANAGARI.search(question)


def tidy_bold(text: str) -> str:
    """Repair ** marks a model left unbalanced or nested, so figures show as highlighted instead of as stars."""
    return "\n".join(_tidy_line(line) for line in text.split("\n"))


def _longest_bold(parts: list) -> int:
    return max((len(part) for index, part in enumerate(parts) if index % 2 == 1), default=0)


def _tidy_line(line: str) -> str:
    parts = line.split("**")
    marks = len(parts) - 1
    if marks % 2:
        # One mark has no partner. Drop the one whose removal leaves the shortest bold stretches.
        options = [parts[:i] + [parts[i] + parts[i + 1]] + parts[i + 2 :] for i in range(marks)]
        return "**".join(min(options, key=_longest_bold))
    if any(part != part.strip() for part in parts[1::2]):
        # The marks are paired the wrong way round (the "bold" text begins or ends with a space).
        return line.replace("**", "")
    opened_inside = any(part.endswith("(") or part.startswith(")") for part in parts[1::2])
    if opened_inside and marks > 2 and line.lstrip().startswith(("**", "- **", "* **")) and re.search(r"\*\*[.\s]*$", line.rstrip()):
        line = re.sub(r"^(\s*(?:[-*] )?)\*\*", r"\1", line, count=1)
        return re.sub(r"\*\*([.\s]*)$", r"\1", line, count=1)
    return line
