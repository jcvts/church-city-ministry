from dataclasses import dataclass
from typing import Protocol
from uuid import UUID, uuid4

from church_city_kids.domain.user import (
    User,
    UserRole,
    normalize_username,
    validate_password,
)


@dataclass(frozen=True)
class CreateUserRequest:
    username: str
    password: str
    role: UserRole = "volunteer"


class CreateUserRepository(Protocol):
    def get_by_username(self, username: str) -> User | None: ...

    def add(self, user: User) -> None: ...


class PasswordHasherProtocol(Protocol):
    def hash(self, password: str) -> str: ...


class UsernameAlreadyExistsError(Exception):
    pass


def create_user(
    request: CreateUserRequest,
    repository: CreateUserRepository,
    password_hasher: PasswordHasherProtocol,
) -> UUID:
    username = normalize_username(request.username)
    validate_password(request.password)

    if request.role not in ("admin", "volunteer"):
        raise ValueError("Invalid user role")

    existing_user = repository.get_by_username(username)

    if existing_user is not None:
        raise UsernameAlreadyExistsError("Username already exists")

    user = User(
        id=uuid4(),
        username=username,
        password_hash=password_hasher.hash(request.password),
        is_active=True,
        role=request.role,
    )

    repository.add(user)

    return user.id
