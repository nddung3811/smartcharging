# M5.3 Cost-Aware Solver Objective Contract — DRAFT

Status: `M5.3.1 DESIGN APPROVED / M5.3.2 IMPLEMENTED — PENDING TARGETED REVIEW`

Coding authority: `GRANTED BY PRODUCT OWNER ON 2026-08-21`

Date: 2026-08-20

Base: `developer1@570f721b2abf686cea48c27cfa97cbc52fbfd1f0`

Branch: `feature/m5-cost-aware-solver`

Parent contract:
[`M5_ECONOMIC_OPTIMIZATION_CONTRACT_DRAFT.md`](M5_ECONOMIC_OPTIMIZATION_CONTRACT_DRAFT.md)

## Repair boundary

Đây là design repair cho findings A/B của independent technical review. Không
có Python implementation authority. M5.3.2 vẫn chỉ là explicit opt-in M3.1
station optimization; legacy `optimize_station` và M3.2/M3.3/M4/E2E/Product
không thuộc implementation scope.

Objective product-level không đổi:

1. physical hard constraints, protected obligations và hard deadlines;
2. maximize served-request count;
3. minimize operator electricity procurement cost;
4. completion/waiting và objective stability đang có;
5. deterministic canonical tie-break.

Demand charge, revenue, driver price và profit-based objective vẫn ngoài scope.

Entry boundary không đổi so với approved design:

```python
optimize_station_cost_aware(
    request: CostAwareStationOptimizationInput,
    *,
    time_limit_seconds: float | None = None,
) -> CostAwareStationOptimizationResult
```

Input chứa canonical `StationOptimizationInput`, `TariffSchedule | None` và
explicit expected currency. Đây là additive M5 Python surface. Legacy
`optimize_station`, M3 public status/proof types và HTTP/Product contracts không
đổi.

## A. Exact rational/integer coefficient design

### Shared interval primitive

M5.1 và M5.3 chỉ share deterministic interval partition/coverage primitive:

```text
intersection([a, b), [c, d))
= [max(a, c), min(b, d)) when max(a, c) < min(b, d)
```

Primitive trả integer-minute overlap và exact `TariffWindow`; nó không tính
energy/cost và không thay operation order của stable M5.1 evaluator.

### Exact coefficient construction

Mỗi finite Decimal tariff price được chuyển losslessly từ sign/digits/exponent
sang exact rational `n / 10^d`; không đi qua float. Với canonical slot `i`:

```text
c_i = sum_w(overlap_minutes(i, w) * exact_price(w) / 60)
```

`c_i` là exact rational có đơn vị currency/kW. Không refine canonical grid,
không interpolation và không quantize tariff precision.

Cho một economic solve:

1. rút gọn từng `c_i` về numerator/denominator nguyên;
2. đặt `S = lcm(denominator(c_i))`, với `S > 0`;
3. tạo `K_i = S * c_i`, tất cả là signed integer;
4. đặt `g = gcd(abs(K_i))` trên mọi nonzero `K_i`;
5. nếu có nonzero coefficient, dùng `q_i = K_i / g` và
   `alpha = g / S > 0`;
6. nếu mọi `c_i == 0`, phát certificate `CONSTANT_ZERO_OBJECTIVE` và không cần
   GCD/artificial scale.

Với mọi feasible power vector `p`:

```text
C_exact(p) = sum_i(c_i * p_i)
           = alpha * sum_i(q_i * p_i)
```

Vì `alpha > 0`, positive scaling và common-GCD reduction giữ nguyên exact
`argmin`. Coefficient `q_i` được reuse cho mọi request/charger power variable
thuộc cùng slot.

### Double-backend admission

Current pinned environment đã được đối chiếu:

| Backend fact | Value |
|---|---:|
| CVXPY | `1.6.5` |
| HiGHS/highspy | `1.9.0` |
| `primal_feasibility_tolerance` | `1e-7` |
| `mip_feasibility_tolerance` | `1e-6` |
| `small_matrix_value` | `1e-9` |
| `large_matrix_value` | `1e15` |
| `infinite_cost` / `infinite_bound` | `1e20` |
| default `simplex_scale_strategy` | `1` |

Integer vector chỉ được đưa vào CVXPY/HiGHS khi `ObjectiveOrderCertificate`
chứng minh toàn bộ điều kiện sau trên actual model:

- `int(float(q_i)) == q_i` cho từng coefficient; hai `q_i` khác nhau không được
  map sang cùng binary64 value;
