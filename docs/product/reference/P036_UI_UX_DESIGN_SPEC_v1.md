# P-036 — UI/UX Design Specification

**Lane:** B — UI/UX
**Version:** 1.0
**Status:** Design baseline for review before frontend implementation
**Product:** P-036 Multi-Station EV Charging Coordination
**Primary views:** EV Driver / Network Operator
**Routes:** `/driver`, `/operator`, `/operator/stations/:id`, `/operator/requests/:id`, `/operator/events`

---

## 0. Purpose

This is the complete UI/UX baseline for the P-036 MVP. It translates the authoritative M1–M4 backend semantics into a product interface that can be reviewed before implementation.

The MVP is **application-first**, not a research solver demo. This specification governs information architecture, routes, Driver UX, Operator UX, state handling, design system, responsive behavior, accessibility, notifications, Agent presentation, backend-to-UI requirements, and the canonical demo flow.

It does **not** authorize changes to backend semantics.

---

# 1. Product roles

## 1.1 EV Driver

The Driver needs to:

- enter required energy, connector and deadline;
- choose `Any station`, `Prefer station`, or `Only station`;
- receive verified charging options;
- compare travel/start/completion estimates;
- review an option before accepting it;
- explicitly accept an exact option;
- approve/reject an exact constraint relaxation;
- see latest-state revalidation;
- receive disruption/fault information;
- review a verified alternative;
- explicitly accept a new alternative;
- stop at `ACTION PROPOSAL READY` in the current MVP.

The Driver sees only information relevant to their own request.

## 1.2 Network Operator

The Operator needs to:

- understand network health;
- inspect station health and charger state;
- inspect site power load;
- inspect waiting/charging/disrupted work when exposed;
- monitor requests;
- inspect optimizer/verifier outcomes and offers;
- inspect faults, recovery and reroute alternatives;
- inspect trusted events and notifications;
- use an Agent operations copilot for bounded explanation/orchestration.

The UI must not invent Operator runtime-write authority.

---

# 2. Authoritative semantic boundaries

## 2.1 Offer → acceptance → proposal

```text
VERIFIED OFFER
    ≠ reservation
    ≠ admission
    ≠ commit

USER ACCEPTANCE
    ≠ reservation
    ≠ commit

ACTION PROPOSAL READY
    ≠ reservation
    ≠ admission
    ≠ charging-session commit
    ≠ physical movement
```

Correct M4.3 flow:

```text
VerifiedOffer
→ user explicit acceptance
→ read latest authoritative state
→ fresh M3 recommendation / re-evaluation
→ semantic coherence validation
→ still VERIFIED_FEASIBLE
→ ActionProposal READY
```

A stale/changed offer is not blindly reused. There is no silent substitution. A new alternative requires **new explicit acceptance**.

## 2.2 Feasibility verdicts

```text
VERIFIED_FEASIBLE
PROVEN_INFEASIBLE
UNRESOLVED
```

- `VERIFIED_FEASIBLE`: verified feasible for the evaluated state; **not reserved**.
- `PROVEN_INFEASIBLE`: infeasibility was proven for the evaluated option.
- `UNRESOLVED`: no verified conclusion; **not infeasible**.

`UNRESOLVED` never creates an ActionProposal.

## 2.3 Authority layers

```text
RUNTIME / STATE MACHINE
= physical truth

OPTIMIZER / VERIFIER
= numerical feasibility authority

M4.3 WORKFLOW
= explicit acceptance + fresh revalidation + ActionProposal creation

M4.4
= deterministic trusted-event notification policy

AGENT
= bounded orchestration / explanation only
```

The UI must not conflate charging completion with vehicle departure, planned assignment with physical occupancy, reroute offer with movement, or Agent memory with runtime truth.

## 2.4 Constraint relaxation

A relaxation:

- is explicit;
- is bound to the exact pending approval/constraint;
- requires exact user approval;
- cannot be silently applied;
- leaves constraints unchanged when rejected;
- cannot override protected hard constraints.

## 2.5 Notifications

```text
typed trusted OperationsEvent
→ semantic coherence validation
→ deterministic NotificationPolicy
→ closed deterministic rendering
→ dedup
→ in-memory / console adapter
```

No LLM decides notification type, severity or action requirement. No real email/SMS/push backend exists in the MVP.

---

# 3. Design direction

Primary UI Skills reference:

- `interface-design`: https://www.ui-skills.com/skills/dammyjay93/interface-design
- supporting document discipline: https://www.ui-skills.com/skills/ibelick/create-design-md

## 3.1 Domain exploration

**Concepts:** EV charging bays, electrical load, operational status boards, verified evidence, coordination, incident response, route alternatives, temporal event sequences.

**Color world:** graphite, slate, off-white equipment surfaces, restrained teal product accent, green verified/healthy, amber warning/congestion, red fault/infeasible, violet disrupted.

**Signature:** the **authority-aware operational timeline**, visibly distinguishing `RUNTIME`, `VERIFIER`, `WORKFLOW`, and `AGENT`.

**Rejected defaults:**

- equal-card SaaS dashboard → compact operational rows with one focal zone;
- ChatGPT clone → contextual copilot drawer;
- crypto/neon dashboard → restrained technical surfaces;
- decorative charts → operational rows, meters and timelines;
- heavy shadows/glassmorphism → borders-only depth strategy;
- vague `success` → domain-specific status vocabulary.

## 3.2 Character

**Precision Energy Operations**

The product should feel precise, calm, technical, trustworthy, operational, low-noise and modern without being futuristic.

Driver is guided and comfortable. Operator is dense and scan-oriented.

---

# 4. Information architecture

```text
P-036
│
├── DRIVER EXPERIENCE
│   ├── Charging request
│   ├── Verified options
│   ├── Review option
│   ├── Explicit acceptance
│   ├── Latest-state revalidation
│   ├── Constraint-relaxation approval
│   ├── ActionProposal status
│   ├── Disruption notification
│   └── Reroute alternative
│
└── OPERATOR CONSOLE
    ├── Network overview
    ├── Stations
    │   └── Station detail
    ├── Requests
    │   └── Request detail
    ├── Operational attention
    ├── Events
    ├── Notifications
    └── Operations Copilot
```

