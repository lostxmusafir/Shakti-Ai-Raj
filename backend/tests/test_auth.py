import pytest
from app.auth.security import hash_password, verify_password, create_access_token, decode_access_token
from app.auth.service import AuthService
from app.models.user import User

@pytest.mark.asyncio
async def test_password_hashing():
    pwd = "SecretPassword123!"
    hashed = hash_password(pwd)
    assert hashed != pwd
    assert verify_password(pwd, hashed) is True
    assert verify_password("WrongPassword", hashed) is False

@pytest.mark.asyncio
async def test_jwt_token_flow():
    payload = {"sub": "user_123", "role": "employee", "unit_id": "unit_a"}
    token = create_access_token(payload)
    assert isinstance(token, str)
    decoded = decode_access_token(token)
    assert decoded is not None
    assert decoded["sub"] == "user_123"
    assert decoded["role"] == "employee"

@pytest.mark.asyncio
async def test_auth_service_registration_and_login():
    auth_svc = AuthService()
    email = "testuser@company.internal"
    pwd = "MySecurePassword"
    
    # Register
    user = await auth_svc.register(email, pwd, "Test User", role="employee", unit_id="unit_1")
    assert user.email == email
    assert user.role == "employee"

    # Authenticate
    auth_user = await auth_svc.authenticate(email, pwd)
    assert auth_user.id == user.id

    # Bad password
    with pytest.raises(Exception):
        await auth_svc.authenticate(email, "WrongPassword")


@pytest.mark.asyncio
async def test_login_with_unknown_email_still_does_password_hashing_work(monkeypatch):
    from app.auth import service as service_module
    from app.core.exceptions import UnauthorizedError

    calls = []
    real = service_module.verify_password
    monkeypatch.setattr(service_module, "verify_password", lambda p, h: calls.append(h) or real(p, h))
    with pytest.raises(UnauthorizedError):
        await AuthService().authenticate("nobody-here@example.com", "whatever-password")
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_short_window_check_does_not_reset_a_long_window_count():
    from app.core.rate_limit import RateLimitRule, RateLimitService
    from app.db.mongodb import MongoDBManager

    if not MongoDBManager.is_mock:
        pytest.skip("local counters only apply in mock mode")
    service = RateLimitService()
    hourly = RateLimitRule(2, 3600)
    await service.check("upload", "u1", hourly)
    await service.check("login", "ip", RateLimitRule(5, 60))
    allowed, _, _ = await service.check("upload", "u1", hourly)
    assert allowed
    allowed, _, _ = await service.check("upload", "u1", hourly)
    assert not allowed


def test_registration_rejects_a_password_longer_than_bcrypt_reads():
    from pydantic import ValidationError
    from app.schemas.auth import RegisterRequest

    RegisterRequest(email="a@example.com", password="a" * 72, name="A")
    with pytest.raises(ValidationError):
        RegisterRequest(email="a@example.com", password="पासवर्ड" * 12, name="A")


class _FakeRequest:
    def __init__(self, host):
        self.client = type("Client", (), {"host": host})()


def test_dev_quick_login_only_in_development_from_this_machine(monkeypatch):
    from app.api.v1.routes import auth as auth_routes

    monkeypatch.setattr(auth_routes.settings, "ENABLE_DEV_QUICK_LOGIN", True)
    monkeypatch.setattr(auth_routes.settings, "ENVIRONMENT", "development")
    assert auth_routes._dev_quick_login_allowed(_FakeRequest("127.0.0.1")) is True
    assert auth_routes._dev_quick_login_allowed(_FakeRequest("10.0.0.5")) is False
    monkeypatch.setattr(auth_routes.settings, "ENVIRONMENT", "production")
    assert auth_routes._dev_quick_login_allowed(_FakeRequest("127.0.0.1")) is False
    monkeypatch.setattr(auth_routes.settings, "ENVIRONMENT", "staging")
    assert auth_routes._dev_quick_login_allowed(_FakeRequest("127.0.0.1")) is False
    monkeypatch.setattr(auth_routes.settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(auth_routes.settings, "ENABLE_DEV_QUICK_LOGIN", False)
    assert auth_routes._dev_quick_login_allowed(_FakeRequest("127.0.0.1")) is False


@pytest.mark.asyncio
async def test_dev_demo_user_is_created_once_with_the_requested_role():
    auth_svc = AuthService()
    first = await auth_svc.ensure_dev_user("tech_admin")
    again = await auth_svc.ensure_dev_user("tech_admin")
    assert first.id == again.id
    assert first.role == "tech_admin"
    assert (await auth_svc.ensure_dev_user("employee")).role == "employee"
