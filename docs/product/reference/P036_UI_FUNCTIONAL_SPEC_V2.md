Câp# P-036 — Product UI Functional Specification V2
## Code-grounded authoritative UI specification

**Scope:** `/driver` + `/operator`  
**Status:** historical authority/acceptance reference; superseded as the target layout
**Basis:** merged from the original full UI design specification and a direct audit of the current P-036 code archive (`frontend`, `src/product`, M4 Agent, network offers, runtime, economics, Product tests and docs).

> This V2 replaces the need to read the earlier design spec and code-audit as separate instructions.  
> If this file conflicts with the implementation, **current backend authority semantics win** and the implementation gap must be reported rather than hidden or faked.
>
> For the active rebuild, [`../../plans/P036_PRODUCT_REBUILD_MASTER_PLAN.md`](../../plans/P036_PRODUCT_REBUILD_MASTER_PLAN.md) owns product structure, phase state and UX direction. This file continues to own useful safety invariants unless the master plan or a newer canonical contract explicitly replaces them.

---

# 0. Source-of-truth rules

The final UI must be designed from **what P-036 actually does**, not from what a generic EV app “should” do.

Priority order:

1. canonical runtime/domain/solver/verifier semantics;
2. Product read models and API behavior;
3. this UI specification;
4. visual convenience.

The UI may reorganize, explain and expose existing capability. It must not invent backend truth.

---

# 1. Non-negotiable product truth

- `RUNTIME` owns physical/runtime state.
- `VERIFIER` owns physical feasibility evidence.
- `WORKFLOW` owns acceptance/revalidation state.
- `AGENT` explains and coordinates; it does not reserve, commit, admit, move, release or relocate a vehicle.
- `Offer != reservation`.
- `Acceptance != commit`.
- `ActionProposal != commit`.
- `UNRESOLVED != PROVEN_INFEASIBLE`.
- A completed charging target releases electrical capacity, not physical charger occupancy.
- Physical occupancy remains until explicit `VEHICLE_DEPARTED`.
- Economics ranks only eligible verified offers.
- Cost never overrides hard physical constraints, protected obligations, deadline or service feasibility.
- Driver station preference is a preference unless encoded as a hard constraint.
- Do not fabricate battery SoC or “100% battery” where the canonical model only knows `required_energy_kwh`.
- Do not fabricate tariff, driver price, revenue, profit or a “balanced score”.
- Do not fabricate live charging progress from frontend timers.
- Do not present relocation/reroute as physical vehicle movement.

The UI must make these boundaries understandable without forcing normal users to read internal implementation terminology.

---

# 2. Code-grounded capability matrix

Legend:

- **✅** available
- **⚠️** available but underexposed / awkward
- **❌** not currently exposed
- **DEFER / WIRING** means do not fake it in frontend

| Capability | Core/backend | Product/read model | Current UI | Required V2 action |
|---|---:|---:|---:|---|
| Natural-language charging request | ✅ M4 grounding | ✅ Driver chat path | ⚠️ structured form synthesizes utterance | **REWIRE** — real free-text Driver conversation |
| Optional live LLM grounding | ✅ | ✅ config/composition | ❌ | **KEEP CONFIG-ONLY**; UI must not depend on it |
| Top-K network recommendation | ✅ M3 | ✅ | ✅ | **KEEP + ELEVATE** as primary decision artifact |
| Travel / arrival / start / completion | ✅ | ✅ | ✅ | **KEEP + IMPROVE HIERARCHY** |
| Planned charger / connector | ✅ | ✅ | ✅ | **KEEP** |
| Solver optimization status | ✅ | ✅ `optimization_status` | ❌/buried | **REVEAL** |
| Highest proven stage | ✅ | ✅ `highest_proven_stage` | ❌ | **REVEAL** in evidence disclosure |
| Independent verifier result | ✅ | ✅ `verification_status` | ⚠️ partially shown | **ELEVATE** |
| Source/evidence version | ✅ | ✅ `source_version` | ❌/buried | **REVEAL** in technical details |
| Economics cost | ✅ M5 | ✅ | ✅ | **KEEP + ELEVATE** |
| Economics currency/provenance | ✅ | ✅ | ⚠️ | **REVEAL** |
| Economic ranking applied/rank | ✅ | ✅ | ⚠️ | **REVEAL** |
| Economic proof/evidence state | ✅ Product demo evidence | ✅ | ❌/buried | **REVEAL CAREFULLY** |
| Evidence-driven option labels | ✅ | ✅ | ✅/partial | **KEEP**; no invented labels |
| “Why this station?” | ✅ M4 | ✅ | ✅ action exists | **REWIRE** into natural conversation |
| Explicit acceptance | ✅ M4.3 | ✅ | ✅ | **KEEP** |
| Latest-state revalidation | ✅ | ✅ workflow/events | ⚠️ weak rail | **ELEVATE** |
| Non-binding ActionProposal | ✅ | ✅ | ✅ | **KEEP + REDESIGN PRESENTATION** |
| Stale acceptance recovery | ✅ | ✅ | ⚠️ indirect | **MAKE EXPLICIT** |
| Fault runtime transition | ✅ M3 runtime | ✅ demo control | ✅ | **FLAGSHIP DEMO** |
| Disrupted session | ✅ | ✅ | ⚠️ buried | **ELEVATE** |
| Verified reroute alternatives | ✅ | ✅ | ✅ | **ELEVATE** as recovery sequence |
| Fresh acceptance after reroute | ✅ | ✅ | ✅ | **MAKE WORKFLOW CLEAR** |
| Notifications | ✅ M4 | ✅ | ✅ Needs Attention | **KEEP + IMPROVE** |
| Station charger state | ✅ | ✅ | ✅ | **KEEP** |
| Site power/capacity | ✅ | ✅ | ✅/partial | **ELEVATE ON OPERATOR** |
| Runtime current minute | ✅ | ✅ | ✅/partial | **USE AS “NETWORK NOW” CONTEXT** |
| Runtime `remaining_energy_kwh` in fault-session snapshot | ✅ | ✅ | ❌ | **REVEAL WHERE PRESENT** |
| Runtime phase/service status | ✅ | ✅ | ✅/buried | **ELEVATE** |
| Authority summary RUNTIME/VERIFIER/WORKFLOW/AGENT | ✅ | ✅ | ✅/buried | **ELEVATE AS EVIDENCE SYSTEM** |
| Trusted event stream | ✅ | ✅ | ✅ | **MAKE CENTRAL TIMELINE** |
| Operator Copilot | ✅ | ✅ | ⚠️ fixed hard-coded question | **REWIRE** to real read-only conversation |
| Copilot evidence refs | ✅ | ✅ | ❌/weak | **REVEAL** |
| Four-policy comparison | ✅ | ✅ | ✅ | **KEEP — HIGH-VALUE DEMO ARTIFACT** |
| Fairness/provenance flags | ✅ | ✅ | ⚠️ prose/weak | **REVEAL COMPACTLY** |
| `VERIFIED_FEASIBLE` / `PROVEN_INFEASIBLE` / `UNRESOLVED` | ✅ | ✅ | ✅/partial | **KEEP DISTINCT + EXPLAIN** |
| Full normal charging lifecycle start → progress → complete → depart | ✅ runtime core | ❌ insufficient Product demo controls/read model | ❌ | **DO NOT FAKE — THIN PRODUCT WIRING REQUIRED FIRST** |
| Vehicle relocation/recovery mutation | ✅ runtime authority | ❌ intentionally not Agent action | ❌ | **DO NOT EXPOSE AS AGENT ACTION** |

