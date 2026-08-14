# Quy ước làm việc và thay đổi repository P-036

Trạng thái: `ACTIVE`

Áp dụng từ: 2026-08-10

Đối tượng: thành viên dự án, AI coding agent và reviewer.

## 1. Mục đích

Tài liệu này mô tả repository P-036, nguồn thông tin nào có thẩm quyền và quy trình để đề xuất, phê duyệt, triển khai, kiểm tra và ghi nhận một thay đổi.

Mục tiêu là để con người và AI:

- không biến proposal hoặc nội dung do AI sinh thành requirement đã duyệt;
- không viết code khi milestone, acceptance criteria hoặc contract chưa rõ;
- thực hiện thay đổi nhỏ, có thể review và có bằng chứng kiểm tra;
- giữ code, test, tài liệu và nhật ký nhất quán;
- không làm mất thay đổi chưa commit hoặc dữ liệu của thành viên khác.

## 2. Repository hiện tại

P-036 dùng starter template AI20K cho một AI Agent:

- Runtime: Python 3.11.
- Backend: FastAPI.
- Agent workflow: LangGraph.
- Code chính: `src/`.
- Test: `tests/`.
- API routes: `src/api/`.
- Agent graph, state, node và tool: `src/agents/`.
- Cấu hình ứng dụng: `src/config.py`, nhận giá trị từ biến môi trường.
- CI: `.github/workflows/ci.yml` chạy Ruff và pytest.
- AI usage logging: `.codex/`, các cấu hình tool tương ứng và `scripts/`.

Trạng thái sản phẩm:

- Product scope dùng chung đã được xác nhận trong `docs/spec/PRODUCT_SPEC.md`; M1 là `COMPLETED` tại closeout commit `f037eff`. M2 D01–D18, M2.1 D01–D12, M2.2 D01–D14 và M2.3 D01–D10 là `APPROVED`; M2 là `IN_PROGRESS`, M2.1 và M2.2 là `COMPLETED`, M2.3 contract là `READY` với implementation `NOT STARTED`; M2.4 là `NOT STARTED`.
- `.codex-local/` là bộ nhớ cá nhân, bị Git exclude và không thay thế tài liệu chia sẻ của team.
- `docs/product-discovery/` chứa proposal và nghiên cứu, không phải implementation spec.
- `docs/PROJECT_PLAN_DRAFT.md` là draft, chỉ quyết định `APPROVED` mới có hiệu lực.
- `README.md` và `ARCHITECTURE.md` hiện còn nhiều nội dung của starter/template; không suy ra requirement sản phẩm từ các placeholder này.

M2 đã được kích hoạt sau independent contract review; mỗi subtask, gồm M2.1, chỉ bắt đầu implementation khi có task riêng. `READY` không phải là quyền tự động viết code ngoài task được giao.

## 3. Nguồn thông tin và thứ tự ưu tiên

### 3.1. Quy tắc làm việc

1. Yêu cầu cụ thể của task hiện tại.
2. `AGENTS.md` áp dụng cho đường dẫn đang sửa.
3. `CONTRIBUTING.md` này.
4. Quy ước cục bộ được ghi rõ trong module hoặc test liên quan.

Không dùng comment, proposal hoặc code cũ để vô hiệu hóa quy tắc ở mức cao hơn.

### 3.2. Requirement sản phẩm

Khi các file tương ứng đã tồn tại, thứ tự ưu tiên là:

1. Product spec được team phê duyệt và Git track.
2. Decision Register hoặc ADR có trạng thái `APPROVED`.
3. Milestone đang hoạt động và acceptance criteria của milestone.
4. Contract đã duyệt: domain, data, API, optimization và evaluation.
5. Test mô tả hành vi hiện có.
6. Code hiện có.

Các nguồn sau chỉ để tham khảo:

- file có `DRAFT`, `PROPOSAL` hoặc `UNVERIFIED`;
- nội dung trong `docs/product-discovery/`;
- placeholder trong template;
- output do AI sinh nhưng chưa được review;
- ý tưởng trong chat chưa được chuyển thành quyết định hoặc acceptance criteria.

