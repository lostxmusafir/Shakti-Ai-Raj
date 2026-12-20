import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.asyncio
async def test_token_stops_working_after_sign_out():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/api/v1/auth/register", json={"email": "logout-check@example.com", "password": "correct-horse-battery", "name": "Logout Check"})
        login = await ac.post("/api/v1/auth/login", json={"email": "logout-check@example.com", "password": "correct-horse-battery"})
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert (await ac.get("/api/v1/chats", headers=headers)).status_code == 200

        assert (await ac.post("/api/v1/auth/logout", headers=headers)).status_code == 200
        assert (await ac.get("/api/v1/chats", headers=headers)).status_code == 401

        again = await ac.post("/api/v1/auth/login", json={"email": "logout-check@example.com", "password": "correct-horse-battery"})
        fresh = {"Authorization": f"Bearer {again.json()['access_token']}"}
        assert (await ac.get("/api/v1/chats", headers=fresh)).status_code == 200