---

# 3. Critical state-coherence defect to fix before visual polish

The observed case:

- current request shows `SAFE_FAILURE`;
- “no verified charging options” is shown;
- an old ActionProposal remains visible.

This is consistent with current Product state handling.

On a new recommendation for an existing request ID, current code updates request state/offers/reply but does not necessarily clear old:

- `proposal`;
- `accepted_station_id`.

This is a **Product state-coherence issue**, not merely a CSS issue.

## Required invariant

> Every visible offer, accepted station, workflow state and ActionProposal must belong to the current request state and current evidence/source version.

A fresh failed or clarification-required request must never leave an old proposal appearing current.

## UI-0 implementation requirement

Before any UI polish:

- clear or explicitly stale old ActionProposal on a new failed/clarification request;
- clear accepted station where it is no longer current;
- reset must clear request-specific stale artifacts;
- current request, offers, workflow, accepted station and proposal must remain coherent;
- do not solve this only with conditional CSS if stale Product state still exists.

---

# 4. Product design direction

## 4.1 Driver

The Driver opens P-036 because they need a charging decision now.

They should be able to:

- ask naturally;
- see the system evaluate options;
- compare verified alternatives;
- understand why one ranks first;
- choose another verified option if desired;
- see latest-state revalidation;
- receive a non-binding ActionProposal;
- see what happens when network state changes.

**Primary verb:** choose a verified charging option.

**Feel:** calm, guided, trustworthy, low cognitive load.  
Not a dashboard. Not an engineering console.

---

## 4.2 Operator

The Operator opens P-036 to notice disruption, understand network truth and decide what deserves attention.

**Primary verb:** triage network state and exceptions.

**Feel:** compact, operational, evidence-rich, quiet urgency.  
Not a KPI marketing dashboard.

---

# 5. Design principles

## 5.1 One focal point per view

### `/driver`
Focal point = **current verified charging decision**

### `/operator`
Focal point = **Needs Attention**

Do not give equal visual weight to every available widget.

---

## 5.2 Chat is a doorway, not the whole product

The final product must not look like:

> “Ask AI → get Station B.”

It should look like:

> “State-aware network coordination → optimization → verification → transparent trade-offs → explicit human choice → latest-state revalidation → bounded ActionProposal → disruption recovery.”

Chat is how the Driver/Operator enters and interrogates this system.

---

## 5.3 Signature element — Verified Decision Rail

Use a reusable evidence/workflow rail:

`REQUEST → OPTIMIZER → VERIFIER → DRIVER CHOICE → LATEST STATE → ACTION PROPOSAL`

Each stage can expose:

- pending / running / passed / blocked / stale;
- responsible authority;
- short human-readable explanation;
- technical disclosure.

Fault recovery variant:

`FAULT → DISRUPTED → ALTERNATIVES → VERIFIED → FRESH ACCEPTANCE`

This should become the recognizable visual signature of P-036.

---

# 6. Visual system

## 6.1 Density

Use an 8px spacing grid.