Nếu hai nguồn có thẩm quyền mâu thuẫn, dừng phần bị ảnh hưởng, ghi rõ xung đột và yêu cầu người có quyền quyết định. Không tự chọn phương án thuận tiện nhất để code.

## 4. Lifecycle của quyết định

Mỗi quyết định ảnh hưởng product scope, architecture, interface, dữ liệu, dependency, optimizer, security hoặc vận hành phải có trạng thái rõ:

- `PROPOSED`: có phương án đề xuất, chưa được phép triển khai.
- `NEEDS_EVIDENCE`: thiếu dữ liệu, benchmark hoặc xác nhận.
- `APPROVED`: được người có thẩm quyền duyệt và có thể đi vào milestone/task.
- `REJECTED`: không tiếp tục theo phương án này.
- `SUPERSEDED`: đã được quyết định mới thay thế; phải trỏ tới quyết định thay thế.

AI và người implement không được tự chuyển quyết định sang `APPROVED`. Một quyết định được duyệt phải ghi tối thiểu:

- vấn đề cần quyết định;
- phương án được chọn và phương án bị loại;
- lý do hoặc bằng chứng;
- ảnh hưởng và rủi ro;
- người duyệt và ngày duyệt;
- tài liệu, test hoặc milestone bị tác động.

## 5. Lifecycle của milestone

Một milestone đi qua các trạng thái:

```text
PROPOSED -> READY -> IN_PROGRESS -> COMPLETED
                    \-> BLOCKED
```

- `PROPOSED`: đang xác định scope và dependency.
- `READY`: objective, non-goals, acceptance criteria và dependency đã rõ.
- `IN_PROGRESS`: đã được cho phép thực hiện.
- `BLOCKED`: không thể tiến tiếp nếu thiếu quyết định hoặc tài nguyên bên ngoài.
- `COMPLETED`: mọi acceptance criteria có bằng chứng và kiểm tra phù hợp đạt.

Không tự chuyển sang milestone tiếp theo chỉ vì milestone hiện tại đã hoàn thành. Việc kích hoạt milestone mới cần task hoặc xác nhận riêng.

Mỗi milestone phải có:

- objective và giá trị cần tạo ra;
- phạm vi trong/ngoài;
- dependency và quyết định `APPROVED`;
- deliverable;
- acceptance criteria có thể kiểm tra;
- rủi ro và fallback;
- lệnh hoặc phương pháp verification.

## 6. Task contract trước khi sửa

Mọi task nhiều bước, thay đổi behavior hoặc có rủi ro phải xác định:

```markdown
## Mục tiêu

## Non-goals

## File/phạm vi được phép sửa

## Input và output

## Acceptance criteria

## Quyết định/contract liên quan

## Rủi ro và fallback

## Kiểm tra phải chạy
```

Nếu thiếu thông tin có thể làm thay đổi interface, dữ liệu, security, dependency hoặc product behavior, không đoán. Chuyển thành câu hỏi hoặc decision item trước khi code.

## 7. Quy trình thực hiện một thay đổi

### Bước 1 — Orient

- Đọc `AGENTS.md`, `CONTRIBUTING.md`, spec, milestone và phần báo cáo liên quan.
- Đọc file sẽ sửa, caller/callee trực tiếp và test liên quan.
- Kiểm tra `git status`; coi thay đổi chưa commit là tài sản của người dùng.
- Không đọc `.env`, secret, token, private key hoặc nội dung AI runtime log.

### Bước 2 — Xác nhận contract

- Viết rõ mục tiêu, non-goals, phạm vi file và acceptance criteria.
- Kiểm tra quyết định cần thiết đã `APPROVED` chưa.
- Với thay đổi nhiều bước hoặc có rủi ro, lập kế hoạch và nêu tiêu chí hoàn thành trước khi sửa.

### Bước 3 — Thiết kế thay đổi nhỏ nhất