- không coefficient nào bị HiGHS small-value filtering hoặc vượt large-matrix /
  infinite-cost threshold của exact backend version/options đã record;
- mọi power-variable upper bound hữu hạn và actual variable count `m` đã biết;
- `A = sum_j(abs(q_j) * U_j)` hữu hạn, không overflow binary64 và không chạm
  backend infinite-cost/infinite-bound sentinel;
- `2 * m * u < 1`, với binary64 unit roundoff `u = 2^-53`, để dot-product bound
  tồn tại;
- coefficient ratio, row/objective scale, backend scaling factor và derived
  error bounds đều được record; nếu backend không expose/lock được scaling cần
  cho `B_freeze`, context không được admit;
- after CVXPY canonicalization, extracted HiGHS objective coefficients phải
  round-trip đúng expected `q_i`; certificate fail nếu adapter reorder mapping
  sai hoặc thay đổi bất kỳ coefficient;
- mọi effective scaled nonzero coefficient phải vẫn nằm ngoài backend
  small-value filter và dưới large-value threshold; conditioning proxy
  `kappa = max(abs(q_i)) / min_nonzero(abs(q_i))` được record và context bị
  reject nếu scaling/bounds không còn certified;
- backend không phát coefficient-drop, overflow, ill-conditioning hoặc model
  scaling warning làm certificate vô hiệu.

Không đặt một guessed precision/magnitude cap mới. Admission dùng exact backend
thresholds và analytic inequalities của actual model. Nếu bất kỳ check nào
không chứng minh được, không chạy economic objective.

## B. Objective-order certificate

`ObjectiveOrderCertificate` là immutable private evidence, bound với hash của:

- tariff currency/provenance và exact Decimal windows;
- canonical slots;
- post-service potential-power variable IDs và exact upper bounds;
- `c_i`, `S`, `K_i`, `g`, `q_i`, `alpha`;
- extracted post-CVXPY/HiGHS objective-vector mapping;
- CVXPY/HiGHS version và effective numerical/scaling options;
- actual variable count, magnitude envelope, conditioning metrics và bounds.

Certificate proves:

```text
for every p_a, p_b in the admitted post-service domain:
sign(C_exact(p_a) - C_exact(p_b))
= sign(Q(p_a) - Q(p_b))

where Q(p) = sum_i(q_i * p_i)
```

Proof follows from exact rational construction and `alpha > 0`; exact
integer-to-double round-trip prevents distinct coefficients from collapsing at
the model boundary. Binary64 dot-product/solver error is not called exact and
is handled separately by section E/F.

`cp.OPTIMAL`/HiGHS `kOptimal` with zero MIP gaps is necessary but not sufficient
for M5 `PROVEN_OPTIMAL`. The certificate, complete incumbent, physical verifier,
analytic reconciliation and later-stage publication guard are also mandatory.

## C. Unsafe-context fail-closed rule

Add M5-owned states/reasons:

```text
EconomicProofStatus
- NOT_RUN
- UNPROVEN
- PROVEN_OPTIMAL
- INVALID_INPUT
- UNSUPPORTED_ECONOMIC_CONTEXT
- RECONCILIATION_FAILED
```

`UNSUPPORTED_ECONOMIC_CONTEXT` applies when tariff is valid but exact/order-safe
solver representation cannot be certified, including:

- common scale/LCM or integer magnitude exceeds backend-safe representation;
- distinct integer coefficients fail exact binary64 round-trip;
- actual variable/magnitude envelope overflows backend limits;
- backend row scaling/feasibility semantics cannot yield `B_freeze`;
- coefficient/model conditioning invalidates a finite analytic certificate;
- required solver evidence/options are unavailable.

Fail-closed means no economic objective and no silent legacy fallback. It does
not mean physical infeasibility. No tariff is rounded, merged or quantized to
make an unsafe context pass.

## D. M5.1 arithmetic parity/reconciliation model

Ba arithmetic layers được phân biệt rõ:

| Layer | Semantics |
|---|---|
| Mathematical coefficient truth | Exact rational `c_i` từ integer overlap và exact Decimal tariff value |
| Solver representation | Exactly represented integer `q_i`, nhưng power, multiplication, summation và solve là binary64 approximate |
| Published economic truth | Stable M5.1 Decimal sequence với context precision/rounding hiện hành |

M5.1 giữ nguyên documented order cho mỗi contribution:

```text
energy = Decimal(str(power)) * Decimal(duration_minutes) / Decimal(60)
cost = energy * Decimal(price)
total = sequential Decimal sum of contributions
```

