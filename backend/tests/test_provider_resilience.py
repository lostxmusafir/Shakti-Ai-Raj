from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest

from app.ai.planning.schemas import AggregateOperation, AnalysisPlan
from app.ai.providers.mistral_provider import MAX_NETWORK_FAILURES, MistralAIProvider
from app.ai.verification.verifier import ResultVerifier


def _provider():
    return MistralAIProvider(api_keys=[f"test-key-{number}" for number in range(7)])


@pytest.mark.asyncio
async def test_unreachable_host_is_not_retried_for_every_key():
    with patch("httpx.AsyncClient.post", side_effect=httpx.ConnectTimeout("down")) as post:
        with pytest.raises(httpx.ConnectTimeout):
            await _provider().generate([{"role": "user", "content": "hi"}])
    assert post.call_count == MAX_NETWORK_FAILURES


@pytest.mark.asyncio
async def test_stream_cut_midway_is_not_started_again():
    async def lines():
        yield 'data: {"choices": [{"delta": {"content": "Hello"}}]}'
        raise httpx.ReadError("cut")

    class Stream:
        async def __aenter__(self):
            return SimpleNamespace(status_code=200, headers={}, raise_for_status=lambda: None, aiter_lines=lines)

        async def __aexit__(self, *_):
            return False

    received = []
    with patch("httpx.AsyncClient.stream", return_value=Stream()):
        with pytest.raises(httpx.ReadError):
            async for part in _provider().stream([{"role": "user", "content": "hi"}]):
                received.append(part)
    assert received == ["Hello"]


def test_grouped_sql_is_not_failed_against_its_own_first_row():
    rows = [{"month": 1, "total": 10.5}, {"month": 2, "total": 20.0}]
    plan = AnalysisPlan(
        intent="time_series", question="total by month", datasets=[], group_by=["month"],
        aggregations=[AggregateOperation(function="sum", column="amount", alias="total")],
        sql_query="SELECT 1",
    )
    result = {"columns": ["month", "total"], "rows": rows, "row_count": 2, "recompute": rows[0]}
    gates = {check["gate"]: check["status"] for check in ResultVerifier.verify(plan, result, {})["checks"]}
    assert gates["V3_RECOMPUTE"] == "not_applicable"
    assert gates["V7_SEMANTIC"] == "passed"
