import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


async def _sign_in(ac, email):
    await ac.post("/api/v1/auth/register", json={"email": email, "password": "correct-horse-battery", "name": "Preview"})
    login = await ac.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-battery"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.mark.asyncio
async def test_preview_returns_the_first_rows_only_to_someone_allowed():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        owner = await _sign_in(ac, "preview-owner@example.com")
        other = await _sign_in(ac, "preview-other@example.com")
        csv = "city,sales\n" + "".join(f"Pune,{n}\n" for n in range(30))
        uploaded = await ac.post("/api/v1/files", headers=owner, files={"file": ("p.csv", csv, "text/csv")})
        file_id = uploaded.json()["id"]

        preview = await ac.get(f"/api/v1/files/{file_id}/preview", headers=owner)
        assert preview.status_code == 200
        body = preview.json()
        assert body["columns"] == ["city", "sales"]
        assert len(body["rows"]) == 20 and body["total_rows"] == 30

        assert (await ac.get(f"/api/v1/files/{file_id}/preview", headers=other)).status_code == 403
