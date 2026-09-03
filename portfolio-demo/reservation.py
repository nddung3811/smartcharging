"""A short-lived offer hold for the synthetic driver flow."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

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
    return Hold(request, offers[0], now, now + duration) if offers else None


def confirm_hold(
    hold: Hold, stations: tuple[Station, ...], now: datetime, *, accepted: bool
) -> bool:
    if now.utcoffset() is None:
        raise ValueError("A timezone-aware clock is required")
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
