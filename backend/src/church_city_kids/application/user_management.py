from dataclasses import replace
from typing import Protocol
from uuid import UUID

from church_city_kids.application.create_user import (
    PasswordHasherProtocol,
    UsernameAlreadyExistsError,
)
from church_city_kids.application.update_user_status import UserNotFoundError
from church_city_kids.domain.user import (
    User,
    UserRole,
    normalize_username,
    validate_password,
)


class UserManagementConflictError(Exception):
    pass


class UserManagementRepository(Protocol):
    def get_by_id(self, user_id: UUID) -> User | None: ...

    def get_by_username(self, username: str) -> User | None: ...

    def list_all(self) -> list[User]: ...

    def update_profile(self, user: User) -> None: ...

    def update_password_hash(self, user_id: UUID, password_hash: str) -> None: ...


def get_managed_user(repository: UserManagementRepository, user_id: UUID) -> User:
    user = repository.get_by_id(user_id)
    if user is None:
        raise UserNotFoundError("User not found")
    return user


def ensure_admin_remains(
    repository: UserManagementRepository,
    user: User,
    *,
    role: UserRole,
    is_active: bool,
) -> None:
    if user.role != "admin" or not user.is_active:
        return
    if role == "admin" and is_active:
        return

    if not any(
        other.id != user.id and other.is_active and other.role == "admin"
        for other in repository.list_all()
    ):
        raise UserManagementConflictError("Cannot remove the last active administrator")


def authorize_user_status_change(
    repository: UserManagementRepository,
    *,
    actor_id: UUID,
    user_id: UUID,
    is_active: bool,
) -> None:
    user = get_managed_user(repository, user_id)
    ensure_admin_remains(repository, user, role=user.role, is_active=is_active)
    if not is_active and user.id == actor_id:
        raise UserManagementConflictError("Cannot deactivate own account")


def update_user_profile(
    repository: UserManagementRepository,
    *,
    actor_id: UUID,
    user_id: UUID,
    username: str | None,
    role: UserRole | None,
) -> User:
    user = get_managed_user(repository, user_id)
    updated_username = (
        user.username if username is None else normalize_username(username)
    )
    updated_role = user.role if role is None else role

    if updated_role not in ("admin", "volunteer"):
        raise ValueError("Invalid user role")

    ensure_admin_remains(repository, user, role=updated_role, is_active=user.is_active)
    if user.id == actor_id and updated_role != user.role:
        raise UserManagementConflictError("Cannot change own administrator role")

    if username is not None:
        existing = repository.get_by_username(updated_username)
        if existing is not None and existing.id != user.id:
            raise UsernameAlreadyExistsError("Username already exists")

    updated = replace(user, username=updated_username, role=updated_role)
    repository.update_profile(updated)
    return updated


def reset_user_password(
    repository: UserManagementRepository,
    password_hasher: PasswordHasherProtocol,
    *,
    actor_id: UUID,
    user_id: UUID,
    new_password: str,
) -> None:
    user = get_managed_user(repository, user_id)
    if user.id == actor_id:
        raise UserManagementConflictError(
            "Use the current-password endpoint for your own account"
        )

    validate_password(new_password)
    repository.update_password_hash(user.id, password_hasher.hash(new_password))
