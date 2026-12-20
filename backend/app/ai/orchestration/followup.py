"""Tell a follow-up from a new question, and turn a follow-up into a question that stands alone.

"can you tell me which values?" means nothing by itself, but straight after "which columns
have null values?" it asks for the missing values in those columns. Planning needs the whole
question, so the earlier turns and previous plan are used to write it out before anything else reads it.
"""
import json
import re
from typing import Any, Dict, List, Optional, Tuple

_REFERS_BACK = re.compile(
    r"(?:\b(?:those|these|them|that|this|it|its|same|also|too|again|else|other|then|now|instead|only|just|but|"
    r"which (?:values?|ones?|rows?|records?|entries)|what about|how about|and (?:by|for|in|per)|"
    r"ye|yeh|wo|woh|vo|inme|inmein|unme|unmein|iska|iski|iske|uska|uski|uske|inka|inki|unka|unki|"
    r"aur|phir|ab|bhi|sirf|wahi|isme|usme)\b"
    r"|सिर्फ|केवल|अब|और|फिर|उसके|इसके|उनके|इनके|उसमें|इसमें|वह|ये|यहाँ|वहाँ|वही|भी)",
    re.IGNORECASE,
)
_SMALL_TALK = re.compile(
    r"^\W*(?:hi|hello|hey|hii+|thanks?|thank you|ok(?:ay)?|cool|great|nice|bye|namaste|shukriya|dhanyavaad|theek hai|good (?:morning|evening|night))(?:\s+(?:there|team|bro|all|claude))?\W*$",
    re.IGNORECASE,
)

MAX_WORDS = 16

PROMPT = (
    "You help a data analyst assistant read follow-up questions.\n"
    "Below is the recent conversation (and optionally the previous query's compact plan), then the person's newest message.\n"
    "If the newest message depends on the earlier turns (it says 'which values', 'those', 'same for Delhi', "
    "'ab sirf Delhi ke liye', 'and by month?', 'aur region wise?' (then: the same figure as the last answer, split by region), 'iska total', or otherwise leaves out what it is about), "
    "rewrite it as ONE complete question about the data that needs no earlier context. "
    "When a previous plan is provided, treat the follow-up as editing that plan (add a condition, swap group_by, or change period). "
    "Carry over every column, value, period and condition it relies on, using the exact column names from the list of columns "
    "(a city or state belongs in the column that holds it, such as region). Keep the person's language and script (English, Hindi, or Hinglish in Roman letters).\n"
    "A message that names its own measure and what to split it by (for example 'total debit amount by business_unit') is "
    "complete even when it is short: repeat it exactly, and never bring in conditions from earlier turns that it did not ask for.\n"
    "If it asks to see the values or rows behind a count, ask to list the rows where those columns are empty (name only the columns that count was about, never every column).\n"
    "A message like 'aur region wise?' or 'and by month?' keeps the last question's measure and swaps in the new split: 'Total debit_amount by region'. It does not keep the old split.\n"
    "Example: the earlier question was 'Total debit_amount by business_unit' and the newest message is 'aur region wise?' -> 'Total debit_amount by region'.\n"
    "The list of columns is only for spelling names exactly. Never copy it into the question.\n"
    "If it is already a complete question, a new topic, a greeting or thanks, repeat it exactly as written.\n"
    "Never answer the question. Reply with the question only, on one line, with no quotes or explanation."
)

_IGNORE_TOKENS = {
    "the", "and", "for", "only", "just", "now", "then", "also", "too", "show", "give", "tell",
    "me", "what", "which", "where", "when", "who", "how", "many", "much", "by", "in", "on", "of",
    "to", "from", "with", "about", "that", "this", "those", "these", "them", "its", "it", "is",
    "are", "be", "can", "you", "ab", "aur", "sirf", "ke", "liye", "ki", "ka", "ko", "se", "me",
    "mein", "par", "pe", "batao", "dikhao", "hai", "hain", "kya", "kitna", "kitni", "kitne",
    "wise", "per", "same", "instead", "but", "not", "all", "values", "value", "rows", "row",
    "सिर्फ", "केवल", "अब", "और", "फिर", "के", "लिए", "की", "का", "को", "से", "में", "पर", "है", "हैं", "क्या", "बताओ",
}


