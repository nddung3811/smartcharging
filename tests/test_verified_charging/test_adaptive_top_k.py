from src.integrations.verified_charging.state import _adaptive_candidate_limit


def test_adaptive_candidate_limit_protects_urgent_solver_budget() -> None:
    assert _adaptive_candidate_limit(10, 5) == 1


def test_adaptive_candidate_limit_expands_to_two_for_moderate_slack() -> None:
    assert _adaptive_candidate_limit(30, 5) == 2


def test_adaptive_candidate_limit_exposes_configured_candidates_with_slack() -> None:
    assert _adaptive_candidate_limit(90, 5) == 5
    assert _adaptive_candidate_limit(90, 8) == 8
