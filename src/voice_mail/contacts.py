"""주소록(contacts_db) 저장소 — data/contacts.json  { "이름": "이메일" }"""

import json
import re

from shared.core.config import settings

EMAIL_PATTERN = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")

# 이름 뒤에 붙는 호칭/직급 (LLM 이 '정승진 님', '민지원 팀장님' 처럼 뽑는 경우 대비)
_HONORIFICS = re.compile(r"\s*(님|씨|사원|주임|대리|과장|차장|부장|팀장|실장|본부장|이사|상무|전무|대표|교수|선생)+\s*님?$")


# ── 파일 입출력 ──────────────────────────────────────────────────
def load_contacts() -> dict[str, str]:
    path = settings.contacts_path
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_contacts(contacts: dict[str, str]) -> None:
    settings.contacts_path.parent.mkdir(parents=True, exist_ok=True)
    settings.contacts_path.write_text(json.dumps(contacts, ensure_ascii=False, indent=2), encoding="utf-8")


# ── 조회 / 정규화 ────────────────────────────────────────────────
def normalize_name(name: str) -> str:
    """'정승진 님' / '민지원 팀장님' → '정승진' / '민지원'"""
    return _HONORIFICS.sub("", name.strip()).strip()


def is_valid_email(email: str | None) -> bool:
    return bool(email) and bool(EMAIL_PATTERN.match(email))


def find_contact(contacts: dict[str, str], name: str) -> tuple[str, str] | None:
    """이름으로 (주소록에 저장된 이름, 이메일) 조회 — 공백 차이는 무시 ('정 승진' == '정승진')

    저장된 이름(key)도 같이 돌려주는 이유: 이메일을 갱신할 때 기존 key 를 덮어써야 중복 항목이 안 생김
    """
    target = name.replace(" ", "")
    for contact_name, email in contacts.items():
        if contact_name.replace(" ", "") == target:
            return contact_name, email
    return None


# ── 기본 이메일 규칙 ─────────────────────────────────────────────
# 한글 음절 = 초성(19) × 중성(21) × 종성(28) 조합 → 국어의 로마자 표기법(간이 버전)
_INITIALS = ["g", "kk", "n", "d", "tt", "r", "m", "b", "pp", "s", "ss", "", "j", "jj", "ch", "k", "t", "p", "h"]
_MEDIALS = ["a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa", "wae", "oe", "yo",
            "u", "wo", "we", "wi", "yu", "eu", "ui", "i"]
_FINALS = ["", "k", "k", "k", "n", "n", "n", "t", "l", "k", "m", "l", "l", "l", "p", "l",
           "m", "p", "p", "t", "t", "ng", "t", "t", "k", "t", "p", "t"]


def romanize(text: str) -> str:
    """'최유진' → 'choeyujin' (한글이 아닌 글자는 영숫자만 소문자로 유지)"""
    out = []
    for ch in text:
        code = ord(ch) - 0xAC00
        if 0 <= code < 11172:
            out.append(_INITIALS[code // 588] + _MEDIALS[(code % 588) // 28] + _FINALS[code % 28])
        elif ch.isascii() and ch.isalnum():
            out.append(ch.lower())
    return "".join(out)


def default_email(name: str) -> str:
    """주소록에 없고 음성에도 이메일이 없을 때 적용할 기본 이메일 규칙

    - 한글 이름: 첫 글자를 성으로 보고  '{이름}.{성}@{도메인}'   예) 최유진 → yujin.choe@company.com
    - 영문 이름: 공백을 점으로            '{first}.{last}@{도메인}' 예) John Doe → john.doe@company.com
    (2글자 성(남궁 등)이나 관용 표기(최→Choi)는 반영하지 않음 → 필요하면 contacts.json 에서 직접 수정)
    """
    domain = settings.default_email_domain
    name = name.strip()
    if name.isascii():
        local = ".".join(part.lower() for part in name.split() if part)
    else:
        compact = name.replace(" ", "")
        surname, given = compact[:1], compact[1:]
        local = f"{romanize(given)}.{romanize(surname)}" if given else romanize(surname)
    return f"{local or 'unknown'}@{domain}"