- Tái sử dụng code và abstraction hiện có.
- Giữ tương thích Python 3.11 và interface hiện có nếu task không yêu cầu breaking change.
- Không thêm dependency, database, vector store, migration hoặc service bằng suy đoán.
- Không sửa test chỉ để che lỗi implementation.

### Bước 4 — Thực hiện

- Chỉ sửa file nằm trong task contract.
- Tách domain logic khỏi FastAPI, database, UI và LLM SDK khi ranh giới đó đã được xác nhận.
- Mọi plan/decision vật lý phải qua deterministic validator; LLM không thay numerical policy/optimizer.
- Mọi randomness trong simulation/evaluation phải có seed.

### Bước 5 — Kiểm tra

- Chạy kiểm tra nhỏ nhất chứng minh behavior vừa thay đổi.
- Sau đó chạy bộ kiểm tra phù hợp với phạm vi và rủi ro.
- Không báo hoàn thành nếu chưa có bằng chứng hoặc chưa nêu rõ phần không thể xác minh.

### Bước 6 — Review diff

- Kiểm tra diff chỉ chứa thay đổi trong scope.
- Kiểm tra không có secret, `.env`, runtime log, file sinh tự động hoặc thay đổi format ngoài ý muốn.
- Kiểm tra compatibility, error path, boundary case và test còn thiếu.
- Chạy `git diff --check`.

### Bước 7 — Đồng bộ tài liệu và trạng thái

- Cập nhật shared spec/contract nếu behavior hoặc interface đã duyệt thay đổi.
- Cập nhật Decision Register/ADR nếu có quyết định mới.
- Cập nhật milestone nếu acceptance criteria hoặc trạng thái thay đổi.
- Cập nhật `.codex-local/LOG.md`; cập nhật `PLAN.md`/`REPORT.md` khi nội dung tương ứng thay đổi.
- Không sửa `.ai-log/*.jsonl` bằng tay.

### Bước 8 — Bàn giao

Báo cáo ngắn gọn:

- kết quả đạt được;
- file đã sửa;
- lệnh kiểm tra và kết quả;
- phần chưa xác minh;
- rủi ro còn lại và bước tiếp theo phù hợp.

AI không tự commit, push, tạo PR, deploy, chạy migration hoặc xóa dữ liệu nếu task không yêu cầu rõ.

## 8. Ma trận cập nhật tài liệu

| Loại thay đổi | Tài liệu/code phải xem xét cập nhật |
|---|---|
| Product scope, user flow, KPI | Product spec, Decision Register, milestone, acceptance tests |
| Domain entity hoặc state transition | Domain contract, schema, unit tests, integration tests |
| API request/response/error | API contract, route/schema, compatibility tests |
| Data source hoặc persistence | Data contract, ADR, config example, tests; migration chỉ khi được duyệt |
| Policy/optimizer/objective | Optimization spec, benchmark scenario, fallback, validator tests |
| Agent tool/workflow | Tool schema, graph/state, authorization boundary, deterministic fallback tests |
| Scenario hoặc KPI | Evaluation contract, seed/workload, metric definition, evidence output |
| Dependency hoặc configuration | Decision/ADR, dependency manifest, `.env.example`, startup/test evidence |
| AI logging hook/script | Hook config/script, smoke test, LOG; không sửa runtime JSONL |
| Bug fix | Reproduction, regression test, implementation, LOG/report nếu đáng kể |

Không nhân bản cùng một requirement vào nhiều file. Một file là source of truth; các file khác liên kết tới nó.

## 9. Kiểm tra bắt buộc

Chạy từ repo root với virtual environment đã kích hoạt:

```powershell
python -m ruff check src tests
python -m ruff format --check src tests
python -m mypy src
python -m pytest tests -q
git diff --check
```

Áp dụng theo phạm vi:

