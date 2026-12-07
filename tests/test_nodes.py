"""Step 2. 노드 단위 테스트 (가짜 모델 사용)"""

import asyncio

import pytest

from shared.core.exceptions import ExternalServiceException
from voice_mail import contacts as cdb
from voice_mail import nodes
from voice_mail.edges import MAX_ITERATIONS


def run(coro):
    return asyncio.run(coro)


# ── ① process_audio ──────────────────────────────────────────
def test_process_audio_returns_extraction(fake_models, audio_file):
    out = run(nodes.process_audio({"audio_path": str(audio_file)}))

    assert out["recipient_name"] == "정승진 님"
    assert out["deadline"] == "다음 주 금요일 오후 6시"
    assert out["iteration_count"] == 0
    # [지시문, 오디오 블록] 순서로 한 메시지에 전달 (테스트에서는 오디오 블록을 경로 텍스트로 대체)
    instruction, audio = fake_models.prompts["audio"][0][0].content
    assert "음성 메모" in instruction["text"]
    assert audio["text"] == f"AUDIO:{audio_file}"


def test_process_audio_wraps_model_error(fake_models, audio_file):
    fake_models.fail = True
    with pytest.raises(ExternalServiceException) as exc:
        run(nodes.process_audio({"audio_path": str(audio_file)}))
    assert exc.value.status_code == 502


# ── ② sync_contacts ──────────────────────────────────────────
@pytest.mark.parametrize(
    ("name", "mentioned", "expected_email", "expected_status"),
    [
        ("정승진", None, "seungjin.chung@company.com", "matched"),
        ("정승진 님", "Seungjin.Chung@company.com", "seungjin.chung@company.com", "matched"),
        ("민지원 팀장님", "jiwon.min@newpartner.com", "jiwon.min@newpartner.com", "updated"),
        ("최유진", "yujin.choi@partner.com", "yujin.choi@partner.com", "registered"),
        ("홍길동", None, "gildong.hong@company.com", "registered"),
        ("John Doe", "john 골뱅이 doe", "john.doe@company.com", "registered"),  # 잘못된 이메일은 무시
        ("최 유림", None, "yurim.choi@company.com", "matched"),
    ],
)
def test_sync_contacts(contacts_file, name, mentioned, expected_email, expected_status):
    out = run(nodes.sync_contacts({"recipient_name": name, "mentioned_email": mentioned}))

    assert out["recipient_email"] == expected_email
    assert out["contact_status"] == expected_status
    assert cdb.load_contacts()[out["recipient_name"]] == expected_email  # 파일에도 반영


def test_sync_contacts_does_not_duplicate_on_update(contacts_file):
    run(nodes.sync_contacts({"recipient_name": "민지원 팀장님", "mentioned_email": "new@partner.com"}))
    contacts = cdb.load_contacts()
    assert len(contacts) == 3
    assert contacts["민지원"] == "new@partner.com"


# ── ③ critique_draft ─────────────────────────────────────────
DRAFT = {"deadline": "금요일", "subject": "예산안", "body": "예산안 봐줘", "iteration_count": 1}


def test_critique_clamps_score_when_check_fails(monkeypatch, fake_models):
    from voice_mail.state import Critique

    class Contradicting:  # 마감 누락으로 판정해 놓고 5점
        def with_structured_output(self, _):
            class S:
                async def ainvoke(self, _):
                    return Critique(polite=True, has_deadline=False, concise=True, score=5, feedback="좋음")
            return S()

    monkeypatch.setattr(nodes, "get_text_llm", lambda: Contradicting())
    out = run(nodes.critique_draft(DRAFT))

    assert out["quality_score"] == nodes.FAILED_CHECK_MAX_SCORE
    history = out["critique_history"][0]
    assert history["llm_score"] == 5
    assert history["failed_checks"] == ["has_deadline"]
    assert history["iteration"] == 1


def test_critique_passes_deadline_none_as_text(fake_models):
    run(nodes.critique_draft({**DRAFT, "deadline": None}))
    assert "[원문 마감 기한] 없음" in fake_models.prompts["critique"][0]


# ── ④ refine_draft ───────────────────────────────────────────
def test_refine_increments_iteration_and_uses_transcript(fake_models):
    state = {**DRAFT, "recipient_name": "정승진", "transcript": "원문 전사 내용", "feedback": "존댓말로 바꾸세요"}
    out = run(nodes.refine_draft(state))

    assert out["iteration_count"] == 2
    assert out["subject"].startswith("[검토 요청]")
    prompt = fake_models.prompts["refine"][0]
    assert "원문 전사 내용" in prompt and "존댓말로 바꾸세요" in prompt


# ── ⑤ send_email ─────────────────────────────────────────────
BASE = {"recipient_name": "정승진", "recipient_email": "seungjin.chung@company.com", "subject": "s", "body": "b"}


def test_send_email_passed():
    out = run(nodes.send_email({**BASE, "quality_score": 5, "iteration_count": 0}))
    assert out["status"] == "발송 완료"
    assert out["sent_at"]


def test_send_email_forced_after_max_iterations():
    out = run(nodes.send_email({**BASE, "quality_score": 3, "iteration_count": MAX_ITERATIONS}))
    assert "품질 기준 미달" in out["status"]


def test_send_email_without_address_is_held():
    out = run(nodes.send_email({**BASE, "recipient_email": None, "quality_score": 5}))
    assert out["status"].startswith("발송 보류")
    assert "sent_at" not in out
