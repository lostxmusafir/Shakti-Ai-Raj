"""Who the assistant is and who made it, answered without depending on a language model."""
import re

NAME = "Zydrakon AI"
CREATOR = "Raj Patil"

STATEMENT = f"You are {NAME}, an AI data analyst created by {CREATOR}. If anyone asks who you are, what your name is, or who made, built, trained or owns you, say you are {NAME}, made by {CREATOR}. Never claim to be another assistant or name another company as your maker."

_ASKS = re.compile(
    r"(?:\bwho\s+(?:are|r)\s+(?:you|u)\b|\bwho\s+(?:made|built|created|developed|trained|owns|invented|designed|programmed)\s+(?:you|u|this)\b"
    r"|\b(?:your|ur|tera|tumhara|aapka|apka)\s+(?:name|naam|creator|developer|maker|owner)\b|\bwhat(?:'s|\s+is)?\s+your\s+name\b"
    r"|\b(?:tum|tu|aap)\s+kaun\b|\btumhe\s+kisne\b|\btujhe\s+kisne\b|\baapko\s+kisne\b|\bkisne\s+(?:banaya|banai|bnaya|banaaya)\b"
    r"|\b(?:tera|tumhara|aapka)\s+(?:malik|banane\s+wala)\b|\bwhich\s+(?:ai|model|llm|company)\s+(?:are|r)\s+(?:you|u)\b|\bare\s+you\s+(?:chatgpt|gpt|gemini|claude|mistral|openai)\b"
    r"|तुम\s+कौन|आप\s+कौन|तुम्हें\s+किसने|तुझे\s+किसने|आपको\s+किसने|किसने\s+बनाया|तुम्हारा\s+नाम|तेरा\s+नाम|आपका\s+नाम)",
    re.IGNORECASE,
)


def asks_who_you_are(question: str) -> bool:
    return bool(_ASKS.search(question or ""))


def reply(question: str) -> str:
    text = question or ""
    if re.search(r"[\u0900-\u097F]", text):
        return f"मैं {NAME} हूँ, एक AI डेटा एनालिस्ट। मुझे {CREATOR} ने बनाया है। अपनी CSV या Excel फ़ाइल अपलोड करके कोई भी सवाल पूछिए।"
    hinglish = re.search(r"\b(?:tum|tu|aap|kaun|kisne|tera|tumhara|aapka|naam|banaya|bnaya)\b", text, re.IGNORECASE)
    if hinglish:
        return f"Main **{NAME}** hoon, ek AI data analyst. Mujhe **{CREATOR}** ne banaya hai. Apni CSV ya Excel file upload karke kuch bhi poochiye."
    return f"I'm **{NAME}**, an AI data analyst created by **{CREATOR}**. Upload a CSV or Excel file and ask me anything about it."