### Driver
- horizontal page padding: 24–32px desktop, 16px mobile;
- section gaps: 24–32px;
- panel padding: 18–24px;
- controls: minimum 44px hit target;
- readable conversation width: roughly 720–820px.

### Operator
- horizontal page padding: 20–24px;
- panel padding: 12–16px;
- rows: ~44–52px;
- section gaps: 16–24px;
- tables/rows may be denser.

---

## 6.2 Depth

Use quiet borders and subtle surface shifts.

Avoid:
- dramatic shadows;
- decorative gradients;
- every section becoming a floating card.

Use cards only where an artifact deserves a boundary:
- recommended option;
- ActionProposal;
- incident/attention item;
- selected request detail.

Station/network summaries should prefer structured rows.

---

## 6.3 Color

Most of the screen stays neutral.

Semantic color only:

- verified/healthy → green;
- warning/stale/attention → amber;
- fault/proven infeasible → red;
- unresolved/unknown → muted neutral or blue-gray;
- selected/current action → one product accent.

Color must never be the only carrier of status.

---

## 6.4 Typography

Suggested scale:

- caption/meta: 11–12px;
- body: 14px;
- emphasized body/value: 14px semibold;
- subsection: 16–18px;
- section: 20–22px;
- page title: ~28px.

Prefer weight/opacity before font-size escalation.

Use tabular numerals for:
- kWh;
- kW;
- time;
- cost;
- station counts.

---

# 7. Global shell

```text
┌───────────────────────────────────────────────────────────────┐
│ PP-036    Driver | Operator                    Network 10:14  │
├───────────────────────────────────────────────────────────────┤
│                                                               │
│ page content                                                  │
│                                                               │
└───────────────────────────────────────────────────────────────┘
```

Required:

- obvious Driver / Operator role switch;
- current network/simulated minute when canonical data exists;
- subtle demo/reset controls;
- no giant health/debug badge;
- no permanent giant `SAFE_FAILURE` banner when no active request exists.

---

# 8. `/driver` — target information architecture

Desktop:

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ HEADER                                                                     │
├────────────────────────────────────────────────┬───────────────────────────┤
│ CONVERSATION / CURRENT REQUEST                 │ CURRENT DECISION          │
│                                                │                           │
│ Driver messages                                │ Verified Decision Rail    │
│ Agent responses                                │ Current workflow state    │
│ optional structured request                    │ ActionProposal artifact   │
│ chat composer                                  │                           │
├────────────────────────────────────────────────┴───────────────────────────┤
│ VERIFIED OPTIONS — TOP K                                                  │
│ Recommended option + alternatives                                         │
├────────────────────────────────────────────────────────────────────────────┤
│ EVIDENCE / ECONOMICS / WHY / TECHNICAL DETAILS                            │
└────────────────────────────────────────────────────────────────────────────┘
```

Mobile order:

1. conversation;
2. verified options;
3. decision rail;
4. evidence/details.

---

# 9. Driver conversation

### Code status
- Backend capability: **EXISTS**
- Product path: **EXISTS**
- Current UI: **HIDDEN behind structured form**
- Action: **REWIRE**

Required:

- free-text input is the primary interaction;
- visible local conversation history;
- Driver and Agent visually distinct;
- recommendation request and follow-up “why” share current request context;
- structured form becomes optional assisted input;
- loading state while recommendation is running;
- clarification/safe-failure shown conversationally rather than as a giant raw enum.

Example:

**Bạn**  
“T cần 20 kWh trước 18:00, ưu tiên trạm C.”

**P-036 Agent**  
“Tìm thấy 3 phương án đã được xác minh. Trạm B đang đứng đầu vì chi phí điện ước tính thấp hơn trong khi vẫn đáp ứng các ràng buộc của bạn.”

Compact follow-ups:

- `Xem 3 phương án`
- `Tại sao B?`
- `Xem bằng chứng`

Do not make every backend event a huge speech bubble.

---

# 10. Structured Driver form

### Code status
- Exists today.
- Keep it.
- Demote it.

Place under:

**“Nhập nhanh bằng biểu mẫu”**

Collapsed by default.

Fields may include current supported request inputs:
- energy needed;
- connector;
- completion deadline;
- station preference mode;
- station.

Submitting the form must enter the same current conversation/request state as a natural-language request.

---

# 11. Recommendation loading

Current real recommendation latency is several seconds. Do not leave the page visually frozen.

Use truthful staged language:

```text
Đang đánh giá mạng sạc…

✓ Đã đọc trạng thái mới nhất
● Đang xử lý các phương án khả thi
○ Đang xác minh kết quả
○ Đang chuẩn bị so sánh phương án
```

Important:

- do not fake exact solver/station progress unless backend exposes it;
- do not claim economic ranking is complete before result exists;
- generic truthful loading is better than fictional progress.

After result returns, collapse to the Verified Decision Rail.

---

# 12. Driver Top-K verified options

### Code status
- Backend: **EXISTS**
- Product payload: **EXISTS**
- Current UI: **EXISTS but under-emphasized**
- Action: **ELEVATE**

This is the primary Product artifact after recommendation.

Do not hide it below long explanatory copy.

## 12.1 Recommended option

```text
ĐỀ XUẤT

TRẠM B                              KHẢ THI — ĐÃ XÁC MINH
Tiết kiệm nhất