Driver question: **What do I need to do next?**

Operator question: **What is happening, and what needs attention?**

---

# 5. Routes

```text
/
├── /driver
│
└── /operator
    ├── /operator/stations/:stationId
    ├── /operator/requests/:requestId
    └── /operator/events
```

`/driver` is a single workspace. Offer review, revalidation, constraint approval and disruption recovery use state/panels/sheets rather than new routes.

Operator station/request details have routes because they are substantive, deep-linkable operational contexts.

Notifications and Copilot remain drawers.

---

# 6. Shared shell

Common header elements:

- P-036 identity;
- current role;
- connection/system-state indicator only if authoritative;
- role switcher for MVP/demo;
- notification trigger where applicable.

The role switcher is demo convenience, **not authentication**.

---

# 7. Driver UX

## 7.1 Principle

Driver is a **guided decision flow**, not a dashboard. Every state answers:

1. What is my current request?
2. What is its current verified/workflow state?
3. What is the next safe action?

No sidebar. No network-wide charts. No solver internals.

## 7.2 State machine

```text
NO REQUEST
    ↓
REQUEST EDITING
    ↓
FINDING OPTIONS
    ↓
OPTIONS AVAILABLE
    ↓
REVIEWING OPTION
    ↓
EXPLICIT ACCEPTANCE
    ↓
CHECKING LATEST NETWORK STATE
    ├── VERIFIED → ACTION PROPOSAL READY
    ├── CHANGED/STALE → RECOVERY → NEW REVIEW → NEW ACCEPTANCE
    ├── PROVEN_INFEASIBLE
    └── UNRESOLVED
```

Disruption:

```text
CHARGING DISRUPTED
→ trusted notification
→ VERIFIED ALTERNATIVE AVAILABLE
→ REVIEW ALTERNATIVE
→ explicit acceptance
→ CHECKING LATEST NETWORK STATE
→ ACTION PROPOSAL READY
```

## 7.3 Desktop layout

Recommended content width: `1120–1240px`.

```text
┌─────────────────────────────────────────────────────────────────────┐
│ P-036   DRIVER                             Notifications  Operator ↗ │
├─────────────────────────────────────────────────────────────────────┤
│ MAIN WORKFLOW ~65%                    STICKY STATE RAIL ~35%         │
│                                                                     │
│ request / offers / review /           current request               │
│ revalidation / proposal               current state                 │
│                                        next required action          │
└─────────────────────────────────────────────────────────────────────┘
```

The workflow is the focal point; the rail supports it.

## 7.4 D0 — New request

```text
Find a charging option
Enter your charging needs to check available options.

Energy required
[ 24                           ] kWh

Connector
[ CCS2                           ▾ ]

Charging deadline
[ 18:30                          ]

Station preference
● Any station
○ Prefer a station
○ Only a station

                                  [Find options]
```

Supporting rail:

```text
HOW IT WORKS

1 Submit request
2 Review verified options
3 Accept an option
4 Latest-state check

Verified options are not reservations.
```

`Prefer station` expands a station selector. `Only station` expands a required-station selector plus neutral explanatory text.

## 7.5 Form validation

Inline, specific and persistent while invalid.

```text
Energy required
[-5] kWh
⚠ Enter an energy amount greater than 0.
```

```text
Charging deadline
[10:00]
⚠ Deadline must be later than the applicable current request time.
```

Disable submit when structurally invalid.

## 7.6 D1 — Finding options

Keep request context visible:

```text
Request RQ-1042

Finding charging options

◌ Evaluating stations against the current network state…

24 kWh · CCS2 · Deadline 18:30 · Prefer Station C

This evaluation does not reserve a charger.
```

Use skeletons; do not fabricate percentage progress.

## 7.7 D2 — Options

Verified option:

```text
✓ VERIFIED FEASIBLE                         Preferred station

Station C
CCS2 · C-02

Travel                 8 min
Estimated arrival      10:22
Estimated start        10:29
Estimated completion   11:07

Verified against the evaluated network state.
No reservation has been created.

                                      [Review option]
```

Preserve backend ordering. Do not invent `Best`, `Optimal`, or client-side reranking.

## 7.8 Feasibility treatments

### VERIFIED_FEASIBLE

- check-circle icon;
- visible label;
- green supports the meaning;
- allocation/estimates only when provided.

### PROVEN_INFEASIBLE

```text
⊘ PROVEN INFEASIBLE

This option was proven infeasible under the evaluated
request and network constraints.

Reason
[backend-safe reason if provided]

No charging allocation is available.
```

No fake charger/start/completion.

### UNRESOLVED

```text
? UNRESOLVED

No verified conclusion is available for this evaluation.

This does not mean the option is infeasible.
```

Do not use a red failure visual identical to infeasible.

## 7.9 D3 — Review option

Large dialog/side sheet on desktop; bottom sheet on mobile.

```text
REVIEW CHARGING OPTION

✓ VERIFIED FEASIBLE

Station C
C-02 · CCS2

Travel                 8 min
Estimated arrival      10:22
Estimated start        10:29
Estimated completion   11:07

YOUR REQUEST
24 kWh · Deadline 18:30 · Prefer Station C

Accepting this option starts a fresh latest-state check.
It does not reserve a charger or commit a charging session.

[Back]                              [Accept this option]
```

This is the explicit acceptance control.

## 7.10 D4 — Revalidation

```text
Checking latest network state

◌ Revalidating Station C

The system is checking the latest authoritative state before
an ActionProposal can be created.

Selected option
Station C · C-02
Estimated completion 11:07

No reservation has been created.
```

Progress:

```text
✓ Option reviewed
✓ Explicitly accepted
● Checking latest network state
○ ActionProposal
```

## 7.11 D5/D6 — Verified then ActionProposal ready

Keep the two concepts distinct:

```text
✓ Verified after latest-state check
```

then:

```text
✓ ACTION PROPOSAL READY

Station C · C-02 · CCS2
Energy                 24 kWh
Estimated start        10:30
Estimated completion   11:08
Verified at            10:15
Proposal valid until   10:20

This ActionProposal is not a reservation, admission or
committed charging session.
```

The MVP may end here. Do not add fake `Confirm booking`, `Reserve`, or `Start charging`.

