from scripts.profile_durable_runtime import run_profile


def test_concurrent_profile_persists_every_unique_request() -> None:
    result = run_profile(request_count=12, concurrency=4)

    assert result["requests"] == 12
    assert result["unique_requests"] == 12
    assert result["submit_p95_ms"] > 0
    assert result["read_p95_ms"] > 0
