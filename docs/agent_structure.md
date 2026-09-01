# Bounded tool-calling agent

Agent production đi thẳng vào bounded planner, không có lớp phân loại/routing
ngữ nghĩa trung gian. LLM chỉ được tạo một `AgentDecision` có cấu trúc ở mỗi bước:

- `tool_call`: đề xuất một application capability trong allowlist;
- `clarification`: hỏi người dùng một câu làm rõ;
- `final_answer`: kết thúc lượt hội thoại;
- `out_of_scope`: từ chối bằng câu trả lời cố định do code sở hữu, không mang
  nội dung do model tự viết.

LLM không được đặt tên graph node, service method, identity runtime hoặc quyết
định business invariant. Mọi tool proposal đi qua `AgentToolPolicy`; service và
optimizer vẫn là nguồn sự thật của ownership, trạng thái, feasibility, công
suất, giá và kết quả mutation.

## Luồng cấp cao

```mermaid
flowchart TD
    START((START)) --> ENTRY{Trigger source}
    ENTRY -->|user| PLAN[Agent planner]
    ENTRY -->|trusted system event| CREATE_APPROVAL[Create approval]

    PLAN --> DECISION{Typed AgentDecision}
    DECISION -->|clarification / final_answer / out_of_scope| FINAL[Finalize]
    DECISION -->|tool_call| POLICY[Deterministic policy]
    POLICY -->|deny / malformed / repeated / over budget| SAFE[Safe stop]
    POLICY -->|allowed| TOOL{Application capability}

    TOOL --> READ[Read capability]
    TOOL --> CREATE[[Create request flow]]
    TOOL --> UPDATE[[Update request flow]]
    TOOL --> CANCEL[[Cancel request flow]]
    TOOL --> ASSIST[[Station assistance flow]]
    TOOL --> SELECT[Select trusted offer]
    TOOL --> SENSITIVE[Build sensitive action]

    READ --> OBSERVE[Trusted observation]
    CREATE -->|created| OPTIMIZE[Optimizer / verifier]
    UPDATE -->|updated| OPTIMIZE
    UPDATE -->|approval required| CREATE_APPROVAL
    CANCEL -->|approval required| CREATE_APPROVAL
    SENSITIVE --> CREATE_APPROVAL
    OPTIMIZE --> OBSERVE
    ASSIST --> OBSERVE
    SELECT --> END
    OBSERVE --> PLAN

    CREATE_APPROVAL --> HITL[[Approval interrupt flow]]
    HITL --> ACTION[Revalidate and execute]
    ACTION -->|compound turn| PLAN
    ACTION -->|complete| END
    CREATE -->|needs input| FINAL
    UPDATE -->|needs input| FINAL
    CANCEL -->|needs input| FINAL
    READ -->|needs input| FINAL
    FINAL --> END((END))
    SAFE --> END
```

Một yêu cầu nhiều mục tiêu được planner gọi capability tuần tự, đọc trusted
result sau mỗi lần, rồi chọn tool tiếp theo hoặc kết thúc.

## Policy và giới hạn vòng lặp

`AgentToolPolicy` thực thi trước mọi capability:

- tool phải thuộc allowlist đóng;
- arguments phải nằm đúng public schema của tool;
- tối đa 5 tool calls trong một user turn;
- cùng tool và cùng arguments không được chạy hai lần trong một turn;
- system event không được đi qua conversational tools;
- sensitive action phải có `action_type` rõ ràng.

Authenticated `user_id`, database session và browser location không có trong
schema mà LLM nhìn thấy. Các giá trị đó chỉ được inject tại runtime.

## Application capabilities

Planner chỉ nhìn thấy các capability cấp nghiệp vụ:

```text
list_user_vehicles
create_charging_request
update_charging_request
optimize_charging_request
view_charging_schedule
find_nearby_stations
get_station_realtime
get_directions
station_assistance
cancel_charging_request
request_sensitive_action
select_verified_offer
estimate_charging_cost
explain_verified_offer
compare_charging_strategies
get_live_session_status
get_charging_spend_summary
get_vehicle_range_estimate
```

Mutation capability vẫn là fixed subgraph. Ví dụ model chỉ được chọn
`create_charging_request`; nó không được chọn riêng các bước resolve ownership,
validate, create hay optimize.

## Follow-up và lifecycle

`agent_turn_key` phân biệt user turn mới với vòng lặp sau một tool result.
`agent_tool_steps` và `agent_tool_history` được reset ở đầu mỗi user turn.

- Follow-up tiếp tục cùng capability giữ draft, `missing_fields` và resource đã
  resolve.
- Mọi lượt mới không phải câu trả lời cho một clarification đang chờ đều gọi
  `reset_workflow_state()`, kể cả khi planner chọn lại cùng capability. Vì vậy
  dữ liệu SoC, deadline và ràng buộc trạm của yêu cầu đã hoàn tất không rò sang
  yêu cầu mới.
- Trong cùng một compound turn, planner có thể đổi capability mà vẫn dùng
  trusted observation vừa nhận.

Semantic fields như tên trạm, “trạm này”, sạc ngay, SoC, deadline hay N trạm gần
nhất được trích xuất bằng structured output theo schema của planner/capability.
Không có regex/keyword heuristic ghi đè intent hoặc tự suy diễn các giá trị này;
typed policy và domain validation là boundary deterministic.

`selected_station_id` chỉ biểu diễn trạm đang được chọn/highlight trên UI. Nó
không tự trở thành `preferred_station_id` của yêu cầu sạc. Chỉ khi người dùng
gọi tên/mã trạm hoặc nói rõ “trạm này”, capability mới tạo station constraint:

- `required`: truyền xuống M4 thành `allowed_station_ids`, giới hạn tập nghiệm
  của solver trước khi tối ưu;
- `preferred`: là sở thích xếp hạng và có thể có phương án thay thế.

Nếu trạm bắt buộc không khả thi, agent báo lỗi và không tự đổi sang trạm khác.

Các capability estimate/range/offer/session/spend chỉ đọc trusted domain data và
không tạo request, offer hay schedule. `select_verified_offer` chỉ chọn một offer
đã có trong trusted state để phát presentation `directions`; node kết thúc turn,
không accept và không chạy lại optimization.

## Approval flow

```mermaid
sequenceDiagram
    participant L as Agent LLM
    participant P as Policy / service
    participant G as Approval graph
    participant U as User

    L->>P: request_sensitive_action proposal
    P->>P: ownership + state + argument validation
    P->>G: approval_required + typed PendingAction
    G-->>U: interrupt(approval payload)
    U->>G: Command(resume=approve/reject)
    G->>P: revalidate authoritative state
    P-->>G: canonical ToolResult
    G-->>U: grounded action response
```

LLM không quyết định có cần approval hay không và không tự thực thi action sau
khi người dùng trả lời. `PendingAction` được Pydantic validate trước checkpoint;
resume payload chỉ nhận `approve` hoặc `reject`.

## Vị trí implementation

```text
src/agents/
├── planning.py          # planner execution and bounded context
├── policy.py            # AgentDecision, public tool schema, deterministic policy
├── graph.py             # top-level planner/policy/capability composition
├── state.py             # checkpoint-safe contracts, state and workflow reset
├── dialogue.py          # dialogue frame and bounded clarification
├── flows/               # fixed mutation and HITL subgraphs
├── nodes/               # domain capability implementations
└── tools/               # service-layer tool boundaries
```