Không rewrite thành `power * ((duration / 60) * price)` và không claim hai
operation order là Decimal-identical.

Để reconcile, implementation converts every finite Decimal result and every
binary64 raw power (`as_integer_ratio`) thành exact rational for audit:

```text
C_math_norm = exact rational cost of normalized powers and tariff intervals
C_m5        = exact rational value represented by M5.1 final Decimal total
B_eval      = abs(C_math_norm - C_m5)
```

`B_eval` là exact, operand-derived arithmetic discrepancy for that allocation,
không phải empirical test delta hoặc fixed tolerance. Shared interval primitive
đảm bảo hai layer dùng cùng coverage/partition, không hứa cùng finite-precision
operation order.

## E. Derived numeric error-bound model

Không còn fixed absolute/relative currency tolerance. Mọi bound dùng actual
coefficient, variable, upper bound, backend option và normalization operand.

### `B_coeff`

```text
B_coeff = 0
```

cho admitted context vì mỗi reduced integer `q_i` round-trip exact qua binary64.
Nếu không chứng minh được zero, context là `UNSUPPORTED_ECONOMIC_CONTEXT`; không
cho phép nonzero coefficient-conversion tolerance.

### `B_dot`

Với `m` objective terms, `u = 2^-53`,
`gamma_2m = (2*m*u) / (1 - 2*m*u)` và
`A = sum_j(abs(q_j) * U_j)`:

```text
B_dot = gamma_2m * A
```

Đây là conservative binary64 multiply-and-accumulate bound trên actual bounded
dot product. Certificate phải xác nhận backend evaluation/presolve không dùng
một uncertified arithmetic path có error envelope lớn hơn; nếu có, thay `2*m`
bằng reviewed worst-case operation count hoặc reject. Nếu denominator không
positive hoặc bound không finite, reject.

### `B_ulp`

Với finite reported objective `z_float`:

```text
B_ulp = ulp(z_float) / 2
```

Nếu conversion/addition cần directed upper bound, dùng `nextafter(..., +inf)` và
record resulting exact binary64 rational; không dùng decimal guess.

### `B_freeze`

Freeze row nằm trong scaled objective units `Q`. Certificate phải record actual
HiGHS primal-feasibility tolerance `tau_p` và row scale `r > 0`. Raw-row
violation allowance:

```text
B_row = tau_p / r
B_freeze = B_row + B_dot + B_ulp_of_freeze_rhs
```

Nếu internal scaling factor `r` không được expose/certify, implementation phải
lock a reviewed no-scaling mode with `r = 1`; nếu backend/version không hỗ trợ
điều đó, context là unsupported. Zero MIP gap không thay `tau_p`.

### `B_norm`

Raw values phải đầy đủ. Với exact binary rational `p_raw_j`, published
six-decimal value interpreted exactly as M5.1 does, `p_norm_j`, và exact `c_j`:

```text
B_norm = sum_j(abs(p_raw_j - p_norm_j) * abs(c_j))
```

Đây là analytic per-incumbent normalization bound, không lấy maximum delta từ
test. Legacy `NORMALIZATION_DECIMALS = 6` không đổi.

### `B_eval`

`B_eval` được tính như section D bằng exact replay/audit của M5.1 operation order
trên actual normalized allocation. Nó account Decimal precision-28 rounding và
sequential sum without changing evaluator arithmetic.

### Separate certificate checks

Không cộng mọi bound thành một relative-net-cost tolerance. Positive/negative
contribution cancellation không làm denominator hoặc bound nhỏ giả tạo.

1. Solver report audit:
   `abs(Fraction(z_float) - Q_exact(p_raw)) <= B_dot + B_ulp`.
2. Normalization audit after converting `Q` by `alpha`:
   `abs(C_exact(p_raw) - C_math_norm) <= B_norm`.
3. M5.1 audit:
   `abs(C_math_norm - C_m5) == B_eval` by exact construction.
4. Freeze audit uses `B_freeze` in scaled `Q` units, never currency net-total
   relativity.

Any failed inequality is `RECONCILIATION_FAILED`; any bound that cannot be
constructed before economic solve is `UNSUPPORTED_ECONOMIC_CONTEXT`.

Economic proof stage keeps reviewed:

```text
mip_abs_gap = 0.0
mip_rel_gap = 0.0
```

Adapter phải xác nhận pinned backend chấp nhận và thực sự áp dụng cả hai option;
nếu không, context là `UNSUPPORTED_ECONOMIC_CONTEXT`.

