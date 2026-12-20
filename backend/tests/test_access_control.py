"""Who may choose a unit, change roles, and make changes with only a cookie."""
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.auth.service import auth_service
from app.core.config import Settings, settings
from app.main import app

PASSWORD = "test-only-password"


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _email() -> str:
    return f"{uuid.uuid4().hex[:10]}@example.com"


async def _sign_in(ac: AsyncClient, email: str) -> dict:
    response = await ac.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.mark.asyncio
async def test_registration_cannot_choose_a_unit():
    body = {"email": _email(), "password": PASSWORD, "name": "A"}
    async with _client() as ac:
        assert (await ac.post("/api/v1/auth/register", json={**body, "unit_id": "finance"})).status_code == 403
        created = await ac.post("/api/v1/auth/register", json=body)
    assert created.json()["unit_id"] == "default_unit"


@pytest.mark.asyncio
async def test_cookie_changes_need_the_csrf_token():
    email = _email()
    await auth_service.register(email, PASSWORD, "Cookie user")
    async with _client() as ac:
        await _sign_in(ac, email)  # the client now holds both cookies
        token = ac.cookies["csrf_token"]
        me = await ac.get("/api/v1/auth/me")
        assert me.status_code == 200 and me.headers["x-csrf-token"] == token
        create = lambda **headers: ac.post("/api/v1/chats", json={"title": "x"}, headers=headers)
        assert (await create()).status_code == 403
        assert (await create(**{"X-CSRF-Token": "wrong"})).status_code == 403
        assert (await create(**{"X-CSRF-Token": token})).status_code == 200


@pytest.mark.asyncio
async def test_only_tech_admin_manages_people(monkeypatch):
    admin_email, staff_email = _email(), _email()
    monkeypatch.setattr(settings, "SEED_TECH_ADMIN_EMAIL", admin_email)
    monkeypatch.setattr(settings, "SEED_TECH_ADMIN_PASSWORD", PASSWORD)
    await auth_service.ensure_seed_tech_admin()
    await auth_service.ensure_seed_tech_admin()  # a restart changes nothing
    staff = await auth_service.register(staff_email, PASSWORD, "Staff")
    grant = {"user_id": staff.id, "new_role": "unit_admin", "unit_id": "finance", "reason": "test"}
    async with _client() as ac:
        staff_headers = await _sign_in(ac, staff_email)
        assert (await ac.get("/api/v1/auth/admin/users", headers=staff_headers)).status_code == 403
        assert (await ac.post("/api/v1/auth/admin/role-grants", json=grant, headers=staff_headers)).status_code == 403

        admin_headers = await _sign_in(ac, admin_email)
        people = (await ac.get("/api/v1/auth/admin/users", headers=admin_headers)).json()
        assert "hashed_password" not in people[0]
        changed = await ac.post("/api/v1/auth/admin/role-grants", json=grant, headers=admin_headers)
        assert (changed.json()["role"], changed.json()["unit_id"]) == ("unit_admin", "finance")

        me = next(person for person in people if person["email"] == admin_email)
        own = {"user_id": me["id"], "new_role": "employee", "reason": "test"}
        assert (await ac.post("/api/v1/auth/admin/role-grants", json=own, headers=admin_headers)).status_code == 403


@pytest.mark.asyncio
async def test_seeding_never_promotes_an_existing_account(monkeypatch):
    email = _email()
    existing = await auth_service.register(email, PASSWORD, "Registered first")
    monkeypatch.setattr(settings, "SEED_TECH_ADMIN_EMAIL", email)
    monkeypatch.setattr(settings, "SEED_TECH_ADMIN_PASSWORD", PASSWORD)
    await auth_service.ensure_seed_tech_admin()
    assert (await auth_service.user_repo.get_by_id(existing.id)).role == "employee"


def test_half_configured_tech_admin_is_refused():
    with pytest.raises(RuntimeError):
        Settings(SEED_TECH_ADMIN_EMAIL="a@example.com", SEED_TECH_ADMIN_PASSWORD="").validate_runtime()
