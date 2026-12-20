"""Tell a follow-up from a new question, and turn a follow-up into a question that stands alone.

"can you tell me which values?" means nothing by itself, but straight after "which columns
have null values?" it asks for the missing values in those columns. Planning needs the whole
question, so the earlier turns are used to write it out before anything else reads it.
"""
import re
from typing import Dict, List

_REFERS_BACK = re.compile(
    r"\b(?:those|these|them|that|this|it|its|same|also|too|again|else|other|then|now|instead|only|just|but|"
    r"which (?:values?|ones?|rows?|records?|entries)|what about|how about|and (?:by|for|in|per)|"
    r"ye|yeh|wo|woh|vo|inme|inmein|unme|unmein|iska|iski|iske|uska|uski|uske|inka|inki|unka|unki|"
    r"aur|phir|ab|bhi|sirf|wahi|isme|usme)\b",
    re.IGNORECASE,
)
_SMALL_TALK = re.compile(r"^\W*(?:hi|hello|hey|hii+|thanks?|thank you|ok(?:ay)?|cool|great|nice|bye|namaste|shukriya|dhanyavaad|theek hai|good (?:morning|evening|night))(?:\s+(?:there|team|bro|all|claude))?\W*$", re.IGNORECASE)

MAX_WORDS = 16

PROMPT = (
    "You help a data analyst assistant read follow-up questions.\n"
    "Below is the recent conversation, then the person's newest message.\n"
    "If the newest message depends on the earlier turns (it says 'which values', 'those', 'same for Delhi', "
    "'and by month?', 'aur region wise?' (then: the same figure as the last answer, split by region), 'iska total', or otherwise leaves out what it is about), rewrite it as ONE complete question about the "
    "data that needs no earlier context. Carry over every column, value, period and condition it relies on, using the exact "
    "column names from the list of columns (a city or state belongs in the column that holds it, such as region). Keep the person's language and script (English, Hindi, or Hinglish in Roman letters).\n"
    "A message that names its own measure and what to split it by (for example 'total debit amount by business_unit') is "
    "complete even when it is short: repeat it exactly, and never bring in conditions from earlier turns that it did not ask for.\n"
    "If it asks to see the values or rows behind a count, ask to list the rows where those columns are empty (name only the columns that count was about, never every column).\n"
    "A message like 'aur region wise?' or 'and by month?' keeps the last question's measure and swaps in the new split: 'Total debit_amount by region'. It does not keep the old split.\n"
    "Example: the earlier question was 'Total debit_amount by business_unit' and the newest message is 'aur region wise?' -> 'Total debit_amount by region'.\n"
    "The list of columns is only for spelling names exactly. Never copy it into the question.\n"
    "If it is already a complete question, a new topic, a greeting or thanks, repeat it exactly as written.\n"
    "Never answer the question. Reply with the question only, on one line, with no quotes or explanation."
)


def might_depend_on_earlier_turns(question: str, history: List[Dict[str, str]]) -> bool:
    """A cheap check so a language model is only asked about messages that could be follow-ups."""
    text = (question or "").strip()
    if not history or not text or _SMALL_TALK.match(text):
        return False
    words = re.findall(r"\S+", text)
    if len(words) > MAX_WORDS:
        return False
    # A one-word or short message with nothing to point back with ("total debit by unit") is complete.
    return bool(_REFERS_BACK.search(text)) or len(words) <= 2


def build_messages(question: str, history: List[Dict[str, str]], columns: List[str] = ()) -> List[Dict[str, str]]:
    turns = "\n".join(
        f"{'Person' if turn['role'] == 'user' else 'Assistant'}: {turn['content'][:700]}" for turn in history[-4:]
    )
    return [
        {"role": "system", "content": PROMPT},
        {
            "role": "user",
            "content": (
                (f"Columns in the data: {', '.join(list(columns)[:60])}\n\n" if columns else "")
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
