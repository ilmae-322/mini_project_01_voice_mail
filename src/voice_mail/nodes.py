"""Step 2. 에이전트 노드

각 노드는 async 함수이며 state 를 받아 **바뀐 필드만 dict 로 반환**합니다. (LangGraph 가 상태에 병합)

  1. process_audio   : 오디오 → 전사 원문 / 수신자 / 제목 / 본문 추출       (Gemini)
  2. sync_contacts   : 주소록 매칭 → 이메일 바인딩, 신규면 자동 등록/갱신
  3. critique_draft  : 비즈니스 규칙 기준 1~5점 채점 + 피드백               (텍스트 모델)
  4. refine_draft    : 피드백 반영 재작성 + iteration_count += 1          (텍스트 모델)
  5. send_email      : 최종 메일 콘솔 로깅 + 발송 완료 상태 기록
"""

from datetime import datetime, timezone

from langchain_core.messages import HumanMessage

from shared.core.exceptions import ExternalServiceException
from shared.core.llm import build_audio_block, get_audio_llm, get_text_llm
from shared.core.logger import get_logger
from voice_mail import contacts as contacts_db
from voice_mail.edges import MAX_ITERATIONS, PASS_SCORE
from voice_mail.prompts import CRITIQUE_PROMPT, EXTRACTION_PROMPT, REFINE_PROMPT
from voice_mail.state import AudioExtraction, Critique, EmailDraft, VoiceMailState

logger = get_logger(__name__)


async def process_audio(state: VoiceMailState) -> dict:
    """1. 오디오 분석 & 엔티티 추출

    오디오 파일을 텍스트로 바꾸지 않고 **그대로(base64) 모델에 전달**해서
    전사 원문 · 수신자 · 마감 기한 · 제목 · 본문을 한 번에 구조화 출력으로 받습니다.
    """
    # ① 멀티모달 메시지: [지시문 텍스트] + [오디오 블록]
    message = HumanMessage(content=[
        {"type": "text", "text": EXTRACTION_PROMPT},
        build_audio_block(state["audio_path"]),
    ])

    # ② 모델 호출 (구조화 출력 → AudioExtraction 객체로 바로 받음)
    try:
        structured_llm = get_audio_llm().with_structured_output(AudioExtraction)
        result: AudioExtraction | None = await structured_llm.ainvoke([message])
    except Exception as exc:  # 키 누락, 쿼터 초과, 네트워크 오류 등
        logger.exception("[process_audio] 음성 분석 모델 호출 실패: %s", exc)
        raise ExternalServiceException("음성 분석 모델 호출에 실패했습니다. (API 키 / 쿼터 / 파일 형식을 확인하세요)") from exc

    if result is None:
        raise ExternalServiceException("음성에서 메일 정보를 추출하지 못했습니다.", "AUDIO_EXTRACTION_FAILED")

    logger.info("[process_audio] 수신자=%s 이메일언급=%s 마감=%s 제목=%s",
                result.recipient_name, result.mentioned_email, result.deadline, result.subject)

    # ③ 바뀐 필드만 반환 → LangGraph 가 state 에 병합
    #    iteration_count 는 같은 thread_id 로 다시 실행할 때를 대비해 0 으로 초기화
    return {**result.model_dump(), "iteration_count": 0}


async def sync_contacts(state: VoiceMailState) -> dict:
    """2. 주소록 조회 및 자동 동기화

    | 주소록 | 음성 속 이메일       | 결과                                   |
    | ------ | -------------------- | -------------------------------------- |
    | 있음   | 없음 / 주소록과 같음 | matched    : 주소록 이메일 바인딩      |
    | 있음   | 주소록과 다름        | updated    : 언급된 이메일로 갱신      |
    | 없음   | 있음                 | registered : 언급된 이메일로 신규 등록 |
    | 없음   | 없음                 | registered : 기본 규칙 이메일로 등록   |
    """
    contacts = contacts_db.load_contacts()
    name = contacts_db.normalize_name(state["recipient_name"])

    # 음성에서 말한 이메일: 형식이 이상하면(전사 오류 등) 없는 것으로 취급
    mentioned = (state.get("mentioned_email") or "").strip().lower() or None
    if mentioned and not contacts_db.is_valid_email(mentioned):
        logger.warning("[sync_contacts] 이메일 형식이 올바르지 않아 무시합니다: %s", mentioned)
        mentioned = None

    found = contacts_db.find_contact(contacts, name)
    if found:
        saved_name, saved_email = found
        if mentioned is None or mentioned == saved_email.lower():
            email, status = saved_email, "matched"
        else:
            contacts[saved_name] = mentioned  # 기존 key 를 덮어써야 중복 항목이 안 생김
            email, status = mentioned, "updated"
            logger.info("[sync_contacts] %s 이메일 갱신: %s → %s", saved_name, saved_email, mentioned)
        name = saved_name  # 주소록에 저장된 표기로 통일 ('정 승진' → '정승진')
    else:
        email = mentioned or contacts_db.default_email(name)
        contacts[name] = email
        status = "registered"
        logger.info("[sync_contacts] 신규 연락처 등록: %s <%s> (%s)",
                    name, email, "음성 언급" if mentioned else "기본 규칙")

    if status != "matched":
        contacts_db.save_contacts(contacts)

    logger.info("[sync_contacts] %s <%s> → %s", name, email, status)
    return {
        "recipient_name": name,
        "recipient_email": email,
        "contact_status": status,
        "contacts": contacts,  # 갱신된 주소록 스냅샷 → 체크포인터에 함께 저장되어 history 에서 조회 가능
    }