## 7.12 Stale/changed offer

```text
⚠ SELECTED OPTION CHANGED

The previously accepted option can no longer be reused from
the earlier verification.

The system did not substitute another option automatically.

[Review new alternatives]
```

New alternative:

```text
NEW ALTERNATIVE
✓ VERIFIED FEASIBLE
Station A
Travel 12 min · Completion 11:16

This is a new option and requires fresh acceptance.

[Review alternative]
```

## 7.13 Constraint relaxation

```text
CONSTRAINT CHANGE REQUESTED

Current constraint
Only Station C

Proposed change
Prefer Station C

This would allow other stations to be evaluated while
keeping Station C as the preference.

Approving this only changes this exact constraint.
It does not reserve or commit charging.

[Keep current constraint]             [Approve this change]
```

No `Approve all`. Hard constraints expose no relax control.

## 7.14 Disruption and reroute

Persistent disruption notice:

```text
⚡ CHARGING DISRUPTED

A charger fault has affected your current charging workflow.

Station C · C-02
Fault detected at 10:23

The system is checking available alternatives.

[View details]
```

Verified alternative:

```text
✓ VERIFIED ALTERNATIVE AVAILABLE

Station A · A-01 · CCS2
Travel                 12 min
Estimated arrival      10:38
Estimated start        10:43
Estimated completion   11:16
Remaining energy       18 kWh
Deadline               18:30

Fresh acceptance is required before a new ActionProposal can be created.
This alternative does not move your vehicle automatically.

[Review alternative]
```

## 7.15 Driver activity

```text
REQUEST ACTIVITY

10:14   Request submitted
10:14   ✓ Verified options available
10:15   Station C explicitly accepted
10:15   ✓ Latest-state verification passed
10:15   ActionProposal ready
10:23   ⚡ Workflow disrupted
10:24   ✓ Verified alternative available
```

No solver internals, other EVs or raw network snapshots.

## 7.16 Driver mobile

Mobile is first-class:

- one column;
- no right rail;
- 44px minimum touch targets;
- sticky acceptance action;
- no horizontal tables;
- offer review uses bottom sheet;
- disruption remains persistent.

---
# 8. Operator UX

## 8.1 Principle

Operator is a **dense energy-operations workbench**.

Primary question:

> What needs attention right now?

Overview hierarchy:

```text
NEEDS ATTENTION
      ↓
STATION HEALTH
      ↓
ACTIVE / RECENT REQUESTS
      ↓
RECENT EVENTS
      ↓
COPILOT
```

Do not begin with four giant KPI cards of equal visual weight.

## 8.2 Desktop shell

Recommended:

- navigation: `216–224px`;
- main workspace: flexible;
- optional Copilot drawer: `320–360px`;
- compact top bar;
- denser information than Driver.

Navigation:

```text
Overview
Stations
Requests
Events
────────
Copilot
```

Notifications live in the top bar.

Do not add MVP navigation for Analytics, Reports, AI, Optimization or Settings without a product requirement.

## 8.3 `/operator` overview

```text
NETWORK OVERVIEW
Operational state across the charging network

NEEDS ATTENTION                                      3 stations · 6 chargers

△ CHARGER FAULT
Station C · C-02
RQ-1042 disrupted
10:23
                                                        [Review incident]

✓ VERIFIED ALTERNATIVE
RQ-1042 · Station A
Fresh driver acceptance required
10:24
                                                        [Open request]

────────────────────────────────────────────────────────────────────

STATION HEALTH

✓ Station A        HEALTHY         64 / 100 kW
  A-01 Available · A-02 Charging                               [Open]

≋ Station B        CONGESTED       92 / 100 kW
  B-01 Charging · B-02 Available                               [Open]

△ Station C        FAULT           38 / 100 kW
  C-01 Charging · C-02 Faulted                                 [Open]

────────────────────────────────────────────────────────────────────

RECENT REQUESTS

RQ-1042    DISRUPTED                Updated 10:24
RQ-1048    OPTIONS AVAILABLE        Updated 10:21
RQ-1051    CHECKING LATEST STATE    Updated 10:20

────────────────────────────────────────────────────────────────────

RECENT EVENTS

10:23  △ C-02 fault
10:23  ⚡ RQ-1042 disrupted
10:24  ✓ Station A verified alternative

                                                        [View all events]
```

Small summary metrics may support the view but never become the focal point.

Allowed metrics: stations, available chargers, charging count, waiting count if authoritative, disrupted count.

Avoid ungrounded `AI confidence`, `optimization score`, or invented `network efficiency`.

## 8.4 Needs Attention

This is the Overview focal zone.

```text
△ CHARGER FAULT
Station C · C-02
Affected request: RQ-1042
Detected 10:23

[Review incident]
```

```text
✓ VERIFIED ALTERNATIVE
RQ-1042

Station A is VERIFIED_FEASIBLE.
Fresh driver acceptance is required.

[Open request]
```

Severity and action requirement are different dimensions. Do not assume `INFO` means no CTA.

Any ranking/sorting rule for attention items must be approved rather than silently inferred.

## 8.5 Station health list

Prefer compact rows, not three identical hero cards:

```text
✓ Station A      HEALTHY       64 / 100 kW
  A-01 AVAILABLE · A-02 CHARGING

≋ Station B      CONGESTED     92 / 100 kW
  B-01 CHARGING · B-02 AVAILABLE

△ Station C      FAULT         38 / 100 kW
  C-01 CHARGING · C-02 FAULTED
```

Station health and charger states are separate semantic layers.

The frontend must not derive a station health enum from utilization unless a contract explicitly defines that rule.

## 8.6 Site power meter

```text
Site power
64 kW / 100 kW

█████████████░░░░░░░ 64%
```

Text remains visible; the bar is supplementary.

No decorative gauges.

## 8.7 `/operator/stations/:stationId`

Physical truth is primary:

```text
← Stations

Station C                                             △ FAULT
Physical station and charger state

SITE STATUS                         POWER
Health          FAULT               Current load       38 kW
Site capacity   100 kW              Capacity           100 kW

CHARGERS

C-01    CCS2     CHARGING
Power   42 kW
Request RQ-1038                                       [Open request]

C-02    CCS2     △ FAULTED
Fault detected 10:23
Affected request RQ-1042                              [Open request]

AFFECTED WORK
RQ-1042          DISRUPTED                            [Open]

RECENT STATION EVENTS
10:23  △ Charger C-02 fault
10:23  ⚡ RQ-1042 disrupted
```

