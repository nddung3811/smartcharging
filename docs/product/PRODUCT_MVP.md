# P-036 Product MVP

> **Historical baseline — superseded for the active rebuild.** This document describes the in-memory MVP and remains useful for compatibility/history only. The active product target and execution state are defined in [`../plans/P036_PRODUCT_REBUILD_MASTER_PLAN.md`](../plans/P036_PRODUCT_REBUILD_MASTER_PLAN.md).

## Architecture

The Product MVP composes a separate FastAPI app at `src.product.main:app`. It includes the unchanged canonical M2 routes and a narrow `/api/product` adapter surface. `ProductDemoService` keeps bounded in-memory conversation/demo state, reads typed `AuthoritativeNetworkState`, and invokes the existing M4 recommendation and M4.3 acceptance workflows. It exposes no reserve, commit, admit, release, move, or relocation endpoint.

The Next.js frontend provides `/driver`, `/operator`, station detail, request detail, and events. It treats `ActionProposal` as non-binding and preserves `UNRESOLVED` versus `PROVEN_INFEASIBLE`.

## Run locally

Terminal 1:

```powershell
python -m uvicorn src.product.main:app --host 127.0.0.1 --port 8000
```

Terminal 2:

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Open `http://localhost:3000/driver` or `http://localhost:3000/operator`.

Compose startup (backend + frontend):

```powershell
docker compose up --build
```

## Demos

- Normal: submit the prefilled Driver request, review Station C, ask why, then accept. The result ends at `ACTION PROPOSAL READY`.
- Congestion: call `GET /api/product/comparison`; the exact four policies share workload, constraints, acceptance semantics, and denominator.
- Fault/reroute: use `Inject C-02 fault` in Operator Overview, then return to Driver. The old acceptance cannot create a proposal; recovery alternatives require fresh acceptance.
- Reset: use `Reset demo` or `POST /api/product/demo/control` with `{"action":"reset"}`.

## LLM modes

The default deterministic provider is credential-free and exercises the real typed M4 grounding and conversation workflows. Set `P036_LLM_MODE=live`, optionally set `P036_LLM_MODEL`, and provide `OPENAI_API_KEY` outside source control to use the existing `OpenAIGroundingProvider`. No secret is returned or logged by this Product MVP.

## Decisions and limitations

- Persistence: bounded in-memory state for repeatable demos; durable conversation/audit persistence is deferred.
- Auth: deterministic role switch for MVP; production authentication/RBAC is deferred.
- Realtime: polling/manual refresh only; SSE is deferred because transport adds no authority.
- Data: fixtures are labeled `PURE_SYNTHETIC`. Adapter boundaries preserve `REAL`, `DERIVED`, `CALIBRATED_SYNTHETIC`, and `PURE_SYNTHETIC` for the independent data lane.
- Product recommendation and revalidation calls use the canonical M3 network coordinator and M4 coherence gate. Focused HTTP tests inject a deterministic typed recommender double; production/demo composition does not. No Product adapter mutates runtime truth.