5 phút đi lại
Bắt đầu 10:19
Hoàn tất 10:44
Bộ sạc B-01
Chi phí điện ước tính 2.000

[Chọn trạm B]     [Tại sao phương án này?]
```

## 12.2 Alternatives

Alternatives are quieter but still fully comparable:

```text
TRẠM C           Ưu tiên của bạn       KHẢ THI — ĐÃ XÁC MINH
8 phút           Hoàn tất 10:49        4.000
[Chọn]
```

Driver must remain free to choose another verified option.

---

# 13. Driver option fields

Expose existing payload values where present:

- station;
- charger;
- connector;
- travel time;
- arrival;
- charging start;
- completion;
- relevant allocated/planned power where provided;
- estimated procurement cost;
- currency;
- provenance;
- economic rank/ranking applied;
- recommendation label;
- verification status;
- optimization status;
- highest proven stage;
- source version;
- preferred station relationship.

Do not invent fields missing from payload.

---

# 14. Solver + verifier evidence

### Code status
- `optimization_status`: **EXISTS**
- `verification_status`: **EXISTS**
- `highest_proven_stage`: **EXISTS**
- `source_version`: **EXISTS**
- Current visual treatment: **underexposed**

Add a compact **“Bằng chứng”** disclosure per option.

Collapsed summary:

```text
✓ Solver OPTIMAL
✓ Verifier PASS
Bằng chứng đầy đủ ▾
```

Expanded:

```text
Optimization status    OPTIMAL
Highest proven stage   CANONICAL_SOLUTION
Verifier               PASS
Source version          ...
```

Normal Driver copy should be human-readable. Canonical enums remain available in technical detail.

Do not claim global optimality beyond backend proof semantics.

---

# 15. Economics

### Code status
Existing Product data includes more than current visual hierarchy communicates.

Show:

- estimated procurement cost;
- currency;
- provenance;
- economic rank;
- whether economic ranking was applied;
- proof/evidence status where available;
- evidence-driven label.

Example:

```text
CHI PHÍ ĐIỆN ƯỚC TÍNH

Trạm B     2.000     Tiết kiệm nhất
Trạm C     4.000     Ưu tiên của bạn
Trạm A     6.000
```

Do not:
- show revenue/profit;
- invent driver price;
- invent weighted “cost + wait” score;
- call something “Cân bằng nhất” without an explicit score;
- call Product demo economics proven optimal if canonical evidence only supports `EVIDENCE_ONLY`;
- hide missing/incompatible economics by displaying zero.

---

# 16. “Why this station?”

### Code status
- Backend/Product behavior: **EXISTS**
- Current UI action: **EXISTS**
- Natural conversational experience: **MISSING**

Support:

- free-text: “Tại sao B?”;
- button: `Tại sao phương án này?`;
- evidence disclosure.

Response must be grounded in visible values such as:

- travel;
- arrival/wait;
- completion;
- preference;
- verifier status;
- economics.

Example:

> “Trạm B và C đều đã được xác minh khả thi. B đứng trước vì chi phí mua điện ước tính thấp hơn. Trạm C vẫn là lựa chọn hợp lệ và khớp với ưu tiên của bạn.”

Evidence footer:

`VERIFIER · ECONOMICS · AGENT`

Agent is the explanation authority, not feasibility authority.

---

# 17. Status semantics

Never collapse these into one generic failure.

### `VERIFIED_FEASIBLE`
Human label: **Khả thi — đã xác minh**

### `PROVEN_INFEASIBLE`
Human label: **Đã chứng minh không khả thi**

### `UNRESOLVED`
Human label: **Chưa đủ bằng chứng**

Tooltip:

> “Chưa đủ bằng chứng không có nghĩa là phương án đã được chứng minh không khả thi.”

Only `VERIFIED_FEASIBLE` is selectable.

---

# 18. Acceptance → latest-state revalidation

### Code status
- Explicit acceptance: **EXISTS**
- Latest-state revalidation: **EXISTS**
- Current UI treatment: **too weak**

After Driver selects a verified option:

```text
✓ Bạn đã chọn Trạm B                     DRIVER
↓
✓ Đọc trạng thái mạng mới nhất           RUNTIME
↓
✓ Xác minh lại phương án                  VERIFIER
↓
✓ Lựa chọn vẫn hợp lệ                    WORKFLOW
↓
● ACTION PROPOSAL READY                  WORKFLOW
```

If stale:

```text
⚠ Phương án trước không còn hiện hành
Trạng thái mạng đã thay đổi.
Cần một phương án mới đã được xác minh.
```

No “Booked”, “Reserved”, “Confirmed charging slot” language.

---

# 19. ActionProposal

### Code status
- Exists and is already rendered.
- Presentation is too technical.
- State coherence bug must be fixed.

Target presentation:

```text
ĐỀ XUẤT HÀNH ĐỘNG

Trạm B · B-01
Đã xác minh lại lúc 10:14

Đây là đề xuất không ràng buộc.
Việc xác nhận không tạo đặt chỗ, cam kết phiên sạc
hoặc di chuyển phương tiện.

