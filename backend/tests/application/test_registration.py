from datetime import date

import pytest

from church_city_kids.application.registration import (
    RegisterChildRequest,
    normalize_guardian_phone,
    register_child,
)
from church_city_kids.domain.people import (
    Child,
    ChildGuardian,
    Family,
    Guardian,
)


class FakeRegistrationRepository:
    def __init__(self) -> None:
        self.families: list[Family] = []
        self.guardians: list[Guardian] = []
        self.children: list[Child] = []
        self.child_guardians: list[ChildGuardian] = []

    def add_family(self, family: Family) -> None:
        self.families.append(family)

    def add_guardian(self, guardian: Guardian) -> None:
        self.guardians.append(guardian)

    def add_child(self, child: Child) -> None:
        self.children.append(child)

    def add_child_guardian(self, link: ChildGuardian) -> None:
        self.child_guardians.append(link)


def test_register_child_creates_family_guardian_child_and_link() -> None:
    repository = FakeRegistrationRepository()

    request = RegisterChildRequest(
        child_name="Test Child",
        birth_date=date(2021, 1, 1),
        guardian_name="Test Guardian",
        guardian_phone="82999999999",
        relationship="Mother",
    )

    result = register_child(request, repository)

    assert len(repository.families) == 1
    assert len(repository.guardians) == 1
    assert len(repository.children) == 1
    assert len(repository.child_guardians) == 1

    family = repository.families[0]
    guardian = repository.guardians[0]
    child = repository.children[0]
    link = repository.child_guardians[0]

    assert child.full_name == "Test Child"
    assert child.birth_date == date(2021, 1, 1)
    assert child.family_id == family.id

    assert guardian.full_name == "Test Guardian"
    assert guardian.phone == "+5582999999999"
    assert guardian.family_id == family.id

    assert link.child_id == child.id
    assert link.guardian_id == guardian.id
    assert link.relationship == "Mother"
    assert link.authorized_pickup is True

    assert result.family_id == family.id
    assert result.child_id == child.id
    assert result.guardian_id == guardian.id


@pytest.mark.parametrize(
    ("phone", "expected"),
    [
        ("82999999999", "+5582999999999"),
        ("(82) 99999-9999", "+5582999999999"),
        ("+55 82 99999-9999", "+5582999999999"),
        ("+1 650-253-0000", "+16502530000"),
    ],
)
def test_normalize_guardian_phone_returns_e164(
    phone: str,
    expected: str,
) -> None:
    assert normalize_guardian_phone(phone) == expected


@pytest.mark.parametrize(
    "phone",
    [
        None,
        "",
        "   ",
    ],
)
def test_normalize_guardian_phone_returns_none_for_empty_values(
    phone: str | None,
) -> None:
    assert normalize_guardian_phone(phone) is None


@pytest.mark.parametrize(
    "phone",
    [
        "abc",
        "123",
        "00000000000",
    ],
)
def test_normalize_guardian_phone_rejects_invalid_numbers(
    phone: str,
) -> None:
    with pytest.raises(
        ValueError,
        match="Invalid guardian phone number",
    ):
        normalize_guardian_phone(phone)


def test_register_child_stores_normalized_guardian_phone() -> None:
    repository = FakeRegistrationRepository()

    request = RegisterChildRequest(
        child_name="Test Child",
        birth_date=date(2021, 1, 1),
        guardian_name="Test Guardian",
        guardian_phone="(82) 99999-9999",
        relationship="Mother",
    )

    register_child(request, repository)

    assert repository.guardians[0].phone == "+5582999999999"