Do not place optimizer output in the primary station-health area.

## 8.8 `/operator/requests`

Desktop:

```text
REQUESTS

[All] [Needs attention] [Disrupted] [Awaiting driver]

ID       Need      Preference       Operational      Workflow              Updated
RQ-1042  24 kWh    Station C        DISRUPTED        DRIVER ACTION         10:24
RQ-1048  18 kWh    Any              —                OPTIONS AVAILABLE     10:21
RQ-1051  32 kWh    Station A        —                CHECKING STATE        10:20
```

Do not collapse everything into one generic `Status` column.

On smaller screens, convert rows to stacked list cards.

## 8.9 `/operator/requests/:requestId`

This is the strongest cross-authority page.

```text
← Requests

RQ-1042                                      ⚡ DISRUPTED
24 kWh · CCS2 · Prefer Station C · Deadline 18:30

CURRENT WORKFLOW
Verified alternative available

CURRENT OPERATIONAL STATE
Station C · C-02 FAULTED

DRIVER ACTION
Fresh acceptance required
```

Verified alternative:

```text
✓ VERIFIED_FEASIBLE

Station A
Travel       12 min
Completion   11:16

Non-binding alternative
```

Driver action summary:

```text
Fresh acceptance required.
No ActionProposal has been created from this alternative.
```

## 8.10 Authority-aware request timeline

Product signature:

```text
10:14  WORKFLOW
       Request submitted
       Prefer Station C

10:14  VERIFIER
       ✓ VERIFIED_FEASIBLE
       Station C · C-02

10:15  WORKFLOW
       Driver explicitly accepted Station C

10:15  WORKFLOW
       Checking latest authoritative state

10:15  VERIFIER
       ✓ VERIFIED AFTER REVALIDATION

10:15  WORKFLOW
       ◇ ACTION PROPOSAL READY
       AP-482

10:23  RUNTIME
       △ Charger C-02 fault

10:23  RUNTIME / WORKFLOW
       ⚡ RQ-1042 DISRUPTED

10:24  VERIFIER
       ✓ VERIFIED_FEASIBLE
       New alternative: Station A

10:24  WORKFLOW
       Fresh driver acceptance required
```

Authority labels are always visible:

```text
RUNTIME
VERIFIER
WORKFLOW
AGENT
```

Text/icon/tone must distinguish them; color alone is insufficient.

## 8.11 ActionProposal artifact

```text
ACTION PROPOSAL

AP-482
READY

Station C · C-02
Verified at 10:15
Source state v127
Expires 10:20

Not a reservation or runtime commit.
```

If a later runtime event affects the proposal but backend has no `STALE` enum, do not invent one. A grounded relationship note may say:

```text
Affected by a later runtime event at 10:23.
```

## 8.12 Operator feasibility detail

### PROVEN_INFEASIBLE

```text
⊘ PROVEN_INFEASIBLE

Station C

Reason
[backend-safe reason]

Highest proven stage
[backend value]

Optimization status
[backend value]
```

### UNRESOLVED

```text
? UNRESOLVED

No verified conclusion is available.

Evaluation status
[timeout / solver error / backend-safe value]

This is not proof of infeasibility.

Review is required.
```

Only show `Retry evaluation` if a valid backend action exists.

## 8.13 `/operator/events`

Human-readable operational timeline:

```text
EVENTS

[All] [Runtime] [Verification] [Workflow] [Notifications]

Search request / station / charger
[____________________________________________]

10:24
✓ VERIFIED_FEASIBLE
Verified network alternative
RQ-1042 · Station A

10:23
⚡ DISRUPTED
Request affected by charger fault
RQ-1042 · Station C

10:23
△ FAULT
Charger C-02 fault
Station C

10:15
◇ ACTION PROPOSAL READY
RQ-1042
```

Event detail opens in a drawer:

```text
EVENT DETAIL

Event ID       evt-...
Timestamp      10:23
Source         Runtime
Type           ...
Affected       Station C / C-02 / RQ-1042
```

Raw JSON is developer/debug tooling, not default Operator UX.

## 8.14 Notifications

```text
NOTIFICATIONS

ACTION REQUIRED

△ Operational update could not be applied.
  RUNTIME_REJECTED
  10:22
  [Review]

✓ Verified alternative available.
  RQ-1042 · Station A
  Fresh driver acceptance required.
  10:24
  [Open request]

RECENT

✓ Operational update applied.
  RUNTIME_APPLIED
  10:18
```

No email/SMS/push settings in MVP.

## 8.15 Operations Copilot

Contextual drawer, not the application focal point:

```text
OPERATIONS COPILOT

Current context
RQ-1042 · disruption

SUMMARY
C-02 fault disrupted the current workflow.

Station A is now a VERIFIED_FEASIBLE alternative.

The Driver must explicitly accept the new alternative before
fresh revalidation can create another ActionProposal.

EVIDENCE
Runtime event   evt-...
Verifier result ...
```

Agent may summarize, explain, surface next safe steps and link trusted evidence.

It must not expose unsupported `Reserve`, `Commit`, `Move vehicle`, or `Force reroute` actions.

## 8.16 Responsive Operator

### ≥1280px

- nav 216–224px;
- flexible main workspace;
- optional Copilot 320–360px;
- compact rows.

### 900–1279px

- compact nav/icon rail;
- Copilot closed by default;
- 1–2 columns.

### 600–899px

- single column;
- Needs Attention above Station Health;
- tables become stacked rows/cards;
- drawers become larger sheets.

### <600px

Support incident review, station status, request detail and notifications. Do not attempt to reproduce the entire desktop control-center layout.

---

# 9. M4.4 notification mapping

