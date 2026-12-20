"""Live progress events, cancellation, access checks and chat housekeeping."""
import asyncio
import json
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.ai.orchestration.events import AnalysisEventHub, event_hub
from app.ai.orchestration.orchestrator import orchestrator
from app.auth.service import auth_service
from app.db.repository import BaseRepository
from app.main import app
from app.models.analysis import AnalysisRun
from app.models.message import ChatMessage

CSV = b"region,amount\nNorth,100\nSouth,250\nNorth,50\n"


async def _user(role: str = "employee", unit_id: str = "unit_live"):
    user = await auth_service.register(
        f"{uuid.uuid4().hex[:10]}@test.internal", "Password123!", "Test User", role=role, unit_id=unit_id
    )
    return user, {"Authorization": f"Bearer {auth_service.create_token_for_user(user)}"}


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _upload(ac: AsyncClient, headers, content: bytes = CSV, name: str = "sales.csv"):
    response = await ac.post("/api/v1/files", files={"file": (name, content, "text/csv")}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def _ask(ac: AsyncClient, headers, content: str, file_ids=(), title: str = "New Analysis"):
    chat = (await ac.post("/api/v1/chats", json={"title": title}, headers=headers)).json()
    sent = await ac.post(
        f"/api/v1/chats/{chat['id']}/messages",
        json={"content": content, "file_ids": list(file_ids)},
        headers=headers,
    )
    return chat["id"], sent


def _parse_sse(text: str):
    events = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "event" in fields:
            events.append((fields["event"], json.loads(fields.get("data", "{}"))))
    return events


@pytest.mark.asyncio
async def test_hub_gives_every_listener_the_full_story():
    hub = AnalysisEventHub()
    hub.open("a1")
    hub.publish("a1", "analysis.status", {"status": "understanding"})

    async def collect():
        return [event["type"] async for event in hub.subscribe("a1") if event]

    listeners = [asyncio.create_task(collect()) for _ in range(2)]
    await asyncio.sleep(0)
    hub.publish("a1", "analysis.completed", {})
    hub.close("a1")
    expected = ["analysis.status", "analysis.completed"]
    assert await asyncio.gather(*listeners) == [expected, expected]
    assert await collect() == expected  # joining late still replays


def test_hub_forgets_old_finished_runs():
    hub = AnalysisEventHub(max_finished=3)
    for index in range(10):
        hub.open(f"a{index}")
        hub.close(f"a{index}")
    assert [hub.has(f"a{index}") for index in range(10)] == [False] * 7 + [True] * 3


@pytest.mark.asyncio
async def test_steps_describe_real_work_and_are_kept_with_the_answer():
    _, headers = await _user()
    async with _client() as ac:
        stored = await _upload(ac, headers)
        chat_id, sent = await _ask(ac, headers, "total amount by region", [stored["id"]])
        analysis_id = sent.json()["analysis_id"]
        stream = await ac.get(f"/api/v1/analysis/{analysis_id}/events", headers=headers)
        messages = (await ac.get(f"/api/v1/chats/{chat_id}/messages", headers=headers)).json()

    events = _parse_sse(stream.text)
    assert events[-1][0] == "analysis.completed"
    steps = {data["key"]: data for kind, data in events if kind == "analysis.step"}
    assert [*steps] == ["understand", "open_data", "plan", "validate", "execute", "verify", "answer"]
    assert "3 rows, 2 columns" in steps["open_data"]["detail"]
    assert steps["execute"]["data"]["sql"].lstrip().upper().startswith(("SELECT", "WITH"))

    reply = messages[-1]
    assert reply["role"] == "assistant"
    assert [step["key"] for step in reply["metadata"]["activity"]] == [*steps]
    assert all(step["state"] != "running" for step in reply["metadata"]["activity"])


@pytest.mark.asyncio
async def test_reply_is_stored_before_completion_is_announced(monkeypatch):
    _, headers = await _user()
    message_repo = BaseRepository("chat_messages", ChatMessage)
    seen = []
    original = event_hub.publish

    def spy(analysis_id, event_type, data):
        if event_type == "analysis.completed":
            seen.append(
                any(d.get("analysis_id") == analysis_id and d["role"] == "assistant"
                    for d in message_repo.collection.docs.values())
            )
        original(analysis_id, event_type, data)

    monkeypatch.setattr(event_hub, "publish", spy)
    async with _client() as ac:
        await _ask(ac, headers, "hello there")
    assert seen == [True]


@pytest.mark.asyncio
async def test_failed_run_records_reference_and_marks_the_step(monkeypatch):
    _, headers = await _user()

    async def boom(analysis_id, *args, **kwargs):
        await orchestrator._step(analysis_id, "answer", "Writing the answer")
        raise RuntimeError("secret provider detail")

    monkeypatch.setattr(orchestrator, "_handle_general_chat", boom)
    async with _client() as ac:
        _, sent = await _ask(ac, headers, "hello there")
        analysis_id = sent.json()["analysis_id"]
        run = (await ac.get(f"/api/v1/analysis/{analysis_id}", headers=headers)).json()
        stream = await ac.get(f"/api/v1/analysis/{analysis_id}/events", headers=headers)
    assert run["status"] == "failed"
    assert run["error"].startswith("Analysis failed. Reference: req_")
    assert run["activity"][-1]["state"] == "failed"
    assert _parse_sse(stream.text)[-1][0] == "analysis.failed"
    assert "secret provider detail" not in stream.text


@pytest.mark.asyncio
async def test_a_greeting_survives_a_slow_ai_service_without_leaking_details(monkeypatch):
    _, headers = await _user()

    async def boom(*args, **kwargs):
        raise RuntimeError("secret provider detail")

    monkeypatch.setattr(orchestrator, "_stream_with_failover", boom)
    monkeypatch.setattr(orchestrator, "_generate_with_failover", boom)
    async with _client() as ac:
        chat_id, sent = await _ask(ac, headers, "hello there")
        run = (await ac.get(f"/api/v1/analysis/{sent.json()['analysis_id']}", headers=headers)).json()
        reply = (await ac.get(f"/api/v1/chats/{chat_id}/messages", headers=headers)).json()[-1]
    assert run["status"] == "completed"
    assert "slow to respond" in reply["content"] and "secret provider detail" not in reply["content"]


@pytest.mark.asyncio
async def test_stopping_a_run_discards_its_late_answer(monkeypatch):
    user, headers = await _user()
    run_repo = BaseRepository("analysis_runs", AnalysisRun)
    release = asyncio.Event()
    started = asyncio.Event()

    async def slow(*args, **kwargs):
        started.set()
        await release.wait()
        return "too late"

    monkeypatch.setattr(orchestrator, "_stream_with_failover", slow)
    async with _client() as ac:
        chat = (await ac.post("/api/v1/chats", json={}, headers=headers)).json()
        sending = asyncio.create_task(
            ac.post(f"/api/v1/chats/{chat['id']}/messages", json={"content": "hello there"}, headers=headers)
        )
        await asyncio.wait_for(started.wait(), 5)
        active = (await ac.get(f"/api/v1/chats/{chat['id']}/active-analysis", headers=headers)).json()
        stopped = await ac.post(f"/api/v1/analysis/{active['analysis_id']}/cancel", headers=headers)
        assert stopped.json()["status"] == "cancelled"
        release.set()
        await sending
        messages = (await ac.get(f"/api/v1/chats/{chat['id']}/messages", headers=headers)).json()
        after = (await ac.get(f"/api/v1/chats/{chat['id']}/active-analysis", headers=headers)).json()
    assert [m["role"] for m in messages] == ["user"]
    assert (await run_repo.get_by_id(active["analysis_id"])).status == "cancelled"
    assert after["analysis_id"] is None


@pytest.mark.asyncio
async def test_cancelling_a_finished_run_keeps_its_result():
    _, headers = await _user()
    async with _client() as ac:
        _, sent = await _ask(ac, headers, "hello there")
        response = await ac.post(f"/api/v1/analysis/{sent.json()['analysis_id']}/cancel", headers=headers)
    assert response.json()["status"] == "completed"


@pytest.mark.asyncio
async def test_event_stream_requires_the_owner():
    _, owner = await _user()
    _, other = await _user()
    async with _client() as ac:
        _, sent = await _ask(ac, owner, "hello there")
        url = f"/api/v1/analysis/{sent.json()['analysis_id']}/events"
        assert (await ac.get(url)).status_code == 401
    async with _client() as ac:
        assert (await ac.get(url, headers=other)).status_code == 403


@pytest.mark.asyncio
async def test_colleague_cannot_analyze_a_file_by_guessing_its_id():
    _, owner = await _user()
    _, colleague = await _user()
    async with _client() as ac:
        stored = await _upload(ac, owner)
        _, denied = await _ask(ac, colleague, "show all rows", [stored["id"]])
        _, missing = await _ask(ac, colleague, "show all rows", ["nope"])
    assert denied.status_code == 403
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_other_unit_user_cannot_mutate_or_delete_resources():
    _, owner = await _user(unit_id="unit_one")
    _, outsider = await _user(unit_id="unit_two")
    async with _client() as ac:
        stored = await _upload(ac, owner)
        _, sent = await _ask(ac, owner, "hello there", [stored["id"]])
        analysis_id = sent.json()["analysis_id"]

        assert (await ac.post(f"/api/v1/analysis/{analysis_id}/cancel", headers=outsider)).status_code == 403
        assert (await ac.post(f"/api/v1/analysis/{analysis_id}/resume", json={"response": "x"}, headers=outsider)).status_code == 403
        assert (await ac.post(f"/api/v1/analysis/{analysis_id}/feedback", json={"category": "correct"}, headers=outsider)).status_code == 403
        listed = (await ac.get("/api/v1/files", headers=outsider)).json()
        assert all(item["id"] != stored["id"] for item in listed)
        assert (await ac.delete(f"/api/v1/files/{stored['id']}", headers=outsider)).status_code == 403


@pytest.mark.asyncio
async def test_feedback_ignores_a_path_sent_by_the_client(tmp_path):
    secret = tmp_path / "secret.csv"
    secret.write_text("salary\n999999\n")
    _, headers = await _user()
    async with _client() as ac:
        _, sent = await _ask(ac, headers, "hello there")
        response = await ac.post(
            f"/api/v1/analysis/{sent.json()['analysis_id']}/feedback",
            json={
                "category": "incorrect_answer",
                "correction_sql": "SELECT * FROM dataset",
                "dataset_path": str(secret),
            },
            headers=headers,
        )
    assert response.status_code == 200
    assert "999999" not in response.text


@pytest.mark.asyncio
async def test_follow_up_questions_receive_the_latest_turns():
    repo = orchestrator.message_repo
    chat_id = uuid.uuid4().hex
    for index in range(20):
        await repo.create(ChatMessage(
            chat_id=chat_id, user_id="u", role="user" if index % 2 == 0 else "assistant", content=f"turn {index}"
        ))
    history = await orchestrator._get_chat_history(chat_id, "next question", limit=4)
    assert [item["content"] for item in history] == ["turn 16", "turn 17", "turn 18", "turn 19"]


@pytest.mark.asyncio
async def test_policy_check_does_not_call_unchecked_data_clean():
    from app.policies.service import policy_service
    await policy_service.ensure_seed_policies()
    _, headers = await _user(unit_id="default_unit")
    async with _client() as ac:
        stored = await _upload(ac, headers, b"city,population\nPune,7\n", "cities.csv")
        chat_id, _ = await _ask(ac, headers, "check against the email security policy", [stored["id"]])
        with_file = (await ac.get(f"/api/v1/chats/{chat_id}/messages", headers=headers)).json()[-1]["content"]
        chat_id, _ = await _ask(ac, headers, "what does the expense policy say?")
        without_file = (await ac.get(f"/api/v1/chats/{chat_id}/messages", headers=headers)).json()[-1]["content"]
    assert "could not be checked" in with_file
    assert "No policy violations" not in with_file
    assert "must not exceed 5000" in without_file


@pytest.mark.asyncio
async def test_chat_is_named_after_its_first_question_and_can_be_renamed():
    _, headers = await _user()
    _, other = await _user()
    async with _client() as ac:
        chat_id, _ = await _ask(ac, headers, "hello there")
        named = (await ac.get(f"/api/v1/chats/{chat_id}", headers=headers)).json()
        renamed = await ac.patch(f"/api/v1/chats/{chat_id}", json={"title": "  Q4   review "}, headers=headers)
        denied = await ac.patch(f"/api/v1/chats/{chat_id}", json={"title": "x"}, headers=other)
    assert named["title"] == "hello there"
    assert renamed.json()["title"] == "Q4 review"
    assert denied.status_code == 403


@pytest.mark.asyncio
async def test_deleting_a_chat_removes_its_messages_and_runs():
    _, headers = await _user()
    async with _client() as ac:
        chat_id, _ = await _ask(ac, headers, "hello there")
        assert (await ac.delete(f"/api/v1/chats/{chat_id}", headers=headers)).status_code == 200
    assert await BaseRepository("chat_messages", ChatMessage).count({"chat_id": chat_id}) == 0
    assert await BaseRepository("analysis_runs", AnalysisRun).count({"chat_id": chat_id}) == 0


@pytest.mark.asyncio
async def test_upload_limits(monkeypatch):
    from app.core.config import settings
    _, headers = await _user()
    async with _client() as ac:
        empty = await ac.post("/api/v1/files", files={"file": ("a.csv", b"", "text/csv")}, headers=headers)
        monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_BYTES", 10)
        large = await ac.post("/api/v1/files", files={"file": ("a.csv", CSV, "text/csv")}, headers=headers)
    assert empty.json()["error"]["code"] == "EMPTY_FILE"
    assert large.json()["error"]["code"] == "FILE_TOO_LARGE"


@pytest.mark.asyncio
async def test_highest_first_lists_every_group_but_highest_picks_one():
    _, headers = await _user()
    data = b"region,amount\nN,5\nS,9\nS,1\nE,2\n"
    async with _client() as ac:
        file_id = (await _upload(ac, headers, data, "regions.csv"))["id"]
        counts = {}
        for question in ("Show total amount by region, highest first", "Show total amount by region, lowest first",
                         "Which region has the highest total amount?"):
            chat_id, _ = await _ask(ac, headers, question, [file_id])
            reply = (await ac.get(f"/api/v1/chats/{chat_id}/messages", headers=headers)).json()[-1]
            counts[question] = [row["region"] for row in reply["metadata"]["result"]["rows"]]
    assert list(counts.values()) == [["S", "N", "E"], ["E", "N", "S"], ["S"]]


@pytest.mark.asyncio
async def test_another_user_cannot_read_the_rows_or_events_of_someones_answer():
    _, owner = await _user()
    _, stranger = await _user()
    async with _client() as ac:
        file_id = (await _upload(ac, owner))["id"]
        _, sent = await _ask(ac, owner, "total amount by region", [file_id])
        analysis_id = sent.json()["analysis_id"]
        for path in ("rows", "events"):
            assert (await ac.get(f"/api/v1/analysis/{analysis_id}/{path}", headers=stranger)).status_code == 403
        assert (await ac.get(f"/api/v1/analysis/{analysis_id}/rows")).status_code in (401, 403)
