from dataclasses import dataclass
from datetime import date
from typing import Protocol
from uuid import UUID

from church_city_kids.application.add_child_guardian import (
    AddChildGuardianRepository,
    AddChildGuardianRequest,
    add_child_guardian,
)
from church_city_kids.application.registration import (
    RegisterChildRequest,
    RegistrationRepository,
    register_child,
)
from church_city_kids.domain.people import Child, ChildGuardian, Family, Guardian


@dataclass(frozen=True)
class FamilyChildInput:
    full_name: str
    birth_date: date


@dataclass(frozen=True)
class FamilyGuardianInput:
    full_name: str
    phone: str | None
    relationship: str | None
    authorized_pickup: bool


@dataclass(frozen=True)
class FamilyGuardianProfile:
    id: UUID
    full_name: str
    phone: str | None
    is_active: bool
    relationship: str | None
    authorized_pickup: bool
    authorization_mixed: bool


@dataclass(frozen=True)
class FamilyProfile:
    id: UUID
    is_active: bool
    children: list[Child]
    guardians: list[FamilyGuardianProfile]


class FamilyManagementNotFoundError(Exception):
    pass


class FamilyManagementConflictError(Exception):
    pass


class FamilyManagementRepository(
    RegistrationRepository, AddChildGuardianRepository, Protocol
):
    def get_family(self, family_id: UUID) -> Family | None: ...

    def get_children_for_family(self, family_id: UUID) -> list[Child]: ...

    def get_guardians_for_family(self, family_id: UUID) -> list[Guardian]: ...

    def get_links_for_family(self, family_id: UUID) -> list[ChildGuardian]: ...

    def get_link(self, link_id: UUID) -> ChildGuardian | None: ...

    def save_child_guardian(self, link: ChildGuardian) -> None: ...

    def search_family_ids(self, query: str) -> list[UUID]: ...


def _get_family(
    repository: FamilyManagementRepository,
    family_id: UUID,
    *,
    active_required: bool = False,
) -> Family:
    family = repository.get_family(family_id)
    if family is None:
        raise FamilyManagementNotFoundError("Family not found")
    if active_required and not family.is_active:
        raise FamilyManagementConflictError("Family is inactive")
    return family


def _guardian_profile(
    guardian: Guardian,
    children: list[Child],
    links: list[ChildGuardian],
) -> FamilyGuardianProfile:
    child_ids = {child.id for child in children}
    relevant = [
        link
        for link in links
        if link.guardian_id == guardian.id and link.child_id in child_ids
    ]
    authorized_ids = {link.child_id for link in relevant if link.authorized_pickup}
    relationships = {link.relationship for link in relevant}
    # A missing link is not an authorization. Preserve historical restrictions.
    return FamilyGuardianProfile(
        id=guardian.id,
        full_name=guardian.full_name,
        phone=guardian.phone,
        is_active=guardian.is_active,
        relationship=next(iter(relationships)) if len(relationships) == 1 else None,
        authorized_pickup=bool(child_ids) and authorized_ids == child_ids,
        authorization_mixed=bool(authorized_ids) and authorized_ids != child_ids,
    )


def get_family_profile(
    repository: FamilyManagementRepository, family_id: UUID
) -> FamilyProfile:
    family = _get_family(repository, family_id)
    children = repository.get_children_for_family(family_id)
    guardians = repository.get_guardians_for_family(family_id)
    links = repository.get_links_for_family(family_id)
    return FamilyProfile(
        id=family.id,
        is_active=family.is_active,
        children=children,
        guardians=[
            _guardian_profile(guardian, children, links) for guardian in guardians
        ],
    )


def search_families(
    repository: FamilyManagementRepository, query: str
) -> list[FamilyProfile]:
    return [
        get_family_profile(repository, family_id)
        for family_id in repository.search_family_ids(query.strip())
    ]


def _validate_child(data: FamilyChildInput) -> None:
    if not data.full_name.strip():
        raise ValueError("Child name cannot be blank")
    if data.birth_date > date.today():
        raise ValueError("Birth date cannot be in the future")


def _validate_guardian(data: FamilyGuardianInput) -> None:
    if not data.full_name.strip():
        raise ValueError("Guardian name cannot be blank")


