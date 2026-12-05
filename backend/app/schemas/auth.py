"""JSON authentication contracts. Passwords are never public model fields."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator


def normalize_email(email: str) -> str:
    # Treat the whole address case-insensitively as an explicit application policy.
    return email.strip().casefold()


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    email: EmailStr = Field(max_length=320)
    password: SecretStr = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def canonical_email(cls, value):
        return normalize_email(value)


class RegisterRequest(Credentials):
    name: str = Field(min_length=1, max_length=255, strict=True)
    password: SecretStr = Field(min_length=12, max_length=128)

    @field_validator("name", mode="before")
    @classmethod
    def clean_name(cls, value):
        if isinstance(value, str):
            if any(not char.isprintable() for char in value):
                raise ValueError("Nome non valido.")
            return " ".join(value.split())
        return value


class LoginRequest(Credentials):
    pass


class PublicUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(gt=0)
