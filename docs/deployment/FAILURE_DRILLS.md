# Production failure drills

Run these drills in staging after migration and restore rehearsal. Never run them
against the active demo database without a rollback window.

| Failure | Expected observable behavior | Recovery evidence |
| --- | --- | --- |
| API process restart | `/health` drops, frontend retains last Operator data and shows reconnect state; durable request remains | same request UUID/version before and after restart |
| PostgreSQL unavailable | `/health` remains live, `/ready` returns 503 with `database=error`; writes fail without synthetic success | readiness transition and successful read after DB recovery |
| Worker stopped | `/ready` returns 503 after heartbeat is older than 45 seconds; queued jobs remain durable | same job is claimed after worker recovery |
| Worker dies while claiming | lease expires and another worker reclaims it; no duplicate current offer | one completed run/current offer set for the job |
| OSRM timeout | `/ready` returns 503 in production; Driver receives truthful routing error and no straight-line fake duration | error response plus unchanged persisted request |
| Geocoder timeout | `/ready` returns 503 in production; typed address is retained and no fabricated coordinates are saved | failed lookup audit/error and later successful retry |
| LLM timeout | deterministic evidence-bound explanation/conversation remains available | response contains only persisted fact bundle numbers |
| Scheduler stopped | `/ready` returns 503 after heartbeat expiry; existing requests/offers remain readable | expiry/rolling tick resumes without duplicate trigger bucket |

Automated tests cover stale heartbeat, worker lease reclaim, routing failure, LLM
timeout/fallback, polling reconnect, and persistence recreation. A real DB/container
restart drill is still required in staging because this workstation has a stopped
Docker service that the current process cannot start.