| Backend outcome | Type | Severity | Requires user action | UI meaning |
|---|---|---:|---:|---|
| Runtime applied | `OPERATIONS_ATTENTION` | INFO | false | Operational update applied |
| Runtime rejected | `SAFE_FAILURE` | WARNING | true | Review required |
| Verified alternative | `OPERATIONS_ATTENTION` | INFO | true | Review; fresh acceptance required |
| Proven infeasible | `OPERATIONS_ATTENTION` | WARNING | true | Option proven infeasible |
| Timeout/error/unresolved | `SAFE_FAILURE` | WARNING | true | No verified conclusion |

Canonical concise wording:

- `RUNTIME_APPLIED`: **Operational update applied.**
- `RUNTIME_REJECTED`: **Operational update could not be applied. Review is required.**
- `VERIFIED_FEASIBLE`: **Verified, non-binding alternative available. Fresh acceptance is required.**
- `PROVEN_INFEASIBLE`: **The evaluated option was proven infeasible.**
- `UNRESOLVED`: **No verified conclusion is available. Review or retry is required.**

---

# 10. Shared design system

## 10.1 Depth strategy

**Borders-only.**

Use surface contrast, whitespace, typography and subtle borders. No glassmorphism. No heavy/layered shadows. Dialogs/drawers may use minimal overlay separation but the product remains borders-first.

## 10.2 Color tokens

These are **proposed normative UI tokens**, not claims about existing repository CSS.

### Neutral structure

```text
--canvas              #F4F7F8
--surface             #FFFFFF
--surface-subtle      #F8FAFB
--surface-control     #F1F5F6

--text-primary        #18212F
--text-secondary      #4E5B6B
--text-tertiary       #6E7987
--text-muted          #8C96A3
--text-disabled       #A9B1BA

--border-subtle       #E3E8EC
--border-default      #D3DBE1
--border-emphasis     #AAB6C0
```

### Product accent

```text
--accent              #0F766E
--accent-hover        #0B675F
--accent-soft         #E7F4F2
```

Use accent for primary actions, selected navigation, focus and identity—not decoration.

### Semantic

```text
--verified            #1F7A4D
--verified-soft       #EAF6EF

--warning             #A86400
--warning-soft        #FFF4DE

--fault               #B4232D
--fault-soft          #FCECEE

--unresolved          #8A6217
--unresolved-soft     #FFF6E5

--disrupted           #7B3FA0
--disrupted-soft      #F5ECFA

--info                #245EA8
--info-soft           #ECF3FC
```

Every semantic color is paired with icon + text label.

## 10.3 Status icons

| State | Icon concept |
|---|---|
| `VERIFIED_FEASIBLE` | check-circle |
| `PROVEN_INFEASIBLE` | ban/stop |
| `UNRESOLVED` | question-circle |
| `HEALTHY` | check |
| `CONGESTED` | gauge/waves |
| `FAULT` | warning triangle |
| `DISRUPTED` | broken-flow/bolt |
| `ACTION PROPOSAL READY` | document/diamond-check |
| `REVIEW REQUIRED` | eye/document |
| `CHECKING LATEST STATE` | spinner/progress ring |

Use one icon library. No emoji in production UI.

## 10.4 Typography

Recommended:

```text
Primary UI: IBM Plex Sans
Numeric/technical: IBM Plex Mono
Fallback: system-ui / monospace
```

Dense/calm scale:

```text
Metadata/caption      11–12px
Body                  14px
Component heading     16px
Section heading       18px
Page title            22px
Major value           26–28px
```

Use weight/tone as major hierarchy levers. Use tabular numerals for operational values.

## 10.5 Spacing

Base unit: **4px**.

```text
4    micro
8    tight
12   dense internal
16   default component
20   comfortable Driver panel
24   section
32   major section
48   large composition break
```

Avoid equal spacing everywhere. Group related items tightly and separate semantic groups with larger gaps.

## 10.6 Density

Driver:

```text
Panel padding          20px desktop
Control height         44px
Primary button         44px
```

Operator:

```text
Panel padding          12–16px
Dense row              40–44px
Compact button         36px
Table row              40–44px
```

## 10.7 Radius

```text
Controls          6px
Buttons           6px
Cards/panels      8px
Large dialog      10–12px
```

Avoid oversized SaaS radii and pill-everything styling.

## 10.8 Borders

```text
Surface       1px border-subtle
Control       1px border-default
Focus         visible 2px focus treatment
```

Prefer whitespace/surface shift before extra dividers.

## 10.9 Buttons

Primary = one dominant action in the current view.

Driver primary:

```text
44px height · 14px/600 · 6px radius
```

Operator compact:

```text
36px height · 14px/500–600
```

Every button must define default, hover, pressed, focus-visible, disabled, and loading where applicable.

Destructive styling is only for actual destructive mutations.

## 10.10 Inputs/primitives

Prefer native HTML first, then proven accessible headless primitives for stateful controls.

Never use clickable `<div>` when a semantic element exists.

Field pattern:

```text
Label
Control
Supporting text OR error
```

## 10.11 Badges

Two families:

**Domain verdict/status**

```text
✓ VERIFIED FEASIBLE
⊘ PROVEN INFEASIBLE
? UNRESOLVED
△ FAULT
⚡ DISRUPTED
```

**Workflow**

```text
REVIEW REQUIRED
CHECKING LATEST STATE
ACTION PROPOSAL READY
```

Do not semantically flatten both into generic “status”.

## 10.12 Cards vs rows

Use containment cards for:

- Driver offers;
- constraint review;
- disruption;
- ActionProposal;
- incident review;
- dialogs/drawers.

Use compact rows for:

- stations;
- requests;
- events;
- charger states;
- activity feeds.

## 10.13 Tables/meters

Operator tables: 40–44px rows, subtle separators, semantic columns, numeric alignment where useful.

Power meter: always show text values; bar is supplementary. No decorative gauges.

## 10.14 Dialogs/drawers

Accessible focus trap, Escape behavior, focus return, ARIA labelling and scroll lock.

Recommended:

- Driver offer review: side sheet desktop / bottom sheet mobile;
- notifications: right drawer;
- event detail: right drawer;
- Copilot: right drawer;
- constraint relaxation: dialog/sheet.

---
# 11. Interaction/state matrix

