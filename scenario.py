"""Run a deterministic charging scenario from deadline to confirmation."""

import json
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone

from deadline import minutes_until_deadline
from demo import Request, Station, rank_offers
from reservation import confirm_hold, hold_offer


def run_scenario() -> dict:
    now = datetime(2026, 8, 31, 22, 30, tzinfo=timezone(timedelta(hours=7)))
    deadline = "07:00 ngày mai"
    request = Request(24, minutes_until_deadline(deadline, now), "CCS2")
    stations = (
        Station("A", 12, 50, "CCS2", unit_price_vnd=4000),
        Station("B", 20, 40, "CCS2", unit_price_vnd=2500),
        Station("C", 6, 80, "CHAdeMO", unit_price_vnd=1500),
    )
    offers = rank_offers(request, stations, priority="cheapest")
    chosen = next(station for station in stations if station.name == offers[0].station_name)
    hold = hold_offer(request, chosen, now)
    if hold is None:
        raise RuntimeError("The selected synthetic offer could not be held")
    later = now + timedelta(minutes=1)
    changed = (replace(chosen, available=False),)
    return {
        "deadline": deadline,
        "minutes_until_deadline": request.minutes_until_deadline,
        "offers": [asdict(offer) for offer in offers],
        "confirmed_after_acceptance": confirm_hold(hold, stations, later, accepted=True),
        "confirmed_after_station_closes": confirm_hold(hold, changed, later, accepted=True),
        "confirmed_after_expiry": confirm_hold(hold, stations, hold.expires_at, accepted=True),
    }


if __name__ == "__main__":
    print(json.dumps(run_scenario(), ensure_ascii=True, indent=2))
