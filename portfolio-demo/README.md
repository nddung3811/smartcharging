# SmartCharging

SmartCharging is a team project for scheduling EV charging across multiple stations. A driver can describe a charge target and deadline in Vietnamese, review a feasible offer, and accept it through the application.

## How it works

The LangGraph agent extracts the driver's intent and calls typed tools. The optimizer evaluates options against travel time, battery and port compatibility, station power limits, and existing reservations. A separate check verifies each candidate before it becomes an offer. The service rechecks current conditions before accepting the offer. Sensitive actions can require human approval.

```mermaid
flowchart LR
    Request["Driver request"] --> Agent["LangGraph agent"]
    Agent --> Tools["Typed tools and policy"]
    Tools --> State["Station and travel-time snapshot"]
    State --> Solver["HiGHS solver and verifier"]
    Solver --> Offer["Offer with decision evidence"]
    Offer --> Confirm["Driver confirms"]
    Confirm --> Recheck["Recheck current conditions"]
```

## Example

“Can I reach 80% by 7 a.m. tomorrow?” can yield a full offer, a verified partial charge where supported, or an explanation that a feasible offer could not be confirmed.

## Run the synthetic demo

Use Python 3.10 or later from the repository root. The demo uses the standard library and synthetic station data.

~~~bash
python scenario.py
python -m unittest discover -v
~~~

The scenario parses an explicit Vietnamese deadline, filters offers by connector and finish time, ranks by estimated price, and places a short-lived hold. The hold ends at the earlier of its configured duration and the last departure time that leaves enough time to travel and charge. The output shows acceptance succeeding with current station data and being rejected if the chosen station becomes unavailable or the hold expires. Price estimates cover energy only.

| Demo module | P-036 development milestone |
| --- | --- |
| `deadline.py` | Structured Vietnamese deadline parsing (`47d916e`) |
| `demo.py` | Station feasibility and cost-aware ranking (`9c2f60b`, `570f721`) |
| `reservation.py` | Driver approval and hold revalidation (`bc94086`, `8184586`) |
| `scenario.py` | Driver journey from request through confirmation (`ddeb4d6`, `ac1371b`) |

The portfolio demo uses structured input and simulates holds in memory. The team application integrates LangGraph, a routing service, HiGHS and durable reservations.

## Engineering and evaluation

- FastAPI and a Next.js interface, with PostgreSQL for application data and SSE for streaming replies.
- The archived read-only evaluation recorded 12 correct tool-routing decisions across four multi-turn scenarios. It ran once and covered read-only requests.

## Contributions and timeline

Built as a team project in the VinUni AI20K program. The P-036 commits below record work by Nguyen Duy Dung. Dates use Vietnam time.

- August 15: documented the solver-grounded agent contract and built the agent foundation (`39c3ead`, `980b958`).
- August 19: implemented approval and revalidation and completed the agent safety evaluation (`bc94086`, `021dbb1`).
- August 24: finished the product demo flow and improved conversational request intake (`ddeb4d6`, `4490ae4`).
- August 30: fixed overlap in the charging-plan UI and updated the Amplify SSR backend URL configuration (`c1fa1f6`, `d88e87b`).

These milestones come from the local P-036 development history. The lightweight demo and this write-up were prepared later for the portfolio.
