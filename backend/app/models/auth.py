from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("username")
    @classmethod
    def clean_username(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("用户名不能为空")
        return value


class PublicUser(BaseModel):
    id: str = Field(json_schema_extra={"format": "uuid"})
    username: str
    role: Literal["admin", "member"]

    @field_validator("id")
    @classmethod
    def uuid_string(cls, value):
        return str(UUID(value))


class AuthResponse(BaseModel):
    user: PublicUser
    csrfToken: str
    expiresAt: datetime


@dataclass(frozen=True)
class UserRecord:
    id: str
    username: str
    password_hash: str
    role: str


@dataclass(frozen=True)
class SessionRecord:
    token_hash: str
    user: UserRecord
    expires_at: datetime
