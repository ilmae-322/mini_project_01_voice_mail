"""공통 픽스처

- contacts_file : 실제 data/contacts.json 대신 임시 주소록 사용
- fake_models   : Gemini / OpenAI 호출을 가짜 모델로 대체 (API 키 없이 테스트)
- audio_file    : 임시 음성 파일
"""

import json

import pytest

from shared.core.config import Settings
from voice_mail import nodes
from voice_mail.state import AudioExtraction, Critique, EmailDraft

SAMPLE_CONTACTS = {
    "정승진": "seungjin.chung@company.com",
    "최유림": "yurim.choi@company.com",
    "민지원": "jiwon.min@partner.com",
}


@pytest.fixture
def contacts_file(tmp_path, monkeypatch):
    path = tmp_path / "contacts.json"
    path.write_text(json.dumps(SAMPLE_CONTACTS, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(Settings, "contacts_path", property(lambda self: path))
    return path


@pytest.fixture
def audio_file(tmp_path):
    path = tmp_path / "memo.wav"
    path.write_bytes(b"RIFF....WAVE")
    return path


def make_extraction(**overrides) -> AudioExtraction:
    data = {
        "transcript": "정승진 님한테 다음 주 금요일 오후 6시까지 예산안 검토해서 회신 달라고 해줘.",
        "recipient_name": "정승진 님",
        "mentioned_email": None,
        "deadline": "다음 주 금요일 오후 6시",
        "subject": "예산안 검토",
        "body": "예산안 검토해서 회신 주세요.",
    }
    data.update(overrides)
    return AudioExtraction(**data)


class FakeModels:
    """with_structured_output(schema) 로 받은 스키마에 따라 미리 정한 결과를 돌려주는 가짜 모델

    - scores   : critique 가 호출될 때마다 순서대로 반환할 점수 (다 쓰면 마지막 값 반복)
    - prompts  : 노드별로 모델에 전달된 입력 기록 (프롬프트 검증용)
    - fail     : True 면 모든 호출이 예외 발생
    """

    def __init__(self):
        self.extraction = make_extraction()
        self.scores = [5]
        self.fail = False
        self.prompts: dict[str, list] = {"audio": [], "critique": [], "refine": []}
        self._critique_calls = 0

    def llm(self):
        return _FakeLLM(self)

    def next_score(self) -> int:
        score = self.scores[min(self._critique_calls, len(self.scores) - 1)]
        self._critique_calls += 1
        return score


class _FakeLLM:
    def __init__(self, models: FakeModels):
        self.models = models

    def with_structured_output(self, schema):
        return _FakeStructured(self.models, schema)


class _FakeStructured:
    def __init__(self, models: FakeModels, schema):
        self.models, self.schema = models, schema

    async def ainvoke(self, inp):
        m = self.models
        if m.fail:
            raise RuntimeError("fake model failure")
        if self.schema is AudioExtraction:
            m.prompts["audio"].append(inp)
            return m.extraction
        if self.schema is Critique:
            m.prompts["critique"].append(inp)
            score = m.next_score()
            ok = score >= 4
            return Critique(polite=ok, has_deadline=ok, concise=True, score=score,
                            feedback="통과" if ok else "존댓말과 마감 기한을 보완하세요.")
        if self.schema is EmailDraft:
            m.prompts["refine"].append(inp)
            return EmailDraft(subject="[검토 요청] 예산안 검토 부탁드립니다",
                              body="정승진 님, 안녕하세요.\n다음 주 금요일 오후 6시까지 회신 부탁드립니다.")
        raise AssertionError(f"예상하지 못한 스키마: {self.schema}")


@pytest.fixture
def fake_models(monkeypatch):
    models = FakeModels()
    monkeypatch.setattr(nodes, "get_audio_llm", models.llm)
    monkeypatch.setattr(nodes, "get_text_llm", models.llm)
    # 오디오 파일을 base64 로 읽는 대신 경로만 담은 블록으로 대체
    monkeypatch.setattr(nodes, "build_audio_block", lambda path: {"type": "text", "text": f"AUDIO:{path}"})
    return models
