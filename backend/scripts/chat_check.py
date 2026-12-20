"""Scripted 6-turn follow-up check against a local backend (default http://localhost:8001).

Creates a throwaway user, uploads a small synthetic CSV, and verifies:
  1. null columns
  2. which values
  3. only Delhi
  4. by business unit
  5. and by region
  6. new unrelated question (must not be rewritten)
"""
import io
import json
import os
import sys
import time
import urllib.request

BASE = os.environ.get("API_BASE", "http://localhost:8001").rstrip("/")


def _req(method: str, path: str, token: str | None = None, body=None, content_type="application/json"):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        if content_type == "application/json":
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = content_type
        else:
            data = body
            headers["Content-Type"] = content_type
    req = urllib.request.Request(f"{BASE}{path}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _upload_csv(token: str) -> str:
    boundary = "----ZydrakonCheckBoundary"
    csv_bytes = (
        "region,business_unit,employee_id,debit_amount\n"
        "Delhi,BU-01,E1,100\n"
        "Delhi,BU-02,,200\n"
        "Mumbai,BU-01,E3,300\n"
        "Mumbai,BU-02,,400\n"
        "Pune,BU-01,E5,500\n"
    ).encode("utf-8")
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="followup_check.csv"\r\n'
        "Content-Type: text/csv\r\n\r\n"
    ).encode("utf-8") + csv_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    res = _req("POST", "/api/v1/files", token=token, body=body, content_type=f"multipart/form-data; boundary={boundary}")
    return res["id"]


def _wait_reply(token: str, chat_id: str, expected_count: int) -> dict:
    for _ in range(120):
        msgs = _req("GET", f"/api/v1/chats/{chat_id}/messages", token=token)
        if len(msgs) >= expected_count and msgs[-1]["role"] == "assistant":
            return msgs[-1]
        time.sleep(0.5)
    raise TimeoutError(f"Timed out waiting for reply #{expected_count}")


def main() -> int:
    email = f"chatcheck_{int(time.time())}@example.local"
    password = os.environ.get("CHAT_CHECK_PASSWORD", "ThrowawayPass123!")
    _req("POST", "/api/v1/auth/register", body={"email": email, "password": password, "name": "Chat Check"})
    login = _req("POST", "/api/v1/auth/login", body={"email": email, "password": password})
    token = login["access_token"]
    file_id = _upload_csv(token)
    chat_id = _req("POST", "/api/v1/chats", token=token, body={"title": "6-turn follow-up check"})["id"]

    turns = [
        "Which columns have null values?",
        "which values?",
        "ab sirf Delhi ke liye",
        "total debit_amount by business_unit",
        "and by region?",
        "who are you?",
    ]
    for idx, q in enumerate(turns, start=1):
        _req("POST", f"/api/v1/chats/{chat_id}/messages", token=token, body={"content": q, "file_ids": [file_id]})
        reply = _wait_reply(token, chat_id, idx * 2)
        steps = (reply.get("metadata") or {}).get("activity") or []
        understand = next((s.get("detail") for s in steps if s.get("key") == "understand"), "")
        print(f"Turn {idx}: {q!r} -> [{understand}]")
        if idx == 6:
            assert "Understood as:" not in (understand or ""), f"Unrelated question was rewritten: {understand}"
            assert "Zydrakon AI" in reply["content"], f"Expected identity answer, got: {reply['content'][:120]}"
    print("6-turn follow-up check completed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
