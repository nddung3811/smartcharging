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