| Context | State | UI presentation | Allowed action | Never imply |
|---|---|---|---|---|
| Driver | No request | request form | Find options | — |
| Driver | Evaluating | request + progress | wait/cancel if supported | reservation |
| Driver | VERIFIED_FEASIBLE | verified option | Review option | reserved |
| Driver | PROVEN_INFEASIBLE | proof state | modify/review | unresolved |
| Driver | UNRESOLVED | no verified conclusion | review/retry if supported | infeasible |
| Driver | Reviewing | exact offer | Accept exact option | booking |
| Driver | Accepted | latest-state check | wait | commit |
| Driver | Revalidation passed | verified checkpoint | proceed | reservation |
| Driver | ActionProposal ready | proposal artifact | view activity | committed session |
| Driver | Offer changed | recovery notice | review alternatives | silent substitution |
| Driver | Constraint proposal | exact delta | approve/reject exact change | generic AI permission |
| Driver | Disrupted | persistent notice | view/review | vehicle moved |
| Driver | New alternative | non-binding offer | Review alternative | rerouted |
| Operator | Fault | trusted runtime state | inspect | automatic reroute |
| Operator | Alternative | verifier outcome | open request | accepted |
| Operator | Notification | trusted deterministic message | review/open | runtime write |
| Operator | Agent note | explanation + evidence | inspect/navigate | authority |

---

# 12. Empty, loading, error and recovery

## Driver

### Empty

```text
No active charging request.
[Create charging request]
```

### API/network failure

```text
We could not load the latest request state.

No new charging decision has been made.

[Try again]
```

Never display stale data as current without an explicit stale indicator.

### No verified feasible option

If all evaluated options are proven infeasible:

```text
No evaluated option is currently verified feasible
under the current constraints.
```

Do not claim global unavailability beyond evaluated scope.

### Mixed infeasible/unresolved

```text
No verified feasible option is currently available.

Some evaluated options were proven infeasible.
Some evaluations remain unresolved.
```

## Operator

### No attention items

```text
✓ No operational issues currently require attention.
```

Do not fill empty space with decorative charts.

### Data unavailable

Differentiate:

- no events;
- loading events;
- event fetch failed;
- stale network state.

---

# 13. Accessibility baseline

Target: WCAG 2.2 AA intent.

## Keyboard

- logical tab order;
- visible focus;
- accessible modal/sheet focus trap;
- focus return;
- Escape handling;
- proper arrow-key behavior for menus/selects/tabs.

## Color

No important state relies on color alone. Pair status with icon + text.

## Contrast

Primary, secondary and muted text must maintain readable contrast.

## Forms

- labels programmatically associated;
- errors associated/announced;
- required state explicit;
- radio/combobox semantics preserved.

## Live updates

Use live regions carefully:

- disruption may be assertive only when necessary;
- verified alternative can be polite;
- do not announce every streaming event automatically.

## Motion

Respect `prefers-reduced-motion`.

---

# 14. Motion and feedback

Motion is restrained.

```text
Hover/focus tone       100–140ms
Drawer/dialog          160–200ms
Row state change       140–180ms
```

Avoid bouncing, animated gradients, permanent pulsing or excessive springs.

A disruption can use one brief attention transition, then settle into a static persistent state.

---

# 15. Microcopy contract

## Preferred terminology

```text
Charging request
Charging option
Verified option
Verified alternative
Review option
Accept this option
Accept this alternative
Latest-state check
Latest-state verification
Constraint change
Approve this change
ActionProposal ready
Disruption
Charger fault
No verified conclusion
Proven infeasible
```

## Forbidden in current MVP

```text
Reserved
Reservation confirmed
Booked
Booking confirmed
Charging confirmed
Committed
Session committed
Vehicle moved
Successfully moved
Rerouted successfully
Vehicle relocated
Charger secured
Slot guaranteed
```

unless a future backend milestone explicitly introduces that authority.

## Copy style

Prefer:

> Verified, non-binding alternative available.

Not:

> We found you a new station!

Prefer:

> Fresh acceptance is required.

Not:

> Confirm your reroute.

Prefer:

> ActionProposal ready.

Not:

> Charging confirmed.

---

# 16. Component hierarchy

## Shared

```text
AppShell
├── ProductIdentity
├── RoleSwitcher
├── ConnectionIndicator
├── StatusIcon
├── DomainStatusBadge
├── WorkflowBadge
├── Button
├── FormField
├── Dialog / Sheet
├── NotificationTrigger
└── Timestamp / VersionMeta
```

## Driver

```text
DriverPage
├── DriverTopBar
├── DriverRequestContext
│   ├── RequestId
│   ├── RequestSummary
│   └── WorkflowState
├── DriverMain
│   ├── ChargingRequestForm
│   ├── EvaluationProgress
│   ├── OfferCollection
│   │   └── OfferCard
│   ├── OfferReviewSheet
│   ├── RevalidationPanel
│   ├── ConstraintRelaxationReview
│   ├── RecoveryPanel
│   ├── RerouteAlternative
│   ├── ActionProposalSummary
│   └── RequestActivity
└── DriverStateRail
    ├── CurrentState
    ├── NextRequiredAction
    └── RequestSummary
```

## Operator

```text
OperatorShell
├── OperatorNav
├── OperatorTopBar
├── ConnectionIndicator
├── NotificationTrigger
└── DemoRoleSwitcher

OverviewPage
├── OperationalAttentionQueue
├── NetworkMiniSummary
├── StationHealthList
├── RecentRequestList
└── RecentEventFeed

StationDetailPage
├── StationHeader
├── SitePowerStatus
├── ChargerStateList
├── AffectedWorkList
└── StationEventFeed

RequestsPage
├── RequestFilters
└── RequestTable / RequestCards

RequestDetailPage
├── RequestHeader
├── OperationalStateSummary
├── WorkflowStateSummary
├── VerifiedAlternativeSummary
├── ActionProposalSummary
└── AuthorityTimeline

EventsPage
├── EventFilters
├── EventTimeline
└── EventDetailDrawer

NotificationDrawer

OperationsCopilotDrawer
├── ContextHeader
├── CopilotSummary
├── EvidenceLinks
└── OptionalPromptInput
```

---

# 17. Backend-to-UI contract requirements

These are **UI data requirements**, not permission to invent API fields. Exact DTO names are mapped during implementation.

## 17.1 Request composer

Requires:

