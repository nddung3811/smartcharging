from src.product.notification_renderer import render_notification


def test_notification_renderer_uses_bounded_live_copy() -> None:
    rendered = render_notification(
        title="ETA thay đổi",
        body="Dự kiến hoàn tất lúc 21:10.",
        facts={"new_eta": "21:10", "delta_minutes": 25},
        live_completion=lambda _payload: {
            "title": "Thời gian sạc đã cập nhật",
            "body": "Dự kiến hoàn tất lúc 21:10, chậm 25 phút.",
        },
    )
    assert rendered == (
        "Thời gian sạc đã cập nhật",
        "Dự kiến hoàn tất lúc 21:10, chậm 25 phút.",
        "LLM",
    )


def test_notification_renderer_falls_back_when_llm_invents_a_number() -> None:
    assert render_notification(
        title="ETA thay đổi",
        body="Dự kiến hoàn tất lúc 21:10.",
        facts={"new_eta": "21:10"},
        live_completion=lambda _payload: {"title": "ETA", "body": "Dự kiến hoàn tất lúc 22:30."},
    ) == ("ETA thay đổi", "Dự kiến hoàn tất lúc 21:10.", "FALLBACK")


def test_notification_renderer_falls_back_on_provider_error() -> None:
    def fail(_payload):
        raise TimeoutError

    assert render_notification(
        title="Đang sạc", body="Phiên sạc đang diễn ra.", facts={}, live_completion=fail
    )[-1] == "FALLBACK"
