import re
from typing import List

# A message that is only a greeting or thanks is small talk, even with a file attached.
_SMALL_TALK = re.compile(
    r"(?:hi+|hello|hey|hii+|namaste|namaskar|good (?:morning|afternoon|evening)|"
    r"thanks?(?: you)?|thank u|shukriya|dhanyavad|ok(?:ay)?|bye)"
    r"(?:\s+(?:there|ji|bhai|so much|a lot))?[\s.!]*"
)

class IntentClassifier:
    @staticmethod
    def classify(question: str, file_ids: List[str]) -> str:
        q = question.lower().strip()
        
        # Policy Evaluation
        if any(w in q for w in [
            "policy", "violate", "violation", "compliance", "rule book", "rulebook",
            "sec-", "fin-", "breach", "illegal", "security check", "audit"
        ]):
            return "POLICY_EVALUATION"
            
        conceptual_time_travel = any(phrase in q for phrase in (
            "time travel", "time machine", "grandfather paradox", "bootstrap paradox",
        ))
        data_anchors = (
            "sheet", "spreadsheet", "dataset", "file", "timestamp", "time stamp",
            "row", "column", "record", "location", "employee", "travel log",
        )
        if conceptual_time_travel and not any(anchor in q for anchor in data_anchors):
            return "GENERAL_CHAT"

        if not file_ids or _SMALL_TALK.fullmatch(q):
            return "GENERAL_CHAT"
            
        # Data Inspection / Dataset overview
        inspection_phrases = (
            "schema", "columns", "headers", "preview", "inspect", "what is inside",
            "tell me about", "about the sheet", "about the file", "about the dataset",
            "about this sheet", "about this file", "about this dataset", "about this data",
            "explain sheet", "explain data", "explain the data", "explain dataset",
            "describe sheet", "describe data", "describe the data", "describe dataset",
            "data description", "dataset description", "dataset details", "what columns",
            "structure", "data profile", "sheet me kya hai", "dataset me kya hai",
            "overview of", "data overview", "sheet overview", "dataset overview",
            "what is this data", "what is this dataset", "what is this file",
            "what is in this", "what's in this", "whats in this", "what is in the data", "what is in the file",
            "what is in the sheet", "what is in the dataset", "what does this data", "what does this file",
            "what does this sheet", "what does the data", "ye data kya", "is file me kya", "is sheet me kya",
            "kiss chiz", "kis chiz", "kis cheez", "kis bare", "kis baare",
            "bare me", "baare me", "kya hai isme", "kya he isme", "isme kya hai",
            "data kya hai", "data kya he", "samjhao",
            "give me insights", "find insights", "key insights", "full analysis",
            "exploratory", "eda", "analyze this", "analyze data", "analyze dataset",
            "analyze the data", "analyze the dataset", "analyze the sheet",
            "data analysis karo", "insights batao",
            "tell me everything", "everything about", "sab kuch batao", "full report", "complete analysis",
        )
        analytical_exclusions = (
            "split", "sum", "total", "average", "avg", "count", "cout",
            "null", "missing", "blank", "empty", "duplicate",
            "bheja", "kisne", "transfer", "blocked", "peak", "external",
            "highest", "lowest", "top", "group", "filter", "where", "compare",
            "kitne", "kitni", "kitna", "by ", "per ", "wise",
        )
        if q in {"analyze", "insights", "summarize", "summary", "overview"}:
            return "DATA_INSPECTION"
        if any(w in q for w in inspection_phrases) and not any(w in q for w in analytical_exclusions):
            return "DATA_INSPECTION"
            
        if len(file_ids) > 1:
            return "MULTI_FILE_ANALYSIS"
            
        return "DATA_ANALYSIS"
