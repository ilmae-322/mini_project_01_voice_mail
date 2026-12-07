"""주소록 헬퍼 (정규화 · 조회 · 이메일 검증 · 기본 이메일 규칙)"""

import pytest

from voice_mail import contacts as cdb


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("정승진", "정승진"), ("정승진 님", "정승진"), ("민지원 팀장님", "민지원"), ("최유림씨", "최유림"), (" 최유진 ", "최유진")],
)
def test_normalize_name(raw, expected):
    assert cdb.normalize_name(raw) == expected


def test_find_contact_ignores_spaces():
    contacts = {"최유림": "yurim.choi@company.com"}
    assert cdb.find_contact(contacts, "최 유림") == ("최유림", "yurim.choi@company.com")
    assert cdb.find_contact(contacts, "홍길동") is None


@pytest.mark.parametrize(
    ("email", "valid"),
    [("yujin.choi@partner.com", True), ("a+b@x.co.kr", True), ("john 골뱅이 doe", False), ("no-at.com", False), (None, False)],
)
def test_is_valid_email(email, valid):
    assert cdb.is_valid_email(email) is valid


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("최유진", "yujin.choe@company.com"),
        ("홍길동", "gildong.hong@company.com"),
        ("장 영 희", "yeonghui.jang@company.com"),
        ("John Doe", "john.doe@company.com"),
    ],
)
def test_default_email(name, expected):
    assert cdb.default_email(name) == expected


def test_save_and_load_roundtrip(contacts_file):
    contacts = cdb.load_contacts()
    contacts["최유진"] = "yujin.choi@partner.com"
    cdb.save_contacts(contacts)
    assert cdb.load_contacts()["최유진"] == "yujin.choi@partner.com"
