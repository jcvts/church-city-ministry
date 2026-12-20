from dataclasses import dataclass
from typing import Literal
from uuid import UUID

UserRole = Literal["admin", "volunteer"]


@dataclass
class User:
    id: UUID
    username: str
    password_hash: str
    is_active: bool = True
    role: UserRole = "volunteer"


def normalize_username(username: str) -> str:
    username = username.strip()
    if not username:
        raise ValueError("Username cannot be blank")
    if len(username) > 100:
        raise ValueError("Username cannot contain more than 100 characters")
    return username


def validate_password(password: str) -> None:
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters")
    if not password.strip():
        raise ValueError("Password cannot contain only whitespace")
