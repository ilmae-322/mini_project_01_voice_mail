"""Step 3. 조건부 분기

과제 명세: quality_score >= 4 이거나 iteration_count >= 2 → send_email, 그 외 → refine_draft
(상수를 import 해서 쓰면 상수가 바뀔 때 테스트도 같이 바뀌므로, 명세 값을 숫자로 직접 고정합니다)
"""

import pytest

from voice_mail.edges import MAX_ITERATIONS, PASS_SCORE, route_after_critique


def test_thresholds_match_spec():
    assert PASS_SCORE == 4
    assert MAX_ITERATIONS == 2


@pytest.mark.parametrize(
    ("score", "iteration", "expected"),
    [
        (5, 0, "send_email"),
        (4, 0, "send_email"),      # 경계값: 4점은 통과
        (3, 0, "refine_draft"),
        (3, 1, "refine_draft"),
        (3, 2, "send_email"),      # 보완 한도 도달 → 강제 발송
        (1, 3, "send_email"),
    ],
)
def test_route_after_critique(score, iteration, expected):
    assert route_after_critique({"quality_score": score, "iteration_count": iteration}) == expected


def test_route_with_empty_state_goes_to_refine():
    assert route_after_critique({}) == "refine_draft"