Contract đồng thời nhấn mạnh:

```text
zero MIP gap != zero primal feasibility tolerance != exact Decimal arithmetic
```

`OPTIMAL_INACCURATE`, `USER_LIMIT` or incomplete evidence remains `UNPROVEN`.

## F. Cost-freeze design

Raw equality `cost_expression == float(proven_cost_optimum)` is prohibited.

After supported `OPTIMAL`, snapshot an immutable economic-stage incumbent with:

- all raw assignment/power/completion values and completeness bitmap;
- reported objective/status, primal/dual/gap metadata and solver options;
- exact `Q_exact(p_raw)` and rational `C_exact(p_raw)`;
- exact coefficient/order certificate and all section-E bounds;
- normalized assignments/slices, physical verifier result;
- M5.1 evaluation, `C_math_norm`, `C_m5`, `B_norm`, `B_eval`.

Only a complete, physically verified and reconciled snapshot becomes a
provisional economic proof.

Later objectives receive one-sided row:

```text
Q(p) <= U_freeze
```

where `U_freeze` is the directed-up binary64 representation of the smallest
certified upper bound containing the economic-stage exact raw `Q`, derived from
`z_float`, `B_dot` and `B_ulp`. `B_freeze` records the maximum additional raw-row
violation the backend may accept; it is not added as a business cost band.

Before publishing a later-stage plan, recompute exact rational and M5.1 costs.
It may replace the stored snapshot only when all are true:

```text
Q_exact(final_normalized) <= Q_exact(snapshot_normalized)
C_m5(final)               <= C_m5(snapshot)
freeze-row analytic audit passes
physical verifier passes
```

Thus a later objective never publishes an exact-rational or M5.1-more-expensive
allocation merely because HiGHS accepted freeze-row tolerance.

If later plan drifts above either snapshot cost, discard it and fall back to the
stored economic-stage snapshot. If that snapshot is complete, verified and
reconciled, return it with underlying M3 `FEASIBLE`/later-proof metadata and M5
`PROVEN_OPTIMAL`. If no publishable snapshot exists, return
`RECONCILIATION_FAILED`; never claim economic proof.

## G. Normalization treatment

The proof path is explicit:

```text
complete raw binary64 power vector
-> exact rational raw-power audit
-> unchanged round(..., 6) canonical normalization
-> ChargingSlice creation/drop of nonpositive normalized values
-> deterministic physical verifier
-> unchanged M5.1 Decimal evaluation
```

Private evidence retains every raw variable, including explicit raw zero. A
missing `.value` is not zero. `B_norm` includes variables rounded to zero and
all retained variables; it uses actual raw/normalized difference and exact
coefficient absolute value.

Normalization does not become exact and does not change legacy semantics. A
normalized economic snapshot that fails physical verification cannot support
economic proof or fallback.

## H. Coverage two-phase semantics

### Phase A — before any solver call

Validate only tariff/context facts independent of service optimization:

- `TariffWindow` syntax, finite Decimal price and positive interval;
- deterministic ordering and no overlap;
- enumerate all detectable gaps without assigning them zero/infinite cost;
- nonempty/consistent currency and valid provenance;
- numeric/rational conversion validity;
- preliminary LCM/magnitude/backend admissibility over known canonical slots
  where possible.

Invalid Phase-A input returns `INVALID_INPUT`; known backend-unsafety returns
`UNSUPPORTED_ECONOMIC_CONTEXT`. No M3 solver call occurs.

Current `TariffSchedule` không có declared coverage envelope, nên Phase A có
thể detect/inventory một gap nhưng không được tự suy diễn rằng gap đó liên quan
đến solve. Coverage validity của gap được quyết định ở Phase B trên frozen
post-service domain.

### Tariff-independent canonical stages

Build the unchanged M3.1 physical model, prove physical/protected/deadline
feasibility, then prove/freeze candidate service. No tariff gap creates a
physical constraint or changes these results.

### Phase B — after service proof, before economic objective

Derive a conservative post-service potential-power domain from the frozen model:
every canonical slot where any protected/existing power variable, or served
candidate power variable, is not structurally fixed to zero. The domain may
include mathematically unreachable slots; the contract does not promise minimum
tariff requests.

Require tariff coverage for every minute of every domain slot, then finalize
exact coefficients, actual variable bounds and order certificate. Missing
coverage returns economic `INVALID_INPUT / TARIFF_COVERAGE_GAP`; it does not
return M3 `INFEASIBLE` and does not silently run legacy economics.

