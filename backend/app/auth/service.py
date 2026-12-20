import logging
from app.core.config import settings
from app.core.exceptions import UnauthorizedError, AppException
from app.db.repository import BaseRepository
from app.models.user import User
from app.auth.security import hash_password, verify_password, create_access_token

logger = logging.getLogger(__name__)

class AuthService:
    def __init__(self):
        self.user_repo = BaseRepository("users", User)

    async def ensure_seed_admin(self):
        """Seed super administrator if not present."""
        # Sign-in looks accounts up by lower-cased email, so the seed must match.
        seed_email = settings.SEED_ADMIN_EMAIL.lower().strip()
        existing = await self.user_repo.find_one({"email": seed_email})
        if not existing:
            logger.info(f"Seeding default super administrator: {settings.SEED_ADMIN_EMAIL}")
            admin_user = User(
                email=seed_email,
                name=settings.SEED_ADMIN_NAME,
                hashed_password=hash_password(settings.SEED_ADMIN_PASSWORD),
                role="super_admin",
                unit_id="global",
                status="active"
            )
            await self.user_repo.create(admin_user)

    async def ensure_seed_tech_admin(self):
        """Create the first technical administrator from settings. Never promotes an existing account."""
        email = settings.SEED_TECH_ADMIN_EMAIL.lower().strip()
        if not email or not settings.SEED_TECH_ADMIN_PASSWORD:
            return
        existing = await self.user_repo.find_one({"email": email})
        if existing:
            if existing.role != "tech_admin":
                logger.warning("SEED_TECH_ADMIN_EMAIL belongs to an existing account, so no technical administrator was created.")
            return
        await self.register(
            email, settings.SEED_TECH_ADMIN_PASSWORD, "Technical Administrator", role="tech_admin", unit_id="global"
        )

    _decoy: str = ""

    def _decoy_hash(self) -> str:
        if not self._decoy:
            self._decoy = hash_password("decoy-password-for-timing")
        return self._decoy

    async def authenticate(self, email: str, password: str) -> User:
        user = await self.user_repo.find_one({"email": email.lower().strip()})
        if not user:
            # Do the same hashing work as for a real account so response time does not reveal which emails exist.
            verify_password(password, self._decoy_hash())
            raise UnauthorizedError("Incorrect email or password.")
        if not verify_password(password, user.hashed_password):
            raise UnauthorizedError("Incorrect email or password.")
        if user.status != "active":
            raise AppException("ACCOUNT_DISABLED", "Your account has been deactivated.", status_code=403)
        return user

    async def register(self, email: str, password: str, name: str, role: str = "employee", unit_id: str = "default_unit") -> User:
        existing = await self.user_repo.find_one({"email": email.lower().strip()})
        if existing:
            raise AppException("USER_EXISTS", "A user with this email already exists.", status_code=400)
        
        user = User(
            email=email.lower().strip(),
            name=name.strip(),
            hashed_password=hash_password(password),
            role=role,
            unit_id=unit_id,
            status="active"
        )
        return await self.user_repo.create(user)

    def create_token_for_user(self, user: User) -> str:
        payload = {
            "sub": user.id,
            "email": user.email,
            "role": user.role,
            "unit_id": user.unit_id
        }
        return create_access_token(payload)

auth_service = AuthService()