[Chi tiết kỹ thuật ▾]
```

Raw proposal IDs belong in collapsed technical detail.

Proposal must disappear or become explicitly stale when it no longer belongs to current state/evidence.

---

# 20. Fault / disruption / reroute — flagship Driver demo

### Code status
- Fault: **EXISTS**
- disrupted session: **EXISTS**
- notifications: **EXISTS**
- reroute alternatives: **EXISTS**
- fresh acceptance: **EXISTS**
- current presentation: **present but not flagship**

This should be one of the main demo sequences.

```text
⚠ TRẠNG THÁI MẠNG ĐÃ THAY ĐỔI

C-02 tại Trạm C chuyển sang FAULTED.
Phương án trước không còn được sử dụng.

Đang kiểm tra phương án thay thế…
```

Then:

```text
PHƯƠNG ÁN THAY THẾ ĐÃ XÁC MINH

Trạm B      KHẢ THI — ĐÃ XÁC MINH
Trạm A      KHẢ THI — ĐÃ XÁC MINH

Bạn cần chọn lại một phương án.
```

Use recovery rail:

`FAULT → DISRUPTED → ALTERNATIVES → VERIFIED → FRESH ACCEPTANCE`

Do not imply the vehicle automatically moved.

---

# 21. Driver runtime/session strip

### Exact code boundary

Runtime core is richer than current Product demo.

## Already available to Product in current fault-session snapshot

Where data is present, show:

- request ID;
- station/charger;
- phase;
- service status;
- `remaining_energy_kwh`;
- energy deadline;
- earliest start;
- current runtime minute.

Example:

```text
PHIÊN BỊ ẢNH HƯỞNG

RQ-1042 · Trạm C · C-02
Trạng thái: DISRUPTED
Năng lượng còn lại: 8.4 kWh
Hạn năng lượng: 18:00
```

## Do not show yet

Do not fabricate a normal live strip such as:

- “12.4 / 20 kWh charged”;
- animated charging progress;
- battery percentage;
- completion animation;
- departure button;

unless a Product adapter exposes canonical normal runtime observations/transitions.

---

# 22. Full charging lifecycle — exact boundary

## Runtime core already supports

- session admission;
- vehicle connection;
- observation-based remaining-energy synchronization;
- connected charging;
- target completion → `CONNECTED_COMPLETE`;
- completed vehicle remains physically connected/occupied;
- explicit `VehicleDeparted`;
- fault/recovery;
- relocation transition as runtime authority.

## Current Product demo already supports

- canonical runtime session for fault demo;
- authoritative fault transition;
- disrupted session snapshot;
- remaining energy in that snapshot;
- notification;
- verified reroute alternatives.

## Current Product demo does NOT expose enough controls for

- ActionProposal → authoritative normal session admission;
- advancing simulated charging time/observations from web;
- interactively driving completion;
- explicit departure control.

Therefore:

> **Do not fake full charging lifecycle in frontend.**

If this becomes required for the demo, add the smallest Product adapter/read-model wiring first, using runtime authority. This is a Product wiring task, not a CSS/animation task.

---

# 23. `/operator` — target information architecture

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ HEADER                                                                     │
├──────────────────────────────┬─────────────────────────────────────────────┤
│ NEEDS ATTENTION              │ NETWORK NOW                                 │
│ fault/disruption/unresolved  │ station/charger/power/work                  │
├──────────────────────────────┼─────────────────────────────────────────────┤
│ OPERATOR COPILOT             │ REQUEST / EVENT TIMELINE                    │
│ read-only conversation       │ evidence/workflow                           │
├──────────────────────────────┴─────────────────────────────────────────────┤
│ FOUR-POLICY COMPARISON / RECENT EVENTS                                    │
└────────────────────────────────────────────────────────────────────────────┘
```

Do not begin with four equal KPI cards.

---

# 24. Operator Needs Attention

### Code status
- Notifications/read model: **EXISTS**
- Current UI: **EXISTS**
- Action: **KEEP AS FOCAL POINT**

Example rows:

```text
FAULT
C-02 · Trạm C
10:21
1 phiên bị gián đoạn
[Kiểm tra]
```

```text
UNRESOLVED
RQ-1048
Chưa đủ bằng chứng để xuất bản phương án
[Kiểm tra]
```

Sort by operational urgency, not by decorative card order.

---

# 25. Operator Network Now

### Code status
Existing:

- charger status;
- station state;
- site power/capacity;
- current minute;
- affected/disrupted work.

Target:

```text
TRẠM A
A-01   AVAILABLE
32 / 60 kW
Không có phiên gián đoạn

TRẠM B
B-01   CHARGING
60 / 120 kW
RQ-1042

TRẠM C
C-02   FAULTED
1 phiên bị gián đoạn
```

When present, show affected work details:
- remaining energy;
- deadline;
- phase;
- service status.

Do not invent utilization percentage.

---

# 26. Operator request/session detail

Selecting a request should expose:

- request constraints;
- current/selected verified offer;
- acceptance state;
- latest revalidation;
- ActionProposal;
- current runtime/fault evidence;
- alternatives;
- authority summary;
- timeline.

Use one correlated timeline:

`RUNTIME → VERIFIER → WORKFLOW → AGENT`

This makes backend authority visible without turning the page into raw logs.

---

# 27. Operator Copilot

### Code status
- Backend/Product: **EXISTS**
- Current UI: only one fixed question
- Action: **REWIRE**

Final UI:

- text input;
- conversation history;
- suggested questions;
- clear `Read-only` label;
- evidence refs shown per answer.

High-value questions:

- “Tại sao RQ-1042 bị gián đoạn?”
- “Điều gì vừa thay đổi?”
- “Có phương án thay thế nào đã được xác minh?”
- “Tại sao request này là UNRESOLVED?”
- “Bằng chứng nào hỗ trợ đề xuất này?”

Example:

**Operator**  
“Tại sao RQ-1042 bị gián đoạn?”

**Copilot**  
“C-02 chuyển sang FAULTED lúc 10:21. Runtime đánh dấu phiên bị gián đoạn. Hai phương án thay thế hiện đã được Verifier xác minh.”

Evidence:

`RUNTIME · VERIFIER · AGENT`

Copilot must never expose mutation actions:
- reserve;
- commit;
- admit;
- move;
- release.

---

# 28. Authority/evidence presentation

Reusable compact chips:

### RUNTIME
Authoritative physical/runtime state.

### VERIFIER
Feasibility evidence against constraints.

### WORKFLOW
Acceptance, freshness, revalidation and proposal lifecycle.

### AGENT
Grounded explanation/orchestration, not system-of-record.

Use restrained chips/tooltips. Do not create four loud colors.

---

# 29. Event timeline

### Code status
Trusted event stream already exists and is rendered.

Make it a stronger product artifact.

Columns/fields:

- time;
- source authority;
- event type;
- station/request;
- summary;
- status.

This is one of the clearest demonstrations that P-036 is not a free-form chatbot.

---

# 30. Four-policy comparison

### Code status
Already exists in Product/UI and is a high-value artifact.

Keep:

- Nearest Station;
- Least Loaded;
- Earliest Completion;
- P-036 Optimized.

Expose fairness/evidence flags compactly:

- same workload;
- same constraints;
- same acceptance semantics;
- same denominator;
- provenance such as `PURE_SYNTHETIC` where canonical.

Do not claim P-036 always wins.

Do not hide this comparison behind a deep debug route; it is useful in Operator/demo mode because it demonstrates the optimization work directly.

---

# 31. Demo controls

Demo controls are presentation/test controls, not Driver/Agent authority.

Place in a subtle `Demo` disclosure/menu.

Expose only actions actually supported by Product APIs.

Current high-value supported flow:
- reset;
- normal recommendation flow;
- fault scenario;
- reroute/fresh acceptance flow.

Do not add frontend-only:
- fake session start;
- fake time advance;
- fake charging completion;
- fake departure.

If a new control mutates runtime state, it must call Product/runtime authority and must be labeled as **Demo / Runtime control**, never Agent action.

---

# 32. Loading, empty, error and stale states

Every major surface must define all states.

## Conversation
- empty welcome;
- sending;
- recommendation running;
- response;
- clarification required;
- safe failure.

## Offers
- none;
- loading;
- verified;
- proven infeasible;
- unresolved;
- stale.

## ActionProposal
- none;
- revalidating;
- ready;
- stale/invalidated.

## Fault/reroute
- no incident;
- fault detected;
- disrupted;
- alternatives evaluating;
- fresh alternatives ready;
- fresh acceptance required.

## Operator
- no attention;
- loading;
- fault;
- stale data;
- backend unavailable.

Never leave previous valid artifacts looking current after reset/safe failure/state change.

---

# 33. Responsive behavior

### Desktop ≥ 1200px
Use the two-column Driver/Operator compositions.

### Tablet 768–1199px
Driver:
- conversation full width;
- verified options next;
- rail/details below.

Operator:
- Needs Attention first;
- Network Now second;
- detail/Copilot below.

### Mobile < 768px
- one column;
- sticky bottom chat composer where appropriate;
- Top-K stacked;
- evidence collapsible;
- no crushed horizontal tables;
- minimum 44px touch targets.

---

# 34. Accessibility

Required:

- native semantic controls where possible;
- visible keyboard focus;
- keyboard navigation for option selection;
- status/loading live regions where appropriate;
- semantic headings;
- status not encoded only by color;
- 44px minimum touch targets;
- reduced-motion support;
- accessible disclosure controls;
- do not add custom selects when native/existing primitives suffice.

---

# 35. Motion

Use motion only to communicate state.

Allowed:
- 150–250ms panel/disclosure transitions;
- short press feedback;
- subtle Top-K result entrance;
- workflow-rail state transitions;
- fault/attention notification entrance.

Avoid:
- decorative continuous animations;
- fake solver progress;
- fake charging progress;
- constantly animating numbers.

---

# 36. Suggested component map

Extract reusable components only when patterns repeat.

- `AppShell`
- `RoleNavigation`
- `ConversationPanel`
- `ChatMessage`
- `ChatComposer`
- `StructuredRequestDisclosure`
- `RecommendationLoading`
- `VerifiedOptionHero`
- `VerifiedOptionRow`
- `OptionComparison`
- `EvidenceDisclosure`
- `EvidenceRail`
- `AuthorityChip`
- `StatusBadge`
- `EconomicEvidence`
- `ActionProposalArtifact`
- `FaultNotice`
- `RerouteOptions`
- `AffectedSessionStrip`
- `NeedsAttention`
- `StationStatusRow`
- `RequestDetail`
- `OperationsTimeline`
- `OperatorCopilot`
- `PolicyComparison`
- `DemoControls`

Do not create a component zoo for one-off wrappers.

---

# 37. Existing capability → final UI mapping

