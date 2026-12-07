"""Step 3. 조건부 분기 (Conditional Edge)

- quality_score >= 4  또는  iteration_count >= 2  → "send_email"
- 그 외                                          → "refine_draft"  (보완 후 다시 critique_draft 로 순환)
"""

from typing import Literal

from voice_mail.state import VoiceMailState

PASS_SCORE = 4
MAX_ITERATIONS = 2


def route_after_critique(state: VoiceMailState) -> Literal["send_email", "refine_draft"]:
    """critique_draft 다음에 갈 노드 이름을 반환 (graph.py 의 add_conditional_edges 매핑 키와 일치해야 함)"""
    score = state.get("quality_score", 0)
    iteration = state.get("iteration_count", 0)

    if score >= PASS_SCORE:  # 품질 기준 통과
        return "send_email"
    if iteration >= MAX_ITERATIONS:  # 보완 횟수 한도 도달 → 무한 루프 방지
        return "send_email"
    return "refine_draft"