No-candidate and candidate-proven-unserved cases still include protected-session
potential power, because cost precedes existing-completion objective.

## I. NOT_RUN correction

Legacy call:

```text
optimize_station(...)
```

returns only legacy M3 output. No wrapper exists in that call, so there is no
economic `NOT_RUN` state.

Only explicit wrapper invocation:

```text
optimize_station_cost_aware(...)
```

can return `NOT_RUN`, and only when a preceding canonical condition terminates
the path before economics, such as proven physical infeasibility or solver error
before the economic stage. Invalid tariff is `INVALID_INPUT`; unsafe exact
representation is `UNSUPPORTED_ECONOMIC_CONTEXT`; timeout/unproven service is
`UNPROVEN`.

## J. Incumbent-completeness semantics

Before any economic snapshot, freeze or proof, private checker requires:

- every model assignment variable needed for reconstruction has finite value;
- every power variable has finite explicit value, including zeros;
- every required completion variable has finite value;
- binary values satisfy existing integrality interpretation/tolerance;
- raw vector belongs to the exact model/certificate fingerprint;
- reported objective and required solver metadata are finite/present.

Any missing/NaN/infinite raw value makes incumbent incomplete. Economic code
must not call the legacy normalization behavior that substitutes missing power
with `0` to infer completeness.

No complete incumbent means no economic proof and no economic-stage fallback.
Return `UNPROVEN` for timeout/incomplete proof; if a supposedly completed result
reaches publication with incomplete evidence, return `RECONCILIATION_FAILED`.
Legacy M3 behavior remains unchanged.

## K. Updated timeout/proof state machine

### Proof conditions

Public `PROVEN_OPTIMAL` requires all nine conditions:

1. preceding physical/service stages have required canonical proof;
2. Phase-A/Phase-B economic validation passes;
3. `ObjectiveOrderCertificate` exists;
4. economic stage returns supported `cp.OPTIMAL`/HiGHS `kOptimal` with zero gaps;
5. provisional snapshot is complete and one-sided freeze is installed;
6. final or fallback canonical allocation passes deterministic verifier;
7. M5.1 post-solve evaluation succeeds;
8. every analytic audit in section E passes;
9. later-stage plan passes both exact-rational and exact M5.1 snapshot guards,
   or the verified economic snapshot is used as fallback.

### State transitions

```text
wrapper invoked
  -> INVALID_INPUT                  Phase A or Phase B input/coverage failure
  -> UNSUPPORTED_ECONOMIC_CONTEXT   no order/backend certificate
  -> NOT_RUN                        canonical infeasible/error before economics
  -> UNPROVEN                       service/economic proof timeout or incomplete
  -> provisional proof              economic OPTIMAL + complete certified snapshot
  -> PROVEN_OPTIMAL                 final/fallback verified and reconciled
  -> RECONCILIATION_FAILED          completed proof/publication audit mismatch
```

### Exact timeout/result table

| Situation | Canonical M3 result handling | M5 economic state |
|---|---|---|
| Timeout before a feasible canonical incumbent | Existing safe empty `TIME_LIMIT`/unresolved handling | `UNPROVEN` |
| Timeout with feasible service incumbent but service optimum unproven | Publish only if existing M3 verifier/guard permits; otherwise empty | `UNPROVEN`; economic stage not run |
| Served proof complete but Phase-B coverage/certificate fails | Preserve proven service evidence; no economic objective | `INVALID_INPUT` for coverage, otherwise `UNSUPPORTED_ECONOMIC_CONTEXT` |
| Timeout during economic stage with complete incumbent | May return verifier-permitted M3 `FEASIBLE` incumbent | `UNPROVEN`; incumbent is not economic fallback proof |
| Timeout during economic stage with incomplete incumbent | Do not normalize missing values into a plan | `UNPROVEN` |
| Economic proof complete; later objective times out with guarded final incumbent | Publish verified final if both snapshot guards pass | `PROVEN_OPTIMAL`; later M3 proof remains incomplete |
| Economic proof complete; later plan drifts above snapshot | Discard later plan; publish verified economic snapshot | `PROVEN_OPTIMAL` with explicit fallback evidence |
| Economic proof complete; later plan drifts and snapshot is not publishable | No false optimal publication | `RECONCILIATION_FAILED` |
| No complete raw incumbent at a required proof/publication point | No economic publication inferred from zero-filled normalization | `UNPROVEN`, or `RECONCILIATION_FAILED` after claimed completion |
| Canonical verifier failure | Underlying M3 `INVALID_RESULT`; no plan publication | Never `PROVEN_OPTIMAL`; reconciliation/proof failure recorded |
| M5.1 unavailable or analytic reconciliation fails | Preserve physical status separately | `RECONCILIATION_FAILED` |
| Proven canonical physical infeasibility before economics | Existing M3 `INFEASIBLE` | `NOT_RUN`; not economic infeasibility |
| Solver error before economic stage | Existing safe M3 error handling | `NOT_RUN` |