- required energy;
- connector enum/options;
- deadline constraints;
- station references for preference;
- allowed preference modes;
- validation errors/reason codes;
- request identity after submission.

## 17.2 Offer card

Requires:

- stable offer identity;
- request identity;
- station identity/name;
- connector;
- charger identity only if exposed;
- feasibility verdict;
- reason code;
- travel estimate;
- arrival estimate;
- charging start estimate;
- completion estimate;
- source snapshot/version or evaluation timestamp if exposed;
- preference match where explicitly derivable.

Never fabricate allocation fields for `PROVEN_INFEASIBLE` or `UNRESOLVED`.

## 17.3 Pending offer / acceptance

Must preserve binding to:

- request ID;
- station;
- offer identity;
- source snapshot/version;
- verified evidence.

## 17.4 Revalidation

Requires:

- accepted/pending offer identity;
- latest state evidence/version;
- revalidation status;
- fresh evaluation outcome;
- coherence outcome;
- explicit changed/stale/new-alternative result where applicable.

## 17.5 Constraint relaxation

Requires:

- pending approval identity;
- exact constraint identity/type;
- current value;
- proposed value;
- display-safe reason;
- hard/protected indicator;
- approval/rejection state.

## 17.6 ActionProposal

Requires:

- proposal ID;
- request ID;
- proposal status;
- exact station/charger/allocation data exposed;
- verified evidence reference;
- source state/version;
- current minute/evaluation time;
- expiry if available.

## 17.7 Disruption

Requires trusted:

- event ID;
- event type;
- affected request/session;
- station;
- charger;
- timestamp/current minute;
- runtime state;
- Driver-safe explanation;
- alternative-evaluation state when available.

## 17.8 Reroute alternative

Requires:

- stable new offer identity;
- source request/session;
- target station;
- travel/completion estimates;
- remaining energy context if exposed;
- verifier verdict;
- fresh acceptance requirement.

The UI must not interpret this as relocation.

## 17.9 Network overview

Requires:

- authoritative current time/state version;
- stations;
- station health;
- charger states;
- site load/capacity;
- authoritative counts;
- disrupted work;
- attention-worthy trusted events/notifications.

## 17.10 Station detail

Requires station ID/name, health, site load/capacity, charger IDs/connectors/states/power, affected work and trusted station events.

## 17.11 Request detail

Requires relationships across:

```text
request
→ offer(s)
→ explicit acceptance
→ revalidation
→ ActionProposal
→ runtime event/disruption
→ new verified alternative
→ new acceptance cycle
→ trusted notification
```

The timeline must not be reconstructed from Agent working memory.

## 17.12 Events

Requires event ID, time, source/category, event type, affected entities and deterministic display-safe data.

## 17.13 Notifications

Requires:

- trusted recipient context;
- channel;
- event ID;
- notification type;
- status;
- severity;
- `requires_user_action`;
- deterministic rendering/content.

Dedup identity:

```text
(recipient, channel, event_id, notification_type)
```

Do not present in-memory/console delivery as real push/email/SMS.

## 17.14 Copilot

Requires bounded Agent output plus references to trusted evidence/results/events and exact clarification/approval state where applicable.

---

# 18. Authority guardrails

## Operator

Do not invent controls for:

```text
Acknowledge fault
Retry solver
Trigger reroute
Reserve station
Commit session
Move vehicle
Admit EV
Override protected session
Force Agent proposal
```

unless a backend contract explicitly exposes the action and error semantics.

## Driver

Driver may:

- submit a request;
- review an option;
- explicitly accept an exact option;
- approve/reject an exact relaxable constraint;
- review and explicitly accept a new alternative.

Driver does not reserve, commit, force runtime state or physically move a vehicle.

---

# 19. Canonical demo story

## 1 — Submit

Driver:

```text
24 kWh
CCS2
Deadline 18:30
Prefer Station C
```

Operator sees `RQ-1042`.

## 2 — Verified option

Driver:

```text
✓ Station C
VERIFIED_FEASIBLE
[Review option]
```

Operator timeline:

```text
VERIFIER
Station C VERIFIED_FEASIBLE
```

## 3 — Explicit acceptance

Driver:

```text
[Accept this option]
```

Operator:

```text
WORKFLOW
Driver explicitly accepted Station C.
```

## 4 — Latest state

Driver:

```text
Checking latest network state…
```

## 5 — Proposal

Driver:

```text
✓ Verified after latest-state check
ACTION PROPOSAL READY
```

No reservation language.

## 6 — Fault

Operator focal attention:

```text
△ C-02 FAULT
⚡ RQ-1042 DISRUPTED
```

## 7 — Driver disruption

```text
⚡ CHARGING DISRUPTED
```

## 8 — Alternative

Verifier finds:

```text
Station A
VERIFIED_FEASIBLE
```

Operator:

```text
✓ VERIFIED ALTERNATIVE
Fresh driver acceptance required.
```

Driver:

```text
✓ VERIFIED ALTERNATIVE AVAILABLE
[Review alternative]
```

## 9 — New explicit acceptance

Driver:

```text
[Accept this alternative]
```

Old Station C acceptance is not reused.

## 10 — Revalidation again

```text
Checking latest network state…
```

## 11 — New proposal

```text
ACTION PROPOSAL READY
Station A
```

Demo ends without implying reservation, booking, physical relocation or committed charging.

---

# 20. Demo controls

If deterministic demo controls are needed later, isolate them visibly:

```text
DEMO CONTROLS
Inject C-02 fault
Advance simulation
Reset scenario
```

They must be marked non-production and must not look like normal Operator authority.

---

# 21. Responsive summary

| Surface | Desktop | Tablet | Mobile |
|---|---|---|---|
| Driver | 65/35 workflow + rail | one column | first-class one column |
| Driver review | side sheet/dialog | sheet | bottom sheet |
| Operator overview | nav + workbench | compact nav | incident-first |
| Station detail | full physical detail | one column | compact |
| Request detail | wide authority timeline | one column | stacked timeline |
| Events | list + drawer | list + drawer | list + full sheet |
| Copilot | right drawer | overlay | full-height sheet |

---

# 22. Visual review rules

## Focal point test

