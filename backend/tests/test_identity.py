import pytest
from httpx import ASGITransport, AsyncClient

from app.ai.orchestration import identity
from app.main import app
from tests.test_live_activity import _ask, _client, _upload, _user


@pytest.mark.parametrize("question", [
    "who are you?", "Who made you", "what is your name", "tum kaun ho", "tumhe kisne banaya?",
    "तुम कौन हो", "tera naam kya hai", "Are you ChatGPT?", "who built this",
])
def test_questions_about_the_assistant_are_recognised(question):
    assert identity.asks_who_you_are(question)
    assert "Zydrakon AI" in identity.reply(question) and "Raj Patil" in identity.reply(question)


@pytest.mark.parametrize("question", [
    "total amount by region", "who is the top customer", "which region made the most sales", "Mumbai ka debit total",
])
def test_data_questions_are_not_taken_for_identity_questions(question):
    assert not identity.asks_who_you_are(question)


@pytest.mark.asyncio
async def test_the_answer_comes_from_zydrakon_even_with_a_file_attached():
    _, headers = await _user()
    async with _client() as ac:
        file_id = (await _upload(ac, headers))["id"]
        chat_id, _ = await _ask(ac, headers, "tumhe kisne banaya hai?", [file_id])
        import asyncio
        for _ in range(40):
            messages = (await ac.get(f"/api/v1/chats/{chat_id}/messages", headers=headers)).json()
            if messages and messages[-1]["role"] == "assistant":
                break
            await asyncio.sleep(0.25)
    assert "Zydrakon AI" in messages[-1]["content"] and "Raj Patil" in messages[-1]["content"]


@pytest.mark.asyncio
async def test_health_exposes_brand_from_identity():
    async with _client() as ac:
        resp = await ac.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["brand"] == {"name": identity.NAME, "creator": identity.CREATOR}