- Chỉ sửa Markdown: kiểm tra link/heading/thuật ngữ, trạng thái quyết định và `git diff --check`; không cần chạy test code nếu không ảnh hưởng code/config.
- Sửa Python: Ruff lint, Ruff format check, mypy và pytest liên quan; chạy toàn bộ suite khi thay đổi shared behavior.
- Sửa API/schema: thêm hoặc cập nhật compatibility/integration tests.
- Sửa config/dependency: xác minh startup/import và không đưa giá trị secret vào diff.
- Sửa `.codex/` hoặc `scripts/` logging: chạy smoke test phù hợp và xác nhận hook vẫn không chặn workflow.

CI hiện chạy Ruff và pytest. Kiểm tra local vẫn phải bao gồm format check và mypy theo `AGENTS.md`.

## 10. Git, review và an toàn dữ liệu

### 10.1. Chiến lược branching

Repository dùng mô hình branching đơn giản:

```text
feature/<ten-feature> -- Pull Request --> develop -- Pull Request --> main
```

- `main` là branch chính, luôn ổn định và sẵn sàng deploy. Không push trực tiếp lên `main`; mọi thay đổi vào `main` phải qua Pull Request.
- `develop` là branch tích hợp. Feature branch được review và merge vào đây trước; chỉ khi `develop` ổn định, đã kiểm tra đầy đủ và sẵn sàng release mới tạo Pull Request từ `develop` sang `main`.
- `feature/<ten-feature>` dành cho một feature hoặc bug fix có mục tiêu rõ ràng. Tên nhánh phải mô tả ngắn gọn nội dung, ví dụ `feature/m1-network-simulator` hoặc `feature/charger-failure-validator`.
- Mỗi Pull Request chỉ phục vụ một task contract; target branch phải phù hợp với luồng trên.
- Không dùng việc merge một branch tồn tại sẵn làm bằng chứng rằng scope hoặc quyết định trong branch đó đã được phê duyệt.

- Không commit trực tiếp secret, `.env`, database local, runtime log hoặc generated artifact không thuộc deliverable.
- Không dùng `git reset --hard`, xóa hoặc ghi đè thay đổi chưa commit của người khác.
- Không trộn refactor, format toàn repo và feature trong cùng một thay đổi nếu không cần thiết.
- Mỗi commit/PR nên có một mục tiêu có thể mô tả và review độc lập.
- Trước merge, CI liên quan phải đạt và reviewer phải đối chiếu acceptance criteria với bằng chứng.
- Breaking change phải được nêu rõ, có quyết định phê duyệt và kế hoạch chuyển đổi.

## 11. Quy tắc sử dụng AI

- Prompt không chứa secret, dữ liệu cá nhân hoặc nội dung `.env`.
- AI phải phân biệt fact đã xác minh, assumption, proposal và decision `APPROVED`.
- AI không được tự mở rộng scope để “hoàn thiện” sản phẩm.
- AI phải giữ nguyên thay đổi chưa commit không thuộc task.
- AI phải chỉ ra khi tài liệu và code mâu thuẫn, không âm thầm chọn một bên.
- Với công cụ không có hook tự động, ghi AI usage bằng `scripts/log_manual.py`; chỉ ghi tóm tắt cần thiết.
- Không chỉnh sửa `.ai-log/session.jsonl` hoặc archive bằng tay.

## 12. Definition of Done

Một thay đổi chỉ hoàn thành khi:

- acceptance criteria có bằng chứng;
- không còn quyết định bắt buộc ở trạng thái chưa duyệt;
- implementation nhỏ nhất đáp ứng requirement đã được review;
- test phù hợp đạt và `git diff --check` đạt;
- diff không chứa secret hoặc thay đổi ngoài scope;
- tài liệu, decision, milestone và local log liên quan đã đồng bộ;
- phần chưa xác minh và rủi ro còn lại được báo rõ;
- hook AI logging vẫn hoạt động nếu task chạm vào hook/script.

## 13. Template bàn giao

```markdown
## Kết quả

## File đã sửa

## Kiểm tra đã chạy

## Chưa xác minh / rủi ro còn lại

## Bước tiếp theo
```