- Driver: current decision/action.
- Operator Overview: Needs Attention.
- Station Detail: physical station state.
- Request Detail: current state + authority timeline.
- Events: event stream.

## Squint test

When visually blurred, the primary state/action should remain dominant and no decorative area should compete.

## Signature test

The design should visibly express P-036 in at least these places:

1. authority-aware Request Detail timeline;
2. dedicated feasibility verdict treatments;
3. Driver current-state/next-action rail;
4. Operator Needs Attention zone;
5. persistent non-binding proposal/offer semantics.

## Token test

Tokens must be meaningful to this product's operational world; avoid arbitrary color/radius proliferation.

---

# 23. Implementation rules for later frontend work

When implementation starts:

1. inspect existing frontend/tooling first;
2. reuse the repository framework/styling conventions;
3. do not introduce a new component library without need;
4. prefer semantic native HTML;
5. use accessible primitives for complex stateful controls;
6. extract repeated components on actual reuse;
7. bind styling to semantic tokens;
8. avoid scattered hard-coded hex/spacing values;
9. visually verify desktop and mobile;
10. run build/typecheck/tests.

When a stable design system file is desired, save these decisions into `.interface-design/system.md`:

- Precision Energy Operations direction;
- borders-only depth;
- 4px spacing base;
- Driver vs Operator density;
- typography;
- status/icon vocabulary;
- reusable control measurements;
- focal patterns.

---

# 24. Lane B MVP acceptance checklist

## IA/routes

- [ ] Driver and Operator remain separate.
- [ ] Driver has no unnecessary child routes.
- [ ] Operator routes remain minimal.
- [ ] Role switcher is demo-only.

## Driver

- [ ] Request supports energy, connector, deadline and station preference.
- [ ] Any/Prefer/Only semantics remain distinct.
- [ ] `VERIFIED_FEASIBLE` is non-binding.
- [ ] `PROVEN_INFEASIBLE` and `UNRESOLVED` are visually/semantically distinct.
- [ ] Option list uses `Review option`.
- [ ] Explicit acceptance occurs in review.
- [ ] Latest-state revalidation is visible.
- [ ] No silent substitution.
- [ ] New alternative requires new acceptance.
- [ ] Constraint approval is exact/bound.
- [ ] ActionProposal is clearly non-commit.
- [ ] Disruption is persistent.
- [ ] Reroute does not imply movement.
- [ ] Mobile Driver is first-class.

## Operator

- [ ] Needs Attention is Overview focal point.
- [ ] Station list is compact, not equal-card grid.
- [ ] Physical, verifier and workflow states are separated.
- [ ] Request Detail includes authority timeline.
- [ ] Events are human-readable.
- [ ] Notifications preserve deterministic semantics.
- [ ] Copilot is contextual, not dominant.
- [ ] No invented mutation authority.
- [ ] Healthy/empty state is designed.

## Design system

- [ ] Borders-only depth.
- [ ] 4px spacing grid.
- [ ] One product accent.
- [ ] Semantic colors only for meaning.
- [ ] Important status never relies on color alone.
- [ ] Driver and Operator density intentionally differ.
- [ ] Type hierarchy uses weight/tone as well as size.
- [ ] Controls define all interaction states.
- [ ] No excessive gradients/glass/shadows.
- [ ] No marketing landing-page styling.

## Accessibility

- [ ] Keyboard navigation.
- [ ] Focus-visible.
- [ ] Dialog focus management.
- [ ] Label/error association.
- [ ] AA contrast intent.
- [ ] Reduced-motion support.
- [ ] Dynamic updates announced responsibly.

---

# 25. Open items before implementation

These do not block the design baseline but must be mapped to the final backend/repo before code:

1. exact final API/DTO field names;
2. final Station A/B/C demo fixture values;
3. whether any Operator mutation endpoints exist;
4. exact request/session lifecycle fields exposed;
5. exact proposal expiry/state representation;
6. exact source state/snapshot/version representation;
7. whether retry/re-evaluation has an explicit API action;
8. polling vs SSE/WebSocket/demo refresh;
9. existing frontend stack/component system at final M4 baseline;
10. whether IBM Plex is adopted or mapped to an existing repository font system.

These are mapping questions, not permission to invent behavior.

---

# 26. Final design statement

P-036 is a **precision EV-energy operations product**.

Driver:

> guided, low-noise, decision-oriented, explicit about non-binding options and fresh revalidation.

Operator:

> dense, operational, incident-first, authority-aware, optimized for scanning and explanation.

Agent:

> bounded contextual copilot, never the source of physical truth.

Signature UX:

```text
physical runtime truth
        +
verified numerical feasibility
        +
explicit user acceptance
        +
fresh-state revalidation
        +
bounded Agent orchestration
```

The interface must never pretend that a verified option is already a reservation, committed session or physical relocation.

---

# Appendix A — Canonical Driver labels

```text
CREATE REQUEST
FINDING OPTIONS
VERIFIED OPTIONS
REVIEW OPTION
EXPLICIT ACCEPTANCE
CHECKING LATEST NETWORK STATE
VERIFIED AFTER REVALIDATION
ACTION PROPOSAL READY

CHARGING DISRUPTED
VERIFIED ALTERNATIVE AVAILABLE
REVIEW ALTERNATIVE
EXPLICIT ACCEPTANCE
CHECKING LATEST NETWORK STATE
ACTION PROPOSAL READY
```

# Appendix B — Canonical Operator labels

```text
NEEDS ATTENTION
STATION HEALTH
RECENT REQUESTS
RECENT EVENTS

RUNTIME
VERIFIER
WORKFLOW
AGENT

HEALTHY
CONGESTED
FAULT
DISRUPTED

VERIFIED_FEASIBLE
PROVEN_INFEASIBLE
UNRESOLVED

REVIEW REQUIRED
CHECKING LATEST STATE
ACTION PROPOSAL READY
```

# Appendix C — Canonical safety statements

> Verified options are non-binding and do not create reservations.

> Accepting an option starts a fresh latest-state check.

> A new alternative requires fresh explicit acceptance.

> An ActionProposal is not a reservation, admission or committed charging session.

> A verified reroute alternative does not move the vehicle automatically.

> UNRESOLVED means no verified conclusion is available; it does not mean infeasible.