def compact_plan(plan: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Extract only the editable parts of the previous run's AnalysisPlan."""
    if not isinstance(plan, dict) or not plan:
        return None
    out: Dict[str, Any] = {}
    if plan.get("question"):
        out["previous_question"] = str(plan["question"])[:300]
    measures = [
        f"{agg.get('function', '')}({agg.get('column', '*')})"
        for agg in (plan.get("aggregations") or [])
        if isinstance(agg, dict)
    ]
    if measures:
        out["measures"] = measures
    group_by = [str(g) for g in (plan.get("group_by") or []) if g]
    if group_by:
        out["group_by"] = group_by
    conditions: List[Dict[str, Any]] = []
    period: List[Any] = []
    for f in plan.get("filters") or []:
        if not isinstance(f, dict):
            continue
        if f.get("operator") == "date_range":
            period.append({"column": f.get("column"), "value": f.get("value")})
        else:
            conditions.append({"column": f.get("column"), "operator": f.get("operator"), "value": f.get("value")})
    if conditions:
        out["conditions"] = conditions
    if period:
        out["period"] = period
    # A plan that only records its question (a row listing) is still worth showing.
    return out or None


def might_depend_on_earlier_turns(question: str, history: List[Dict[str, str]]) -> bool:
    """A cheap check so a language model is only asked about messages that could be follow-ups."""
    text = (question or "").strip()
    if not history or not text or _SMALL_TALK.match(text):
        return False
    words = re.findall(r"\S+", text)
    if len(words) > MAX_WORDS:
        return False
    return bool(_REFERS_BACK.search(text)) or len(words) <= 2


def build_messages(
    question: str,
    history: List[Dict[str, str]],
    columns: List[str] = (),
    previous_plan: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, str]]:
    turns = "\n".join(
        f"{'Person' if turn['role'] == 'user' else 'Assistant'}: {turn['content'][:700]}" for turn in history[-4:]
    )
    compact = compact_plan(previous_plan)
    plan_block = f"Previous query plan (edit this plan when the message is a follow-up): {json.dumps(compact, ensure_ascii=False)}\n\n" if compact else ""
    return [
        {"role": "system", "content": PROMPT},
        {
            "role": "user",
            "content": (
                (f"Columns in the data: {', '.join(list(columns)[:60])}\n\n" if columns else "")
                + plan_block
                + f"Conversation:\n{turns}\n\nNewest message: {question}"
            ),
        },
    ]


def clean_rewrite(original: str, reply: str) -> str:
    """The rewritten question, or the original when the reply is not a usable question."""
    reply = re.sub(r"[*`]", "", reply or "")
    text = (reply or "").strip().strip("`\"' ")
    text = re.sub(r"^(?:rewritten|standalone|question)\s*:\s*", "", text, flags=re.IGNORECASE)
    if not text or "\n" in text or len(text) > 240 or "mock ai response" in text.lower():
        return original
    return text


def _norm(text: str) -> str:
    return re.sub(r"[_\-]+", " ", (text or "").lower())


def verify_rewrite(original: str, rewritten: str, columns: List[str] = ()) -> Tuple[bool, str]:
    """Deterministically reject rewrites that drop named values/columns or dump the whole schema."""
    orig_norm = _norm(original)
    rew_norm = _norm(rewritten)
    if rew_norm.strip() == orig_norm.strip():
        return True, ""

    # 1. Reject dumping the whole column list into the question
    if len(columns) >= 5:
        extra_cols = [
            col for col in columns
            if col and len(col) >= 3 and _norm(col) not in orig_norm and re.search(rf"\b{re.escape(_norm(col))}\b", rew_norm)
        ]
        if len(extra_cols) >= max(5, int(len(columns) * 0.7)):
            return False, f"It copied too many column names ({', '.join(extra_cols[:6])}). Name only the columns the question actually needs."

    # 2. Reject dropping an explicit column named in the original message
    missing_cols = [
        col for col in columns
        if col and re.search(rf"\b{re.escape(_norm(col))}\b", orig_norm)
        and not re.search(rf"\b{re.escape(_norm(col))}\b", rew_norm)
    ]
    if missing_cols:
        return False, f"Keep these column names from the original message: {', '.join(missing_cols)}."

    # 3. Reject dropping explicit numeric values or capitalized proper nouns (e.g. Delhi, Mumbai, BU-01, 2025)
    missing_vals: List[str] = []
    for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-_]*", original or ""):
        low = token.lower()
        if low in _IGNORE_TOKENS or len(token) < 2:
            continue
        is_number = any(ch.isdigit() for ch in token)
        is_proper = token[0].isupper() and not (original.lstrip().startswith(token) and len(token) <= 5)
        if (is_number or is_proper) and low not in rew_norm and _norm(token) not in rew_norm:
            missing_vals.append(token)
    if missing_vals:
        return False, f"Keep these values from the original message: {', '.join(dict.fromkeys(missing_vals))}."

    return True, ""