| Existing capability | Driver | Operator |
|---|---|---|
| Natural-language grounding | Conversation | — |
| Network optimizer | Loading + Top-K + evidence | Request/evidence detail |
| Independent verifier | Evidence badge/disclosure | Timeline/detail |
| Top-K | Primary decision artifact | Request detail |
| Driver preference | “Ưu tiên của bạn” | Constraint detail |
| Economics | Cost/rank/provenance | Economic detail |
| Why/explanation | Conversation follow-up | Copilot |
| Acceptance | Explicit selection | Timeline |
| Latest-state revalidation | Decision rail | Timeline |
| ActionProposal | Distinct non-binding artifact | Request detail |
| Fault | Warning | Needs Attention |
| Disruption | Recovery rail | Incident detail |
| Reroute | Fresh alternatives | Request detail |
| Notifications | Banner/history | Needs Attention/events |
| Runtime station state | Affected session strip where available | Network Now |
| Remaining energy in fault session | Show when present | Show when present |
| Authority model | Evidence footer | Chips/timeline |
| `PROVEN_INFEASIBLE` / `UNRESOLVED` | non-selectable distinct states | diagnostics |
| Operator Copilot | — | read-only conversation |
| Four-policy comparison | — | high-value demo evidence |
| Full normal charging lifecycle | **not currently Product-exposed** | **not currently Product-exposed** |

---

# 38. Implementation order

## UI-0 — State correctness
Fix first:
- stale proposal leakage;
- accepted-station coherence;
- reset coherence;
- current request/source version invariants.

## UI-1 — Driver conversation + current decision
- free-text chat;
- conversation history;
- optional structured form;
- truthful loading;
- Top-K hierarchy.

## UI-2 — Evidence + economics
- solver status;
- highest proven stage;
- verifier;
- source version;
- economics rank/provenance/proof.

## UI-3 — Acceptance/revalidation/ActionProposal
- make each stage visible;
- preserve non-binding semantics.

## UI-4 — Fault recovery flagship flow
- fault;
- disrupted;
- alternatives;
- fresh acceptance;
- revalidation;
- new ActionProposal.

## UI-5 — Operator workspace
- Needs Attention;
- Network Now;
- affected work;
- authority timeline;
- request details.

## UI-6 — Operator Copilot
- real input/history;
- suggested questions;
- evidence refs;
- read-only.

## UI-7 — Four-policy evaluation evidence
- preserve existing comparison;
- expose fairness/provenance more clearly.

## UI-8 — Polish
- responsive;
- accessibility;
- typography;
- spacing;
- empty/loading/error/stale states;
- restrained motion;
- desktop/mobile visual verification.

---

# 39. Driver demo acceptance flow

A good live demo must be possible from the web using only capability actually exposed.

1. Open `/driver`.
2. Type a natural-language charging request.
3. See truthful loading.
4. Receive Agent response.
5. See Top-K verified options with trade-offs.
6. See cost/economic evidence.
7. Expand solver/verifier evidence.
8. Ask “Tại sao trạm này?”
9. Choose a verified option.
10. See latest-state revalidation.
11. See current non-binding ActionProposal.
12. Trigger supported fault demo.
13. See old option invalidated/stale.
14. See disruption notification.
15. See fresh verified reroute alternatives.
16. Fresh accept.
17. See revalidation/new ActionProposal.
18. Switch to `/operator` and inspect the same incident.

Do not include fake charging-progress steps until Product runtime wiring exists.

---

# 40. Operator demo acceptance flow

1. Open `/operator`.
2. Immediately understand Needs Attention.
3. Inspect Network Now.
4. Open affected request/session.
5. See remaining energy/deadline where canonical data exists.
6. See correlated RUNTIME/VERIFIER/WORKFLOW/AGENT events.
7. Ask Copilot why the disruption happened.
8. See evidence-grounded answer.
9. See verified alternatives.
10. Observe Driver fresh acceptance reflected in workflow state.
11. Review four-policy comparison/fairness evidence.
12. Confirm Copilot remains read-only.

---

# 41. Explicit anti-patterns

Do not ship:

- `SAFE_FAILURE` while stale ActionProposal remains current;
- stale accepted station after a new failed request;
- raw proposal IDs as primary content;
- generic four-KPI-card dashboard;
- chat-only interface hiding optimization evidence;
- giant technical enum wall;
- fake battery percentage;
- fake charging progress;
- fake “reservation confirmed” wording;
- “AI chose this” as feasibility authority;
- automatic reroute phrased as vehicle movement;
- invented utilization percent;
- invented tariff/profit/revenue;
- invented “balanced score”;
- decorative card color for every station;
- permanent debug JSON on primary surfaces;
- frontend-only runtime state that can disagree with backend;
- hiding `UNRESOLVED` as generic infeasible.

---

# 42. Frontend/Product acceptance criteria

The UI implementation is accepted when:

