from __future__ import annotations

import argparse
import logging
import os
import socket
import time
from datetime import UTC, datetime

from src.product.persistence import (
    DurableRequestService,
    OutboxService,
    ReservationService,
    database_from_url,
    record_service_heartbeat,
)
from src.product.persistence.notifications import NotificationService

LOGGER = logging.getLogger("p036.optimization_scheduler")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Enqueue durable expiry and rolling optimization triggers")
    parser.add_argument("--once", action="store_true", help="Run one scheduler pass and exit")
    return parser


def main() -> None:
    logging.basicConfig(level=os.getenv("P036_LOG_LEVEL", "INFO"))
    arguments = build_parser().parse_args()
    interval_seconds = max(30, int(os.getenv("P036_ROLLING_TICK_SECONDS", "300")))
    database = database_from_url(
        os.getenv("DATABASE_URL", "sqlite:///./data/app.db"),
        app_env=os.getenv("APP_ENV", "development"),
    )
    service = DurableRequestService(database)
    reservations = ReservationService(database)
    notifications = NotificationService()
    outbox = OutboxService()
    service_id = f"{socket.gethostname()}:{os.getpid()}"
    while True:
        record_service_heartbeat(database, service_id=service_id, service_kind="optimization_scheduler")
        now = datetime.now(UTC)
        bucket = int(now.timestamp()) // interval_seconds
        expired = service.trigger_expired_offers(trigger_event_id=f"offer-expiry:{bucket}")
        expired_reservations = reservations.expire_due()
        activated_notifications = notifications.activate_due(database)
        dispatched = outbox.dispatch_due(
            database,
            now=now,
            handler=lambda event: service.trigger_reoptimization(
                reason="RUNTIME_STATE_CHANGED",
                trigger_event_id=event["outbox_id"],
                source="SCHEDULER",
                request_id=event["request_id"],
                event_payload={"reservation_reason": event.get("reason")},
            ),
        )
        rolling = service.trigger_reoptimization(
            reason="ROLLING_TICK",
            trigger_event_id=f"rolling-tick:{bucket}",
            source="SCHEDULER",
        )
        LOGGER.info(
            "optimization_scheduler_pass expiry_jobs=%d reservation_no_shows=%d activated_notifications=%d outbox_completed=%d rolling_jobs=%d bucket=%d",
            expired["queued_count"],
            len(expired_reservations),
            activated_notifications,
            dispatched["completed"],
            rolling["queued_count"],
            bucket,
        )
        if arguments.once:
            return
        time.sleep(min(5, interval_seconds))


if __name__ == "__main__":
    main()