FAILED_CHECK_MAX_SCORE = 3  # 체크 항목이 하나라도 False 면 점수 상한


async def critique_draft(state: VoiceMailState) -> dict:
    """3. 비즈니스 품질 검수 (Critic)

    공손한 어조 / 마감 일정 명시 / 간결한 요청 기준으로 1~5점 채점 + 피드백 저장
    """
    prompt = CRITIQUE_PROMPT.format(
        deadline=state.get("deadline") or "없음",
        subject=state["subject"],
        body=state["body"],
    )

    try:
        critique: Critique = await get_text_llm().with_structured_output(Critique).ainvoke(prompt)
    except Exception as exc:
        logger.exception("[critique_draft] 검수 모델 호출 실패: %s", exc)
        raise ExternalServiceException("메일 품질 검수 모델 호출에 실패했습니다.") from exc

    # 점수 보정: LLM 이 체크 항목은 False 로 해 놓고 점수는 4~5점을 주는 모순 방지
    failed = [name for name in ("polite", "has_deadline", "concise") if not getattr(critique, name)]
    score = critique.score
    if failed and score > FAILED_CHECK_MAX_SCORE:
        logger.info("[critique_draft] 미충족 항목 %s → 점수 %d 를 %d 로 보정", failed, score, FAILED_CHECK_MAX_SCORE)
        score = FAILED_CHECK_MAX_SCORE

    iteration = state.get("iteration_count", 0)
    logger.info("[critique_draft] iteration=%d score=%d failed=%s", iteration, score, failed or "없음")

    return {
        "quality_score": score,
        "feedback": critique.feedback,
        # 리듀서가 add 라서 이번 회차 기록 1건만 리스트로 반환해도 기존 이력 뒤에 누적됨
        "critique_history": [{
            "iteration": iteration,
            "score": score,
            "llm_score": critique.score,
            "failed_checks": failed,
            "feedback": critique.feedback,
            "subject": state["subject"],
        }],
    }


async def refine_draft(state: VoiceMailState) -> dict:
    """4. 초안 보완

    critique_draft 가 남긴 feedback 을 반영해 제목·본문을 다시 쓰고 iteration_count 를 1 올립니다.
    (iteration_count 가 MAX_ITERATIONS 에 도달하면 점수와 관계없이 발송 → 무한 루프 방지)
    """
    iteration = state.get("iteration_count", 0) + 1
    prompt = REFINE_PROMPT.format(
        recipient_name=state.get("recipient_name") or "수신자",
        deadline=state.get("deadline") or "없음",
        transcript=state.get("transcript") or "(없음)",
        feedback=state.get("feedback") or "(피드백 없음)",
        subject=state["subject"],
        body=state["body"],
    )

    try:
        draft: EmailDraft = await get_text_llm().with_structured_output(EmailDraft).ainvoke(prompt)
    except Exception as exc:
        logger.exception("[refine_draft] 초안 보완 모델 호출 실패: %s", exc)
        raise ExternalServiceException("메일 초안 보완 모델 호출에 실패했습니다.") from exc

    logger.info("[refine_draft] iteration %d → %d | 제목: %s → %s",
                iteration - 1, iteration, state["subject"], draft.subject)
    return {"subject": draft.subject, "body": draft.body, "iteration_count": iteration}


async def send_email(state: VoiceMailState) -> dict:
    """5. 메일 발송 (실제 발송 대신 콘솔 로깅)

    - 품질 기준 통과        → "발송 완료"
    - 보완 횟수 한도로 넘어옴 → "발송 완료 (품질 기준 미달 …)" 로 구분해서 기록
    - 수신자 이메일 없음     → 발송하지 않고 "발송 보류"
    """
    name = state.get("recipient_name") or "(이름 없음)"
    email = state.get("recipient_email")
    score = state.get("quality_score")
    iteration = state.get("iteration_count", 0)

    if not email:
        logger.warning("[send_email] 수신자 이메일이 없어 발송을 보류합니다: %s", name)
        return {"status": "발송 보류 (수신자 이메일 없음)"}

    passed = score is not None and score >= PASS_SCORE
    status = "발송 완료" if passed else f"발송 완료 (품질 기준 미달 - 보완 {MAX_ITERATIONS}회 한도 도달, {score}점)"
    sent_at = datetime.now(timezone.utc).isoformat()

    logger.info(
        "\n" + "=" * 60
        + "\n[메일 발송]"
        + f"\n  받는 사람 : {name} <{email}>"
        + f"\n  제목      : {state.get('subject')}"
        + f"\n  품질 점수 : {score}점 (보완 {iteration}회)"
        + f"\n  상태      : {status}"
        + "\n" + "-" * 60
        + f"\n{state.get('body')}"
        + "\n" + "=" * 60
    )
    return {"status": status, "sent_at": sent_at}