- Driver can use natural language directly.
- Structured form is optional, not the only input.
- Conversation history is visible.
- Top-K options are visually primary and comparable.
- Travel/start/completion/charger data already in payload is visible.
- Economics cost/rank/provenance is visible where available.
- Solver optimization status, verifier status and highest proven stage are inspectable.
- Why/follow-up uses current request context.
- Only `VERIFIED_FEASIBLE` options are selectable.
- Acceptance is visibly separate from revalidation.
- ActionProposal is clearly non-binding.
- Old proposal cannot remain current after failure/reset/state change.
- Fault/disruption/reroute/fresh acceptance are demonstrable.
- Driver sees remaining energy only where Product/runtime actually provides it.
- Operator sees Needs Attention as focal surface.
- Operator sees station/charger/site power truth.
- Operator can inspect affected runtime work.
- Operator Copilot has real input/history and remains read-only.
- Copilot evidence refs are visible.
- Authority provenance is visible but restrained.
- Four-policy comparison remains available with fairness/provenance context.
- `VERIFIED_FEASIBLE`, `PROVEN_INFEASIBLE` and `UNRESOLVED` remain distinct.
- No solver/verifier/economics/runtime semantics are changed for UI convenience.
- Desktop and mobile remain usable.
- targeted Product/frontend tests pass;
- frontend lint passes;
- frontend build passes.

---

# 43. Code-first implementation handoff for Codex

Use this as the implementation prompt after placing this spec in the repo.

```text
Implement the final P-036 Product UI according to P036_UI_FUNCTIONAL_SPEC_V2.md.

This spec has already been reconciled against the current code archive. Still treat current backend authority semantics as source of truth.

Before coding, inspect the directly relevant current files:
- frontend/app/driver/page.js
- frontend/app/operator/page.js
- frontend/app/operator/requests/[requestId]/page.js
- frontend/app/operator/stations/[stationId]/page.js
- frontend/app/operator/events/page.js
- frontend/lib/api.js
- frontend/lib/copy.js
- src/product/demo.py
- src/agents/m4/recommendation_flow.py
- src/agents/m4/conversation.py
- src/network_offers/coordinator.py
- src/runtime/models.py
- src/runtime/transitions.py
- tests/test_product/test_product_mvp.py
- docs/product/PRODUCT_MVP.md

Priority 0:
Fix Product/UI state coherence first. A new failed or clarification-required request must not leave an old accepted station or ActionProposal appearing current.

Driver:
- make free-text conversation the primary input;
- keep current structured form as optional assisted input;
- maintain local conversation history;
- preserve existing driver chat semantics;
- make Top-K offers the primary decision artifact;
- show existing travel/arrival/start/completion/charger data;
- expose optimization_status, verification_status, highest_proven_stage and source_version in compact evidence UI;
- expose economic cost/rank/provenance/proof/evidence fields already present;
- keep Why as a conversational follow-up;
- keep explicit acceptance;
- make latest-state revalidation a first-class workflow rail;
- render ActionProposal clearly as non-binding;
- make fault -> disrupted -> verified alternatives -> fresh acceptance a flagship sequence;
- expose remaining_energy_kwh/deadline only where the current Product snapshot provides it.

Operator:
- Needs Attention remains focal;
- elevate Network Now: station health, charger status, site load/capacity and current minute;
- expose affected runtime work including remaining energy/deadline when present;
- keep authority/event timeline prominent;
- replace the fixed Copilot question button with real read-only conversational input/history;
- display Copilot evidence refs;
- retain/improve four-policy comparison and fairness/provenance flags.

Do NOT:
- reduce solver budgets;
- change optimization objectives;
- weaken verifier semantics;
- change runtime authority;
- change economics truth;
- change acceptance/ActionProposal semantics;
- fabricate SoC, battery %, live charging progress, reservation, commit, movement, revenue/profit or a balanced score;
- build frontend-only normal charging lifecycle controls.

The runtime core has a fuller charging lifecycle than the Product demo currently exposes. If a requested screen needs normal admit/advance/complete/depart behavior, report the exact thin Product adapter gap rather than faking it.

Design:
- Driver spacious, decision-focused;
- Operator compact, operations-focused;
- one focal point per view;
- quiet borders/surface shifts;
- restrained semantic color;
- no generic KPI-card dashboard;
- chat is an entry point, not the whole product;
- use the Verified Decision Rail as a signature pattern;
- implement loading/empty/error/stale states;
- verify desktop and mobile;
- preserve Vietnamese UI.

Run:
- targeted Product tests;
- frontend lint;
- frontend build.

Do not run full benchmark.
Do not commit or push before reporting.

Report:
1. files changed;
2. Product state-coherence fix;
3. backend capabilities now visible on /driver;
4. backend capabilities now visible on /operator;
5. any capability still blocked by missing Product API/read-model data;
6. targeted tests/lint/build results.
```

---

# 44. Known audit limitation

The reviewed archive did not include the FastAPI route wrapper file previously expected at `src/api/routes/product.py`.

The capability conclusions in this spec are grounded in:

- `ProductDemoService`;
- current frontend calls;
- M4/network/runtime/economics code;
- Product tests;
- docs.

If route-wrapper behavior materially differs, update only the affected API-wiring details; do not change the product authority semantics above.

---

# 45. Final product principle

P-036 must visibly demonstrate that it is more than a chatbot.

The interface should make this chain obvious:

```text
Driver / Operator intent
        ↓
authoritative state
        ↓
network optimization
        ↓
independent verification
        ↓
transparent Top-K trade-offs
        ↓
economics evidence
        ↓
explicit human choice
        ↓
latest-state revalidation
        ↓
non-binding ActionProposal
        ↓
runtime fault/disruption recovery
        ↓
evidence-grounded Operator oversight
```

That is the product the existing code has earned the right to show.
