"""그래프 전체 흐름 (실제 노드 + 분기 + InMemorySaver, 모델만 가짜)"""

import asyncio

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from shared.core.exceptions import NotFoundException
from voice_mail import service
from voice_mail.graph import build_graph
from voice_mail.schemas import ProcessRequest


def run_pipeline(audio_file, thread_id="t-1"):
    graph = build_graph(InMemorySaver())

    async def main():
        result = await service.process(graph, ProcessRequest(audio_path=str(audio_file), thread_id=thread_id))
        history = await service.get_history(graph, thread_id)
        return result, history

    return asyncio.run(main())


def executed_path(history):
    return [s.next[0] for s in history.steps if s.next and s.next[0] != "__start__"]


@pytest.mark.parametrize(
    ("scores", "expected_path", "expected_iteration", "status_contains"),
    [
        ([5], ["process_audio", "sync_contacts", "critique_draft", "send_email"], 0, "발송 완료"),
        ([2, 4], ["process_audio", "sync_contacts", "critique_draft", "refine_draft", "critique_draft", "send_email"],
         1, "발송 완료"),
        ([2, 2, 3], ["process_audio", "sync_contacts", "critique_draft", "refine_draft", "critique_draft",
                     "refine_draft", "critique_draft", "send_email"], 2, "품질 기준 미달"),
    ],
    ids=["바로 통과", "1회 보완 후 통과", "한도 도달"],
)
def test_full_loop(fake_models, contacts_file, audio_file, scores, expected_path, expected_iteration, status_contains):
    fake_models.scores = scores
    result, history = run_pipeline(audio_file)

    assert executed_path(history) == expected_path
    assert result.iteration_count == expected_iteration
    assert status_contains in result.status
    assert result.recipient_email == "seungjin.chung@company.com"
    assert result.contact_status == "matched"
    # critique_history 는 add 리듀서로 회차마다 누적
    assert [c["score"] for c in history.final_state["critique_history"]] == scores


def test_missing_audio_file_raises_not_found(fake_models, contacts_file, tmp_path):
    with pytest.raises(NotFoundException):
        run_pipeline(tmp_path / "nope.wav")


def test_unknown_thread_history_raises_not_found():
    graph = build_graph(InMemorySaver())
    with pytest.raises(NotFoundException):
        asyncio.run(service.get_history(graph, "nothing"))
