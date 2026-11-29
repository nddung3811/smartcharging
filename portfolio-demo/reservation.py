"""A short-lived offer hold for the synthetic driver flow."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from demo import Offer, Request, Station, rank_offers


@dataclass(frozen=True)
class Hold:
    request: Request
    offer: Offer
    created_at: datetime
    expires_at: datetime


def hold_offer(
    request: Request,
    station: Station,
    now: datetime,
    *,
    duration: timedelta = timedelta(minutes=5),
) -> Hold | None:
    if now.utcoffset() is None or duration <= timedelta():
        raise ValueError("A timezone-aware clock and positive duration are required")
    offers = rank_offers(request, (station,))
    if not offers:
        return None
    offer = offers[0]
    slack = timedelta(minutes=request.minutes_until_deadline - offer.total_minutes)
    hold_duration = min(duration, slack)
    if hold_duration <= timedelta():
        return None
    created_at = now.astimezone(timezone.utc)
    return Hold(request, offer, created_at, created_at + hold_duration)


def confirm_hold(
    hold: Hold, stations: tuple[Station, ...], now: datetime, *, accepted: bool
) -> bool:
    if now.utcoffset() is None:
        raise ValueError("A timezone-aware clock is required")
    now = now.astimezone(timezone.utc)
    if not accepted or not hold.created_at <= now < hold.expires_at:
        return False
    elapsed_minutes = (now - hold.created_at).total_seconds() / 60
    remaining = hold.request.minutes_until_deadline - elapsed_minutes
    if remaining <= 0:
        return False
    request = replace(hold.request, minutes_until_deadline=remaining)
    return any(
        offer.station_name == hold.offer.station_name
        and offer.estimated_cost_vnd == hold.offer.estimated_cost_vnd
        for offer in rank_offers(request, stations)
    )