`TIME_LIMIT`/`UNRESOLVED` remains distinct from `INFEASIBLE` throughout.

## L. Adversarial test additions

M5.3.2 implementation plan must add at least:

1. Decimal prices `1.00000000000000002` versus `1.00000000000000001` never
   collapse into false `PROVEN_OPTIMAL`;
2. positive/negative tariff cancellation with near-zero net total;
3. maximum admitted Decimal precision and magnitude;
4. maximum declared station/horizon/power-variable scale;
5. exact rational/common-scale/integer/GCD compilation;
6. unsafe integer scaling fails `UNSUPPORTED_ECONOMIC_CONTEXT`;
7. M5.1 operation-order difference is derived/reconciled, not called exact;
8. candidate proven unserved before Phase-B coverage;
9. protected-session-only economic optimization;
10. occupied/structurally unavailable intervals in conservative power domain;
11. missing post-service coverage returns economic invalid input, not physical
    infeasibility;
12. `USER_LIMIT` with no complete incumbent;
13. economic-stage timeout with a complete feasible incumbent remains unproven;
14. later-stage cost drift within solver row tolerance is rejected by exact
    snapshot guard;
15. fallback to complete verified economic-stage snapshot;
16. forced objective-order certificate failure;
17. forced M5.1/analytic reconciliation failure;
18. all existing 26 M3.1 collected cases unchanged and passing;
19. all existing M5.1/M5.2 tests unchanged and passing.

Additional boundary tests must cover coefficient round-trip, backend
small/large thresholds, `2*m*u`, directed `nextafter`, row scale availability,
`B_dot/B_ulp/B_freeze/B_norm/B_eval`, all-zero objective and exact guard equality.

## M. Updated files

Design repair changes only:

- `docs/spec/M5_COST_AWARE_SOLVER_CONTRACT_DRAFT.md`;
- `docs/spec/M5_ECONOMIC_OPTIMIZATION_CONTRACT_DRAFT.md`.

Future implementation file proposal remains M5-owned models/compiler/wrapper,
private M3.1 economic path and focused tests. `time_grid.py`, M3.2, M3.3, M4,
E2E, Product and HTTP files remain out of scope.

## N. Remaining A blocker

Không còn unresolved design response cho finding A: distinct Decimal tariff
coefficients không đi qua float compilation; exact rational/common-scale integer
mapping, round-trip checks, order certificate and fail-closed semantics prevent
coefficient collapse from receiving `PROVEN_OPTIMAL`.

Targeted reviewer vẫn phải validate that the proposed certificate is sufficient
for the pinned CVXPY/HiGHS adapter before coding authority.

## O. Remaining B blocker

Không còn unresolved design response cho B1–B5:

- raw equality freeze được thay bằng certified one-sided row plus exact snapshot
  publication guards;
- fixed abs/rel tolerance bị xóa;
- M5.1 operation order giữ nguyên và được analytically reconciled;
- coverage chuyển thành two-phase validation;
- `NOT_RUN` chỉ tồn tại trên invoked M5 wrapper khi canonical predecessor ends.

Incumbent completeness, normalization, timeout và fallback cũng đã được thêm.
Implementation đã được Product Owner authorize ngày 2026-08-21. Targeted review
tiếp theo đánh giá implementation against this repaired contract; không mở rộng
M5.3.3/M5.3.4 hoặc public integration scope.

## P. Verification required for this design pass

- internal Markdown links/heading structure;
- stale fixed-tolerance/raw-equality terms absent except explicit prohibition;
- `git diff --check`;
- diff scope exactly two M5 design documents;
- existing M3.1 baseline remains unchanged.

## Q. Coding-authority readiness

Design repair is ready for targeted technical re-review, not implementation.
Only an explicit subsequent review verdict may grant M5.3.2 coding authority.

M5.3.2 DESIGN REPAIRED — READY FOR TARGETED TECHNICAL RE-REVIEW