def add_family_child(
    repository: FamilyManagementRepository,
    family_id: UUID,
    data: FamilyChildInput,
) -> Child:
    _validate_child(data)
    family = _get_family(repository, family_id, active_required=True)
    children = repository.get_children_for_family(family_id)
    links = repository.get_links_for_family(family_id)
    guardians = repository.get_guardians_for_family(family_id)
    child = Child(
        family_id=family.id,
        full_name=data.full_name.strip(),
        birth_date=data.birth_date,
    )
    repository.add_child(child)
    for guardian in guardians:
        profile = _guardian_profile(guardian, children, links)
        repository.add_child_guardian(
            ChildGuardian(
                child_id=child.id,
                guardian_id=guardian.id,
                relationship=profile.relationship,
                authorized_pickup=profile.authorized_pickup,
            )
        )
    return child


def add_family_guardian(
    repository: FamilyManagementRepository,
    family_id: UUID,
    data: FamilyGuardianInput,
) -> UUID:
    _validate_guardian(data)
    _get_family(repository, family_id, active_required=True)
    children = repository.get_children_for_family(family_id)
    if not children:
        raise FamilyManagementConflictError("Register a child before adding a guardian")

    result = add_child_guardian(
        AddChildGuardianRequest(
            child_id=children[0].id,
            guardian_id=None,
            full_name=data.full_name.strip(),
            phone=data.phone,
            relationship=data.relationship,
            authorized_pickup=data.authorized_pickup,
        ),
        repository,
    )
    link = repository.get_link(result.link_id)
    assert link is not None
    for child in children[1:]:
        repository.add_child_guardian(
            ChildGuardian(
                child_id=child.id,
                guardian_id=link.guardian_id,
                relationship=data.relationship,
                authorized_pickup=data.authorized_pickup,
            )
        )
    return link.guardian_id


def update_family_guardian_permissions(
    repository: FamilyManagementRepository,
    family_id: UUID,
    guardian_id: UUID,
    *,
    authorized_pickup: bool,
    relationship: str | None,
    update_relationship: bool,
) -> None:
    _get_family(repository, family_id, active_required=True)
    guardian = repository.get_guardian(guardian_id)
    if guardian is None or guardian.family_id != family_id:
        raise FamilyManagementNotFoundError("Guardian not found in family")
    if authorized_pickup and not guardian.is_active:
        raise FamilyManagementConflictError("Guardian is inactive")
    children = repository.get_children_for_family(family_id)
    links = repository.get_links_for_family(family_id)
    profile = _guardian_profile(guardian, children, links)
    guardian_links = {
        link.child_id: link for link in links if link.guardian_id == guardian_id
    }
    for child in children:
        if child.id in guardian_links:
            link = guardian_links[child.id]
            link.authorized_pickup = authorized_pickup
            if update_relationship:
                link.relationship = relationship
            repository.save_child_guardian(link)
        else:
            repository.add_child_guardian(
                ChildGuardian(
                    child_id=child.id,
                    guardian_id=guardian_id,
                    relationship=(
                        relationship if update_relationship else profile.relationship
                    ),
                    authorized_pickup=authorized_pickup,
                )
            )


def create_family(
    repository: FamilyManagementRepository,
    children: list[FamilyChildInput],
    guardians: list[FamilyGuardianInput],
) -> FamilyProfile:
    profile, _ = create_family_with_child_ids(repository, children, guardians)
    return profile


def create_family_with_child_ids(
    repository: FamilyManagementRepository,
    children: list[FamilyChildInput],
    guardians: list[FamilyGuardianInput],
) -> tuple[FamilyProfile, list[UUID]]:
    if not children or not guardians:
        raise ValueError("At least one child and one guardian are required")
    for child in children:
        _validate_child(child)
    for guardian in guardians:
        _validate_guardian(guardian)

    first_child, first_guardian = children[0], guardians[0]
    result = register_child(
        RegisterChildRequest(
            child_name=first_child.full_name.strip(),
            birth_date=first_child.birth_date,
            guardian_name=first_guardian.full_name.strip(),
            guardian_phone=first_guardian.phone,
            relationship=first_guardian.relationship,
        ),
        repository,
    )
    update_family_guardian_permissions(
        repository,
        result.family_id,
        result.guardian_id,
        authorized_pickup=first_guardian.authorized_pickup,
        relationship=first_guardian.relationship,
        update_relationship=True,
    )
    child_ids = [result.child_id]
    for child in children[1:]:
        child_ids.append(add_family_child(repository, result.family_id, child).id)
    for guardian in guardians[1:]:
        add_family_guardian(repository, result.family_id, guardian)
    return get_family_profile(repository, result.family_id), child_ids
