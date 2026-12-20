from typing import Optional
from pydantic import field_validator, BaseModel, EmailStr, Field

class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)  # bcrypt reads at most 72 bytes
    name: str = Field(min_length=1, max_length=80)
    role: Optional[str] = "employee"
    unit_id: Optional[str] = "default_unit"

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        # bcrypt reads 72 bytes, and a password of non-English letters uses 2 to 4 bytes each.
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password is too long. Use at most 72 bytes (about 24 letters if it is not in English).")
        return value

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserResponse"

class UserResponse(BaseModel):
    id: str
    email: str
    name: str
    role: str
    unit_id: Optional[str] = None
    status: str

class RoleGrantRequest(BaseModel):
    user_id: str
    new_role: str
    reason: str
    # Moves the person to this unit as well. Left out, their unit stays as it is.
    unit_id: Optional[str] = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,60}$")
