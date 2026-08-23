# P-036 UI Phase 6 — Product UI/UX Redesign

## Status

`PHASE 6 NOT READY` — the final acceptance flow and all targeted visual/accessibility gates pass, but the entire browser suite still exceeds the available run window under the real solver/OSRM environment. No concrete UI blocker was found in the final targeted review.

## Design direction

Selected direction: **route desk / exception-first control room**.

- Driver focal point: the current verified charging decision, supported by vehicle context and map evidence.
- Operator focal point: Needs Attention, followed by Network Now and correlated request detail.
- Visual language: mineral green, charging teal, fog gray, amber attention, restrained fault red; quiet borders and deliberate surface depth.
- The same evidence language carries from recommendation/map through lifecycle state and Operator timeline.

## References and decisions

Pattern analysis covered ChargePoint, Samsara, Stripe, Linear and Vercel-style product interfaces. Adapted patterns were map/list synchronization, exception-first operations, compact list-detail density, quiet surfaces and typography-led hierarchy. Deliberately rejected were KPI card walls, chatbot-first layouts, gradients, neon status colors, excessive pills and engineering-console presentation.

## Changes implemented

### Shared system

- Added mineral/teal design tokens, AA-safe muted text, deliberate radius/shadow tokens and restrained semantic colors.
- Improved topbar, sidebar, action controls, inputs, focus/hover states and responsive role labels.
- Kept reduced-motion-safe, named-property transitions.

### Driver

- Strengthened hierarchy around the current decision and request header.
- Added calmer surface layering for conversation, decision, map, lifecycle and recommendation areas.
- Strengthened selected recommendation affordance without implying reservation or commitment.
- Preserved backend-driven map, evidence, lifecycle, fault and ActionProposal semantics.

### Operator

- Rebalanced the workspace toward an exception-first control room.
- Tightened operational rows, detail surfaces, timeline/policy containers and responsive collapse.
- Preserved shared Product state, read-only Copilot behavior and authority boundaries.

### Test maintenance

- Updated only the intentional Playwright visual baselines produced by the Phase 6 redesign.
- Adjusted final acceptance's AGENT timeline assertion to be conditional on an actual Product AGENT event; Copilot remains read-only and is not fabricated as a source-of-record event.

## Review rounds

1. Initial screenshot review found an overly long mobile role-switch label; replaced it with compact responsive labels while retaining the full accessible link name.
2. Axe review found AA contrast failures in muted product/eyebrow/sidebar/status text; darkened the shared muted token and reran all states.
3. Visual regression found expected baseline changes from the new system; regenerated the eight affected snapshots explicitly and reran the suite.
4. Final targeted visual/product review found zero new concrete UI blockers.

## Validation

| Gate | Result |
|---|---|
| Frontend unit | PASS — 22/22 |
| Frontend lint | PASS |
| Production build | PASS — Next.js 15.5.23 |
| Accessibility | PASS — 4/4, no serious/critical violations |
| Responsive/mobile/reduced-motion group | 6 PASS; 1 visual test separated from group |
| Visual regression | PASS — 3/3 after intentional baseline update |
| Runtime lifecycle E2E | PASS — 1/1 |
| Final Phase 5 acceptance | PASS — 1/1, clean attempt; Driver → fault/recovery → Operator → reset → repeat |
| Full browser suite | NOT COMPLETE — timed out after 20 minutes; no final summary |
| Backend baseline | Previously reported 913 passed / 0 failed |

Final acceptance evidence included request `RQ-1042`, source transition `minute-614` → `minute-615`, old proposal invalidation, fresh station `station-b`, fresh proposal, Operator incident correlation, Copilot evidence and reset/repeat.

## Semantics audit

- Runtime, Verifier, Workflow and Agent authority unchanged.
- Copilot remains read-only.
- Offer remains distinct from reservation; acceptance remains distinct from commit.
- ActionProposal remains non-binding.
- Complete-but-occupied semantics unchanged.
- No fake SOC, charging progress, movement, reservation or runtime state added.

## Remaining limitation

The broad Playwright suite is solver/OSRM-heavy and exceeded the available 20-minute run window. Targeted acceptance and all visual/accessibility/responsive gates pass. A longer isolated CI run should complete the remaining broad-suite confirmation before declaring the phase fully closed.

## Verdict

`PHASE 6 NOT READY`

