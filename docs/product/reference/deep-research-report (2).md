# Chiến lược Dataset và Scenario Data Pipeline triển khai được cho P-036 tại VinUniversity

## Tóm tắt điều hành

P-036 nên được xây dựng như một **hệ thống dữ liệu hợp thành theo từng biến**, không phải một hệ thống “phụ thuộc vào một dataset EV”. Đó cũng là hướng đúng với yêu cầu kiến trúc của đồ án: simulator, deterministic baselines, multi-station optimization, rolling re-optimization, physical/runtime state, fault/recovery, rerouting, verified offers, latest-state revalidation, bounded Agent, notification và UI sau này đều cần các lớp dữ liệu khác nhau. fileciteturn0file0

Kết luận nghiên cứu là:

| Thành phần P-036 | Quyết định cuối cùng | Nhãn |
|---|---|---|
| Vehicle catalog | **VinFast official sources** | **REAL** |
| Battery capacity | VinFast official; chỉ đánh dấu `usable` khi hãng nói rõ | **REAL** |
| Vehicle max AC/DC charging power | VinFast FAQ/spec chính thức; `UNKNOWN` nếu không công bố | **REAL** |
| Connector MVP | Type 2 AC + CCS2 DC từ hệ sinh thái sạc VinFast/V-Green | **REAL / DERIVED** |
| Charger catalog | AC 11; DC 30/60/150/300 kW từ nguồn chính thức VinFast/V-Green | **REAL** |
| Campus/workplace charging behavior | **ACN-Data Caltech là nguồn hiệu chỉnh chính; JPL là sensitivity/workplace source** | **CALIBRATED_SYNTHETIC** khi sinh scenario |
| Workplace validation | **NREL Workplace Charging Data** | **CALIBRATE / VALIDATE** |
| Arrival | empirical resampling từ `connectionTime`, không mặc định Gaussian/Poisson | **CALIBRATED_SYNTHETIC** |
| Departure/dwell | `disconnectTime`, `disconnectTime - connectionTime` | **DERIVED** |
| Energy demand | ưu tiên ACN `kWhRequested` | **CALIBRATED_SYNTHETIC** khi resample |
| Delivered energy | ACN `kWhDelivered` hoặc tích phân simulator | **REAL / DERIVED** |
| User deadline | `requestedDeparture`/`minutesAvailable` khi có | **CALIBRATED_SYNTHETIC** khi resample |
| Physical occupancy | `[connectionTime, disconnectTime)` | **DERIVED** |
| `doneCharging` | `doneChargingTime`; **không** dùng làm departure | **REAL / DERIVED** |
| Site power cap | VinUni internal nếu có; nếu không, separate synthetic grid budget | **CALIBRATED_SYNTHETIC / DATA GAP** |
| Station location | OSM coordinates; có thể cross-check với operator map | **REAL** |
| Driver origin | không có nguồn VinUni phù hợp | **PURE_SYNTHETIC** |
| Travel time | OSM + self-hosted OSRM `Table` | **DERIVED** |
| Queue | sinh từ arrivals + finite ports + dwell/service | **CALIBRATED_SYNTHETIC** |
| User station preference | scenario-controlled; không gọi là market behavior | **PURE_SYNTHETIC** |
| Fault event timing | hiện không có event-level dataset đủ phù hợp để ước lượng hazard đáng tin cậy | **PURE_SYNTHETIC** |
| Fault categories/reliability envelope | peer-reviewed reliability studies + CEC reliability framework | **CALIBRATED_SYNTHETIC** |
| Recovery duration | sensitivity/deterministic fixture; chỉ một phần có thể calibrate | **CALIBRATED_SYNTHETIC / PURE_SYNTHETIC** |
| Remaining energy | `max(required - delivered, 0)` | **DERIVED** |
| Reroute event | composition của fault + remaining energy + route + station state + deadline | **CALIBRATED/PURE SYNTHETIC** |
| Agent evaluation corpus | curated bilingual, expected structured outcome | **PURE_SYNTHETIC** |

### Quyết định dataset, không để mở

**USE DIRECTLY:** thông số VinFast; danh mục công suất/connector VinFast/V-Green; raw charging events ACN để preprocessing; OSM geometry. VinFast công bố Type 2 cho AC và CCS2 cho DC trong hệ thống sạc của mình. citeturn4search0turn4search2

**CALIBRATE:** ACN Caltech cho campus behavior; ACN JPL cho workplace sensitivity; NREL Workplace Charging Data để kiểm tra transferability; ElaadNL chỉ dùng cross-check hình dạng arrival/connection/energy ở workplace/public, không thay ACN làm dataset chính. ACN chính thức chứa `connectionTime`, `disconnectTime`, `doneChargingTime`, `kWhDelivered`, `stationID`, time series và — khi người dùng nhập — `kWhRequested`, `minutesAvailable`, `requestedDeparture`. citeturn18view0

**DERIVE:** dwell, occupancy, utilization, time-to-done, remaining energy và OSM→OSRM travel matrix.

**REJECT AS CORE:** Palo Alto/NYC public urban data vì provenance tốt nhưng thiếu user-request semantics cần cho deadline/energy request; highway/DCFC-only datasets vì không giống campus/workplace; Kaggle mirrors; dataset mô phỏng được quảng bá như real data; và mọi cách suy `required_energy = battery_capacity`.

**SYNTHETIC BY DESIGN:** station preference, hard/preferred/any semantics, driver origins, fault injection schedule khi thiếu event-level reliability data, reroute sequences, Agent corpus và deterministic demo event sequences.

Đối với VinUni, kết quả tìm kiếm công khai hiện **không phải “không có hạ tầng”**. VinUni công khai rằng có trạm sạc EV trong campus, bao gồm quyền truy cập sạc miễn phí cho faculty/staff, và còn có smart-charging/green-charging testbed tích hợp renewable/BESS/digital twin. Tuy nhiên, trong tìm kiếm công khai có mục tiêu đến ngày **19/08/2026**, tôi không tìm thấy public machine-readable session log, charger-level fault history, exact port inventory hay site power cap của các trạm đó. Vì vậy trạng thái đúng là **PUBLIC INFRASTRUCTURE EVIDENCE FOUND + PUBLIC OPERATIONAL DATA NOT FOUND + INSTITUTIONAL DATA MAY REQUIRE REQUEST**, chứ không phải “VinUni không có data”. citeturn13search0turn13search3turn13search8

Đây là kiến trúc nguồn dữ liệu đề xuất:

```mermaid
flowchart LR
    A[VinFast official specs<br/>REAL] --> H[Normalized P-036 data layer]
    B[VinFast / V-Green chargers<br/>REAL] --> H
    C[ACN Caltech + JPL<br/>REAL sessions] --> D[Empirical joint templates]
    D --> H
    E[OSM locations<br/>REAL] --> F[OSRM routing]
    F --> H
    G[Reliability literature<br/>REAL evidence] --> I[Calibrated fault envelope]
    I --> H
    J[Product semantics<br/>PURE SYNTHETIC] --> H
    H --> K[Scenario Generator]
    K --> L[Simulator]
    K --> M[Baselines / Optimizer]
    K --> N[Fault / Reroute]
    K --> O[Agent Eval]
    K --> P[Demo fixtures]
```

## Yêu cầu dữ liệu và chiến lược nguồn

### Data requirements của P-036

Dataset adapter cuối cùng không nên phản ánh schema của ACN hay bất kỳ nguồn nào. Nó nên phản ánh **domain model P-036**, sau đó các source adapter map vào schema đó.

| Nhóm | Variables P-036 tối thiểu | Ý nghĩa |
|---|---|---|
| Vehicle | `vehicle_model`, `variant`, `battery_capacity_kwh`, `max_ac_charge_power_kw`, `max_dc_charge_power_kw`, `connector_types` | physical compatibility/bounds |
| Request | `arrival_minute`, `required_energy_kwh`, `expected_departure`, `deadline_minute`, preference | service request |
| Session | connection, charge start/end, disconnect, delivered energy | physical timeline |
| Charger | charger ID, rated power, connector, status | resource |
| Station | station ID, ports, coordinates, site power cap | shared resource |
| Geography | origin, station coordinate, route time | rerouting/selection |
| Runtime | WAITING, CONNECTED_CHARGING, CONNECTED_COMPLETE, BLOCKED_BY_FAULT | physical/service state |
| Reliability | fault begin, type, affected resource, recovery time | disruption |
| Optimization | station/charger assignment, completion estimate, result status | plan |
| Offer | offer snapshot/version, verification time, validity | bounded Agent/UI |
| Rerouting | interrupted session, remaining energy, alternatives | resilience |
| Evaluation | objective metrics + event trace | benchmark/report |
| Agent | prompt, language, state fixture, expected structured outcome | evaluation, not training |

Một nguyên tắc schema quan trọng là **không có một field `departure` duy nhất**. ACN định nghĩa rõ `disconnectTime` là lúc xe rút kết nối, còn `doneChargingTime` là thời điểm cuối cùng có dòng điện khác zero. Hai khái niệm này khác nhau về mặt dữ liệu. citeturn18view0

Tương tự, **không có một field “charging power” duy nhất**. P-036 cần ít nhất:

\[
P_{\text{actual}}(t)
\le
\min\left(
P_{\text{vehicle max}},
P_{\text{charger rated}},
P_{\text{allocated by site}}
\right)
\]

và có thể thấp hơn nữa do charging curve/SOC/thermal limits mà MVP chưa cần mô hình chi tiết. Do đó motor power của xe tuyệt đối không được dùng thay `max_charge_power_kw`.

### Ý nghĩa chính xác của bốn nhãn provenance

| Label | Tiêu chuẩn sử dụng |
|---|---|
| **REAL** | giá trị/event xuất hiện trực tiếp trong source thật |
| **DERIVED** | phép biến đổi deterministic và audit được từ REAL |
| **CALIBRATED_SYNTHETIC** | simulator sinh event mới nhưng parameters/templates lấy từ empirical data/literature |
| **PURE_SYNTHETIC** | product/stress assumption không có empirical distribution đủ mạnh |

Một field có thể thay đổi nhãn theo tầng. Ví dụ, `connectionTime` của ACN là **REAL**, `arrival_minute = local_minute(connectionTime)` là **DERIVED**, nhưng `arrival_minute` của một benchmark mới được bootstrap từ empirical distribution là **CALIBRATED_SYNTHETIC**.

### Nguồn tìm kiếm và truy vấn nên lưu vào research manifest

Cơ sở dữ liệu/source hierarchy nên gồm VinFast/V-Green official sites, VinUni official pages, ACN/Caltech, DOE/NREL/NLR/OEDI/OSTI, ElaadNL, CEC, OpenStreetMap Foundation, Project OSRM, Google Scholar/Crossref cho papers, sau đó mới tới secondary aggregators.

Các query reproducible đáng lưu gồm:

```text
site:vinfastauto.com/vn_vi "công suất sạc" "VF 6"
site:vinfastauto.com/vn_vi "VF 7" "110 kW"
site:vinfastauto.com/vn_vi "trạm sạc" "CCS2"
site:vgreen.net "trạm sạc ô tô điện"

site:vinuni.edu.vn "charging station"
site:vinuni.edu.vn "trạm sạc xe điện"
site:sustainability.vinuni.edu.vn "Sạc Thông minh"

"EV charging dataset" campus connection disconnect requested departure
"workplace EV charging dataset" kWh requested departure
site:data.nrel.gov workplace EV charging
site:osti.gov EV charging dataset workplace
site:ev.caltech.edu ACN Data

EV charger reliability failure downtime peer reviewed
site:energy.ca.gov EV charger uptime reliability

OpenStreetMap charging_station Vietnam
OSRM table service duration matrix
```

Các keyword tiếng Việt hữu ích: **“phiên sạc xe điện”, “thời gian cắm sạc”, “thời gian rời trạm”, “nhu cầu điện năng phiên sạc”, “công suất trụ sạc”, “độ tin cậy trạm sạc”, “thời gian ngừng hoạt động trụ sạc”, “phục hồi trạm sạc”, “giới hạn công suất trạm”, “hạ tầng sạc xe điện khuôn viên trường”**.

### Năm nhóm nguồn lõi nên trích dẫn trong báo cáo đồ án

| Nguồn | Vai trò | URL chính xác |
|---|---|---|
| VinFast official FAQ/specs | vehicle physical catalog | `https://vinfastauto.com/vn_vi/cau-hoi-thuong-gap/cau-hoi-xe-o-to` citeturn20search3 |
| VinFast/V-Green charging infrastructure | charger/connector catalog | `https://vinfastauto.com/vn_vi/tram-sac-dien-vinfast` citeturn4search0 |
| Caltech ACN-Data | core session calibration | `https://ev.caltech.edu/dataset.html` citeturn18view0 |
| NREL/NLR Workplace Charging Data | workplace validation | `https://data.nrel.gov/submissions/182` citeturn14search0 |
| OSM + OSRM | reproducible geography/routing | `https://osmfoundation.org/wiki/Licence/Licence_and_Legal_FAQ`, `https://github.com/Project-OSRM/osrm-backend` citeturn18view3turn19search0 |
| CEC charger reliability standards | reliability benchmark context | `https://www.energy.ca.gov/programs-and-topics/programs/clean-transportation-program/ev-charger-data-and-reliability-1` citeturn17search0 |

## Danh mục xe, hạ tầng và dữ liệu phiên sạc

### VinFast vehicle catalog đề xuất

Cột `battery` dưới đây chỉ gọi là **published capacity** trừ khi official page ghi rõ “usable/khả dụng”. Thông báo giá pin chính thức ngày 12/01/2026 liệt kê VF 3 18,64 kWh; VF5/Herio 37,23; VF6 59,60; VF7 Eco 59,60; VF7 Plus 75,30; VF8 87,70; VF9 123,00; VF e34/Nerio Green 41,90 kWh. Không nên tự gán các giá trị này là `total` hoặc `usable` nếu source cụ thể không nói rõ. citeturn0search5

| Model / variant snapshot | Published battery kWh | Explicit usable? | Max AC kW | Max DC kW | Fast-charge official | Official range | P-036 status |
|---|---:|---|---:|---:|---|---|---|
| VF 3 | 18.64 | Không xác nhận từ source capacity đang dùng | **UNKNOWN** | 24 | 10→70%, ~36 min | 215 km NEDC | include; AC max UNKNOWN |
| VF 5 | 37.23 | **Có**, product page công bố usable | 6.6 | 50 | 10→70%, ~33 min | 326.4 km NEDC | include |
| VF 6 Eco | 59.60 | Không khẳng định | 7.2 | 100 | 10→70%, ~25 min | official historical snapshot 399 km WLTP | include |
| VF 6 Plus | 59.60 | Không khẳng định | 7.2 | 100 | 10→70%, ~25 min | official historical snapshot 381 km WLTP | include |
| VF 7 Eco | 59.60 | Không khẳng định | 7.2 | 110 | 10→70%, 25 min | 375 km WLTP trong source snapshot | include |
| VF 7 Plus FWD | 75.30 | Không khẳng định | 7.2 | 110 | 10→70%, 31 min | 431 km WLTP trong source snapshot | include |
| VF 7 Plus AWD | 75.30 | Không khẳng định | 7.2 | 110 | 10→70%, 37 min | variant-specific source cần giữ | include |
| VF 8 | 87.70 | Không khẳng định từ notice | 6.6 1-phase / 11 3-phase | 149 | 10→70%, ~31 min | current FAQ công bố range theo variant/test cycle | include |
| VF 9 | 123.00 | Không khẳng định | 6.6 1-phase / 11 3-phase | **UNKNOWN** trên current FAQ | 10→70%, ~35 min | 626 Eco / 602 Plus km WLTP | include, nhưng không dùng DC max assumption |
| Nerio Green | 41.90 | Product page ghi usable 41.9 | 6.6 | 60 | FAQ ~25 min; product page ~27 min | 318.6 km NEDC | include with conflict flag |
| Herio Green | 37.23 | source-specific | 6.6 | 50 | 10→70%, ~33 min | ~326 km NEDC | optional fleet variant |
| Limo Green | 60.13 | product page ghi usable | 6.9 | 80 | official pages có 25 vs 30 min | source snapshot riêng | optional fleet scenario |
| Minio Green upgraded | 18.5 | không khẳng định total/usable | 3.3 | **UNKNOWN exact** | hơn 30 min 10→70% trong upgrade notice | 210 km NEDC | không dùng DC max cho optimization |

VF3 24 kW DC/36 phút được VinFast công bố trực tiếp. citeturn20search3 VF5 công bố 6,6 kW AC và 50 kW DC, 33 phút 10–70%. citeturn20search4 VF6 công bố 7,2/100 kW và khoảng 25 phút. citeturn20search0 VF7 công bố 7,2/110 kW cùng thời gian khác nhau theo variant. citeturn20search2 VF8 FAQ công bố 6,6 kW một pha, 11 kW ba pha và 149 kW DC. citeturn1search0turn20search1 VF9 hiện không cung cấp một con số DC max đủ rõ để dùng như empirical parameter, nên phải để `UNKNOWN` thay vì suy ngược từ 10–70% time. citeturn1search1

Nerio Green là ví dụ rất tốt cho provenance/versioning: product page công bố usable battery 41,9 kWh, 60 kW DC và 27 phút, trong khi FAQ chính thức cho thời gian khoảng 25 phút. Không lấy trung bình 26 phút; lưu **hai source observations** và một `conflict_flag`. citeturn1search4turn1search5 Limo Green cũng có khác biệt 25/30 phút giữa các official snapshots, nên áp dụng cùng rule. citeturn6search0turn6search3

Schema nên là:

```text
vehicle_model
variant
generation = UNKNOWN unless explicit
model_year = UNKNOWN unless explicit
source_date
battery_capacity_published_kwh
battery_total_capacity_kwh = NULL unless explicit
usable_battery_capacity_kwh = NULL unless explicit
max_ac_charge_power_kw
max_dc_charge_power_kw
connector_types
fast_charge_soc_from
fast_charge_soc_to
fast_charge_duration_min
official_range_km
range_test_cycle
source_url
source_type = REAL
source_observation_id
notes
```

`EVRequest.max_charge_power_kw` không nên copy một con số duy nhất khi request có thể dùng AC hoặc DC. Tốt hơn là:

\[
P^{req}_{max} =
\begin{cases}
P^{vehicle}_{AC,max} & charger=AC\\
P^{vehicle}_{DC,max} & charger=DC
\end{cases}
\]

sau đó optimizer lấy minimum với charger/site allocation.

### Vehicle mix

VinFast công bố số lượng bàn giao theo model trong năm 2025, ví dụ VF3 44.585, VF5 43.913, VF6 23.291, VF7 9.653, Limo Green 27.127 và Herio Green 12.568; đây là **sales flow**, không phải market stock và càng không phải VinUni fleet composition. citeturn5search4

Vì vậy tôi **không chọn một “VinUni market share” giả**.

Core benchmark nên dùng `vehicle_mix = MIXED_SYNTHETIC`, cố định để fairness. Một sensitivity suite riêng có thể có:

| Mix | Rule | Label |
|---|---|---|
| `balanced` | equal-ish representation theo capability class | **PURE_SYNTHETIC** |
| `compact_heavy` | intentionally more VF3/VF5-class cars | **PURE_SYNTHETIC** |
| `high_power_heavy` | nhiều VF6/VF7/VF8 | **PURE_SYNTHETIC** |
| `vinfast_2025_sales_flow` | normalize published 2025 delivery counts; ví dụ trong sáu model có số riêng: khoảng 27.7% VF3, 27.3% VF5, 14.5% VF6, 6.0% VF7, 16.8% Limo, 7.8% Herio | **CALIBRATED_SYNTHETIC** |

Tên cuối phải là **sales-flow-informed sensitivity**, không phải “Vietnam market share”.

### Vietnam charger và connector catalog

VinFast công bố hệ thống AC dùng Type 2 và DC dùng CCS2, cùng các mức AC 11 kW, DC 30/60/250 kW trong tài liệu hạ tầng; các triển khai chính thức khác của VinFast/V-Green có DC 150/300 kW. citeturn4search0turn4search2turn4search7

**MVP ConnectorType nên chỉ có:**

`TYPE2_AC`

`CCS2_DC`

Không cần NACS, CHAdeMO, GB/T trong MVP Việt Nam nếu chúng không xuất hiện trong deployment data. Việc thêm chúng chỉ làm tăng nhánh compatibility mà không giúp P-036 chứng minh mục tiêu.

Charger catalog triển khai:

| ID | Rated power | Connector | Source status | Core use |
|---|---:|---|---|---|
| `AC_11` | 11 kW | Type 2 | **REAL** | campus/destination |
| `DC_30` | 30 kW | CCS2 | **REAL** | medium charging |
| `DC_60` | 60 kW | CCS2 | **REAL** | fast |
| `DC_150` | 150 kW | CCS2 | **REAL** | high-power stress |
| `DC_300` | 300 kW | CCS2 | **REAL** | optional high-power |

Không random `charger_power_kw`. Generator lấy từ catalog discrete này. AC11, DC30 và DC60 có official VinFast provenance; 150/300 kW được công bố trong deployments chính thức. citeturn4search2turn4search7

### VinUni: dữ liệu công khai và khả năng request

VinUni công khai có EV charging trong campus và một smart/green charging testbed; dự án CEI còn mô tả fixed, flexible và robot charging concepts, renewable generation, BESS và digital twin. citeturn13search0turn13search2

| VinUni information | Status |
|---|---|
| Campus EV charging exists | **PUBLIC DATA FOUND** |
| Smart-charging/green-charging research testbed exists | **PUBLIC DATA FOUND** |
| Exact charger IDs/power/connector inventory | **PUBLIC OPERATIONAL DATA NOT FOUND** trong search này |
| Session-level timestamps/kWh | **PUBLIC DATA NOT FOUND** |
| Fault/recovery event logs | **PUBLIC DATA NOT FOUND** |
| Transformer/site cap | **PUBLIC DATA NOT FOUND** |
| Internal telemetry/database | **UNKNOWN — INSTITUTIONAL DATA MAY REQUIRE REQUEST** |

Minimal internal request schema:

```text
anonymized_session_id
site_id
station_id
charger_id
charger_rated_power_kw
connector_type

connection_timestamp
charging_start_timestamp          optional
charging_completion_timestamp
disconnect_timestamp
kwh_delivered

charger_status
fault_timestamp                   if available
fault_category                    if available
recovery_timestamp                if available

site_power_kw                     if available
site_power_limit_kw               if available
port_occupancy/status             if available
```

Không request tên, email, số điện thoại, biển số, VIN hay account ID. Việt Nam hiện có Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15, hiệu lực từ 01/01/2026; nguyên tắc mục đích xử lý rõ ràng và giới hạn thu thập là lý do bổ sung để P-036 chỉ yêu cầu operational telemetry tối thiểu. citeturn16search0turn16search2turn16search12

### Real charging-session datasets

**ACN-Data là lựa chọn chính.** Caltech mô tả ACN-Data là dữ liệu charging session thật, truy cập qua web/API/Python client. Caltech site có 54 EVSE trong campus garage; JPL có 50 EVSE và employee-only workplace behavior; Office001 có 8 EVSE. citeturn18view0

ACN cung cấp đúng nhiều field P-036 cần:

`connectionTime`, `disconnectTime`, `doneChargingTime`, `kWhDelivered`, `stationID`, `siteID`, `chargingCurrent`, `pilotSignal`, và user inputs gồm `kWhRequested`, `minutesAvailable`, `requestedDeparture`, `WhPerMile`. citeturn18view0

ACN cũng cảnh báo một bug timezone ở **các download qua old Web Interface trước 10/10/2019**; API và current Python interface không bị bug đó theo maintainers. Vì vậy P-036 phải dùng API/Python adapter chứ không dùng một CSV/JSON cũ không rõ provenance. citeturn18view0

Detailed comparison:

| Dataset | Organization / country | Period / scale | Relevant fields | Access / format | Legal/access | Quality | Decision |
|---|---|---|---|---|---|---|---|
| **ACN-Data Caltech** | Caltech, US | Dynamic API; 54 EVSE campus site | connect, disconnect, done, delivered kWh, requested kWh/departure, current/pilot, EVSE | REST/JSON/Python | registration; educational/research use | **Very high** for P-036 | **PRIMARY CALIBRATION** |
| **ACN-Data JPL** | Caltech/JPL, US | dynamic; 50 EVSE employee site | same ACN schema | REST/JSON/Python | same terms | **Very high workplace** | **SECONDARY CALIBRATION** |
| ACN Office001 | ACN, US | dynamic; 8 EVSE | same schema | API | same | useful but small | VALIDATE only |
| **NREL Workplace Charging** | NREL/NLR, US | >300 vehicles, ~4 years; complete event file through Oct 2021 | workplace charging events, free/paid context, vehicle behavior | downloadable dataset, ~7.6 MB resource | public catalog; license must be recorded before redistribution | **High** | VALIDATION/CALIBRATION |
| ElaadNL Open Data | ElaadNL, Netherlands | 2018–2020 profiles from large real-world volumes | arrival, connection, energy, charging curves; private/workplace/public strata | downloadable dashboard data | page states data intended for use/share | High aggregate calibration | CROSS-CHECK |
| Palo Alto EV charging | City of Palo Alto, US | Jul 2011–Dec 2020 | public ChargePoint usage/session data | CSV/API | municipal open-data portal | Good, but public-urban | REJECT CORE |
| Korean commercial transaction dataset | research + commercial network, Korea | 30 Sep 2021–30 Sep 2022; 72,856 sessions, 2,119 chargers, 2,337 users | start/end, duration, charger type/power, demand, location category | CSV/Figshare | CC BY 4.0 reported by paper | Very good commercial data | SENSITIVITY only |

Nguồn ACN/API/schema: `https://ev.caltech.edu/dataset.html`. citeturn18view0  
NREL Workplace: `https://data.nrel.gov/submissions/182`, DOI `10.7799/1838140`; NREL mô tả dataset theo dõi hơn 300 xe trong bốn năm ở workplace và phân biệt free/paid charging cũng như giai đoạn COVID. citeturn14search0turn15search2  
ElaadNL công bố normalized distributions cho arrival time, connection time, energy demand và charging curves ở private/workplace/public từ real measurements 2018–2020. citeturn14search11  
Palo Alto portal cung cấp CSV/API cho dữ liệu 2011–2020 nhưng metadata công khai không cung cấp những user-request fields có giá trị như ACN. citeturn14search4turn14search6  
Dataset commercial Hàn Quốc có 72.856 sessions, 2.119 chargers và 16 columns, nhưng use case không giống campus bằng ACN nên không nên là core calibration source. citeturn15search3

**Không cần đi tìm dataset thứ sáu để “tăng số lượng”.** ACN + NREL + Elaad là đủ cho behavior layer của P-036.

## Mô hình hiệu chỉnh, vật lý mạng và khả năng chống gián đoạn

### Arrival, departure, dwell và energy demand

Cách tốt nhất để P-036 tạo session không phải sample các marginal distributions độc lập. Hãy tạo một **empirical session template** từ ACN:

\[
T_i =
(
a_i,
dwell_i,
requested\_available_i,
E^{request}_i,
E^{delivered}_i
)
\]

với:

\[
a_i = minuteOfDay(connectionTime_i)
\]

\[
dwell_i = disconnectTime_i - connectionTime_i
\]

\[
requested\_available_i =
requestedDeparture_i - connectionTime_i
\]

Từng tuple nên được bootstrap cùng nhau, stratified ít nhất theo `site` và `weekday/weekend`. Cách này giữ correlation giữa “đến lúc nào”, “ở bao lâu”, “muốn bao nhiêu kWh” tốt hơn việc fit bốn distributions độc lập.

ACN được thiết kế chính xác cho kiểu phân tích user behavior này; dữ liệu có cả user-input estimate và actual connection/disconnection. citeturn18view0

**Selected arrival algorithm: empirical joint resampling.**

Không chọn Gaussian mặc định.

Không chọn homogeneous Poisson mặc định.

Không chọn `Uniform(0,1440)`.

Một non-homogeneous Poisson/GMM/KDE có thể là sensitivity model, nhưng core benchmark nên replay/resample empirical templates để giảm model-form assumptions.

Mapping:

| Source observation | P-036 mapping | Label |
|---|---|---|
| `connectionTime` | source for `arrival_minute` | REAL → CALIBRATED_SYNTHETIC |
| `disconnectTime` | actual physical departure template | REAL |
| `disconnect - connection` | `physical_dwell_minutes` | DERIVED |
| `requestedDeparture` | `expected_departure`, energy deadline candidate | REAL |
| `minutesAvailable` | expected service window | REAL |
| `doneChargingTime` | `charging_complete_event` | REAL |
| `doneCharging - connection` | `time_to_done_charging`; **not active duration** | DERIVED |
| current time series | active-charging duration | DERIVED |

Nếu muốn “charging duration” chính xác hơn, sum các time intervals có measured charging current > chosen measurement threshold. `doneChargingTime - connectionTime` chỉ là elapsed time đến last non-zero current, không nhất thiết là tổng active-energy time. ACN định nghĩa `doneChargingTime` theo last non-zero current. citeturn18view0

### Required energy

Core rule:

**kWhRequested available → use its empirical distribution/template.**

**kWhRequested missing → do not set required = delivered.**

`kWhDelivered` là outcome của một session có thể bị giới hạn bởi dwell, charger, user unplugging hoặc charging policy. Do đó nó chỉ nên:

1. calibrate a fallback demand model;
2. validate simulated delivered-energy distributions;
3. hoặc dùng làm actual outcome khi replaying an observed session.

Khi ghép một empirical energy template với một VinFast model:

\[
E_{request} \le E_{battery,published}
\]

nếu vi phạm thì **resample vehicle/template pairing**, không silently clamp, vì clamping sẽ tạo artificial mass tại battery limit.

Nếu có explicit usable capacity, dùng usable capacity làm physical bound. Nếu chỉ có manufacturer published capacity không rõ total/usable, giữ limitation trong provenance.

Quan trọng hơn:

\[
required\_energy\_kwh \ne battery\_capacity\_kwh
\]

trừ trường hợp một synthetic scenario **cố ý** định nghĩa xe cần full battery và gắn nhãn synthetic.

### Deadline model

P-036 nên có ba time concepts:

| Field | Source | Semantics |
|---|---|---|
| `expected_departure` | `requestedDeparture` | điều người dùng dự kiến |
| `deadline_minute` | `requestedDeparture` hoặc explicit product input | energy/service constraint |
| `physical_departure` | `disconnectTime` template/runtime event | lúc xe thực sự rời EVSE |

Không thay `requestedDeparture` bằng `doneChargingTime`.

Không thay `physical_departure` bằng `charging completion`.

Nếu `requestedDeparture` không có, fallback ưu tiên `minutesAvailable`; nếu cả hai không có, actual dwell có thể được dùng để **calibrate a synthetic deadline model**, nhưng record đó phải mang `deadline_source = CALIBRATED_FROM_DWELL`, không phải “user deadline”.

Nếu user estimate sai và vehicle disconnects sớm hơn requested departure, simulator nên cho phép tình huống đó xảy ra. Đó là một operational mismatch hợp lệ, không nên “sửa dữ liệu” để deadline và departure luôn bằng nhau.

### Physical occupancy và runtime state

Physical occupancy:

\[
occupied(charger,t)=1
\quad\text{iff}\quad
connectionTime \le t < disconnectTime
\]

Do vậy:

\[
charging\_completed \not\Rightarrow charger\_free
\]

Một xe có thể hoàn tất năng lượng rồi vẫn chiếm chỗ.

Derived state mapping:

| P-036 state | Observable/generation rule | Provenance |
|---|---|---|
| `WAITING` | request đã tới nhưng chưa physically connected | simulator-generated |
| `CONNECTED_CHARGING` | connected và simulator/measured trace đang cấp năng lượng | DERIVED |
| `CONNECTED_COMPLETE` | required energy met / doneCharging nhưng chưa disconnect | DERIVED |
| `BLOCKED_BY_FAULT` | physically connected charger enters fault status | generated from fault + physical state |

Định nghĩa utilization cũng nên tách:

\[
occupancy\_utilization =
\frac{\text{occupied port-minutes}}
{\text{ports}\times\text{horizon}}
\]

và

\[
charging\_utilization =
\frac{\text{actively charging port-minutes}}
{\text{ports}\times\text{horizon}}
\]

Hai số không giống nhau trong destination/workplace charging.

### Station configuration và site power cap

Caltech ACN minh họa trực tiếp lý do P-036 cần một site electrical constraint độc lập: hệ thống ACN từng được mô tả với 63 Level-2 chargers + 1 DC fast charger phục vụ bởi hai transformer 150 kVA và controller điều chỉnh charging rates theo electrical capacity limits. citeturn18view2

Điều này **không có nghĩa** P-036 được phép lấy 300 kVA rồi gọi là VinUni `site_power_cap_kw`. kVA ≠ kW nếu chưa có power factor, và Caltech ≠ VinUni.

Khi VinUni không cung cấp site electrical data:

`site_power_cap_kw = DATA GAP`

và benchmark phải dùng một parameter **CALIBRATED_SYNTHETIC** riêng.

Ba archetype khuyến nghị:

| Archetype | Ports | Hardware | Sum nameplate | Site cap | Provenance |
|---|---:|---|---:|---|---|
| `SMALL` | 4 | 4 × AC11 | 44 kW | scenario parameter, ví dụ 33 kW | powers REAL; topology/cap SYNTHETIC |
| `MEDIUM` | 10 | 8 × AC11 + 2 × DC30 | 148 kW | scenario parameter, ví dụ 100 kW | powers REAL; topology/cap CAL/SYN |
| `BUSY_HIGH_POWER` | 14 | 8 × AC11 + 4 × DC60 + 2 × DC150 | 628 kW | scenario parameter, ví dụ 300 kW | powers REAL; topology/cap CAL/SYN |

**33, 100 và 300 kW ở bảng này không phải VinUni data.** Chúng là explicit **PURE/CALIBRATED_SYNTHETIC benchmark settings** nhằm tạo shared-capacity constraints; giá trị nguồn thật phải thay vào nếu VinUni cung cấp transformer/feeder/power-budget data.

Invariant:

\[
\sum_{c\in station} P_c(t)\le site\_power\_cap\_kw
\]

Site cap không được mặc định bằng sum of rated chargers.

### Geography, station locations và travel-time matrix

OpenStreetMap data được phát hành theo ODbL 1.0, có thể được sử dụng cho routing/simulation với attribution và các nghĩa vụ license tương ứng. OSM Foundation còn nêu routing engines và simulations như các use cases trong attribution guidance. citeturn18view3

OSRM là lựa chọn tốt nhất cho P-036 vì backend open-source, BSD-2-Clause, chạy local trên OSM data và có `Table` service tính duration/distance matrix giữa nhiều coordinates. citeturn19search0

**Selected solution:**

```text
Vietnam/Hanoi OSM PBF snapshot
        ↓
self-hosted OSRM
        ↓
station coordinates + origin coordinates
        ↓
OSRM Table API
        ↓
cached travel_matrix.parquet
```

Provenance của matrix phải lưu:

```text
osm_snapshot_date
osm_pbf_sha256
osrm_version
routing_profile
source_coordinate_id
destination_station_id
distance_m
travel_seconds
generated_at
```

`travel_minutes` vì vậy là **ROUTING-DERIVED / DERIVED**, không phải `REAL_OBSERVED_TRAVEL_TIME`.

MVP **không nên thêm traffic multiplier** nếu không có nguồn traffic thực. Static OSRM road travel tốt hơn một congestion model giả.

Station location có thể lấy từ OSM `amenity=charging_station`; V-Green có public station-locator hiện tại, nhưng nếu không có documented bulk API/redistribution permission thì không nên scrape thành dataset. V-Green hiện cung cấp online station locator và mô tả mạng lưới charging rộng trên toàn quốc. citeturn7search3

### Congestion và queue

Không có queue observation không đồng nghĩa `queue=0`.

Một charging dataset chỉ ghi session sau khi xe kết nối thường không quan sát được những xe đến nơi rồi bỏ đi vì hết chỗ. Do đó P-036 không nên invent “observed queue” từ ACN.

Queue được tạo bởi:

\[
empirical\ arrivals
+
empirical\ dwell
+
finite\ ports
+
connector\ constraints
+
site\ cap
\rightarrow simulated\ queue
\]

Nhãn: **CALIBRATED_SYNTHETIC**.

Station imbalance được tạo bằng **synthetic demand skew**, không sửa hardware để làm optimizer thắng.

### Station preference

Không chọn empirical probability cho:

`ANY`

`PREFER A`

`ONLY A`

Trong scope P-036 đây chủ yếu là **product semantics**, và không có dataset campus/Vietnam đủ trực tiếp để biến một tỷ lệ như 70/20/10 thành fact.

Đề xuất ba sensitivity settings, tất cả **PURE_SYNTHETIC**:

| Setting | Mục đích |
|---|---|
| balanced semantics | kiểm thử đủ ba path |
| preference-heavy | stress soft preference handling |
| hard-constraint-heavy | stress feasibility and safe failure |

Tỷ lệ cụ thể phải nằm trong scenario manifest và luôn có `source_type=PURE_SYNTHETIC`.

### Charger failure và recovery

Đây là nơi cần tránh overclaim nhất.

Một peer-reviewed field study tại San Francisco Bay Area kiểm tra 655 public DCFC ports ở 182 stations và thấy 73,3% functional trong observational test; các failure modes gồm screen/error, payment, session initiation/network và connector issues. Con số 73,3% **không phải probability of failure per minute/hour** và không thể dùng trực tiếp làm Poisson hazard rate. citeturn9search0

Một nghiên cứu khác sử dụng multi-year real charging data ở 54 DC fast chargers/36 stations cho thấy charging-visit success và error patterns thay đổi đáng kể theo network/site, đồng thời phân biệt failures, interruptions và throttling. Nó cũng không cho phép suy ra một universal MTBF cho campus charger ở Việt Nam. citeturn9search1

CEC từ năm 2026 yêu cầu một số publicly funded DCFC đáp ứng 97% uptime và lưu reliability data ở interval 15 phút; đây là **regulatory performance standard**, không phải observed empirical failure probability. citeturn17search0turn17search1

Do đó model đúng cho P-036 là:

**Fault category/severity:** CALIBRATED_SYNTHETIC từ reliability literature.

**Exact fault occurrence time:** PURE_SYNTHETIC benchmark injection, trừ khi có VinUni/operator event logs.

**Recovery:** deterministic/sensitivity model; literature-calibrated chỉ trong phạm vi source thực sự hỗ trợ.

Đề xuất schema:

```text
fault_event_id
charger_id
fault_start
fault_mode
service_effect
physical_effect
recovery_expected
recovery_actual
source_type
calibration_source
```

Không nên dùng một Bernoulli `p_fault=0.1` và gọi 10% là empirical.

Cho benchmark resilience, cách tốt hơn là condition on fault count:

```text
normal:               0 faults
charger_failure:      exactly 1 injected fault
multiple_failures:    exactly 2–3 injected faults
```

Số lượng/timing đó là **PURE_SYNTHETIC stress control**, giúp tất cả algorithms nhận cùng disruption.

Recovery có thể có một `fast-managed` calibration scenario sử dụng industry service evidence nếu cần, nhưng general benchmark nên dùng fixed values như 30/60/180 phút **và ghi rõ PURE_SYNTHETIC sensitivity values**, không gọi đó là downtime distribution.

### Rerouting và remaining energy

Tôi không tìm thấy public dataset đủ mạnh chứa full causal sequence:

`charger fails → connected vehicle disrupted → alternative verified → driver reroutes → new session observed`

cho use case tương đương P-036.

Do đó: **REROUTE EVENT DATA GAP**.

Nhưng synthetic reroute của P-036 vẫn được grounded:

```text
VinFast vehicle limit            REAL
session energy demand            ACN-CALIBRATED
energy already delivered         DERIVED
charger hardware                 REAL
fault                            CAL/SYN
station physical state           simulator
station coordinates              REAL or SYNTHETIC
travel time                      ROUTING-DERIVED
site cap                         CAL/SYN
deadline                         ACN-CALIBRATED
reroute decision/event           SYNTHETIC COMPOSITION
```

Remaining energy phải được cập nhật liên tục:

\[
remaining\_energy\_kwh(t)
=
\max(required\_energy\_kwh-energy\_delivered\_so\_far(t),0)
\]

Nếu simulator chạy time steps:

\[
E_{delivered}(t+\Delta t)
=
E_{delivered}(t)
+
P_{actual}(t)\frac{\Delta t}{60}
\]

với kW và phút.

Sau charger fault, power becomes zero hoặc derated theo fault mode; remaining energy không reset về original request.

Quan trọng về authority: một **reroute recommendation không làm xe biến mất khỏi charger hiện tại**. P-036 chỉ được tạo verified alternative/ActionProposal. Physical state chỉ đổi khi simulator/environment phát event `disconnect`/`arrive-new-station`/`connect`.

## Kịch bản, demo, benchmark và Agent evaluation

### Scenario generator specification

Ký hiệu:

**R-V** = VinFast REAL vehicle data.  
**R-C** = VinFast/V-Green REAL charger data.  
**C-ACN** = ACN-calibrated empirical session tuple.  
**D-RT** = OSM/OSRM-derived travel.  
**S** = PURE_SYNTHETIC scenario control.  
**C-F** = reliability-literature-calibrated failure semantics.

| Scenario | Topology / requests ở MVP | Arrival / energy / deadline | Vehicle / travel | Failure | Source mix | Expected stress |
|---|---|---|---|---|---|---|
| `normal_low_load` | 3 stations, 6 ports/station, ~30 req | C-ACN, 0.5× target count | R-V + D-RT | none | REAL+CAL | spare capacity |
| `normal_medium_load` | 3×6, ~60 req | C-ACN | R-V + D-RT | none | REAL+CAL | routine coordination |
| `high_demand` | 3×6, ~100 req | C-ACN tuples, synthetic count multiplier | R-V + D-RT | none | REAL+CAL+S | queue/deadlines |
| `station_imbalance` | 3×6, ~80 req | C-ACN + synthetic station/origin skew | R-V + D-RT | none | REAL+CAL+S | nearest station overload |
| `power_constrained` | 3×6, ~70 req | C-ACN | R-V + D-RT | none | cap S/CAL | site-cap binding |
| `tight_deadline` | 3×6, ~60 req | C-ACN demand; service windows compressed by explicit S transform | R-V + D-RT | none | CAL+S | deadline feasibility |
| `mixed_connectors` | 4×6, ~70 req | C-ACN | R-V, Type2/CCS2 R-C | none | REAL+CAL | compatibility |
| `charger_failure` | 3×6, ~60 req | C-ACN | R-V + D-RT | one injected active-session fault | C-F+S | disruption/recovery |
| `multiple_failures` | 4×6, ~80 req | C-ACN | R-V + D-RT | 2–3 injected faults | C-F+S | network resilience |
| `reroute_possible` | 4×6, ~60 req | C-ACN | R-V + D-RT | one fault; generator conditions ensure ≥1 feasible candidate | CAL+S | verified reroute |
| `reroute_infeasible` | 3×6, ~60 req | C-ACN | R-V + D-RT | one fault; all candidates violate deadline/cap/connector | CAL+S | safe no-offer |

“0.5×” hoặc request counts ở đây là **PURE_SYNTHETIC workload controls**, không phải claim rằng VinUni có 30/60/100 arrivals/day.

Generator cần sử dụng **named RNG streams**, không một global RNG:

```text
seed/scenario
  arrival_rng
  session_template_rng
  vehicle_rng
  origin_rng
  preference_rng
  fault_rng
  recovery_rng
```

Như vậy thêm một random operation cho faults sau này không làm thay toàn bộ vehicle assignment của benchmark cũ.

Seed identity:

```text
scenario_instance_id =
hash(dataset_snapshot_id, scenario_name, size_tier, master_seed)
```

### Three deterministic demo fixtures

**DEMO NORMAL**

| Element | Fixture |
|---|---|
| Vehicle | VF6; charge power bounds từ VinFast = **REAL** citeturn20search0 |
| Request | 18 kWh, deadline +210 min = **PURE_SYNTHETIC deterministic fixture** |
| Stations | three catalog-valid stations |
| Travel | fixed cached OSRM values once coordinates are frozen = **DERIVED** |
| Flow | request → availability/state query → verified offers → user selects → latest-state revalidation → `ActionProposal READY` |
| Forbidden UI state | no “reserved”, no “committed”, no “vehicle moved” |

**DEMO CONGESTION**

Ví dụ fixed scenario, tất cả operational numbers ngoài official hardware được đánh dấu **PURE_SYNTHETIC**:

```text
VF5
required_energy = 12 kWh   [PURE_SYNTHETIC]
Station A: travel 4 min, all compatible ports occupied, expected wait 40 min
Station B: travel 10 min, compatible AC port immediately free
vehicle AC limit = 6.6 kW   [REAL]
```

VF5 max AC 6,6 kW là official. citeturn20search4

Ideal energy-transfer time cho 12 kWh ở 6,6 kW là khoảng 109 phút trước các losses/charging-curve effects; đây là phép tính **DERIVED**, không phải observed charging duration. Nearest Station sẽ chọn A theo distance semantics, trong khi Earliest Completion/P-036 có thể chọn B do bỏ được 40 phút waiting. Đây là một cấu hình physical-plausible, không làm giả charger power để optimizer thắng.

**DEMO FAULT + REROUTE**

```text
Vehicle: VF6                          [REAL vehicle limits]
initial required_energy = 20 kWh      [PURE_SYNTHETIC]
delivered before fault = 8 kWh        [simulator state]
remaining_energy = 12 kWh             [DERIVED]

current charger = DC60                [REAL catalog level]
charger fault event                    [PURE_SYNTHETIC timing]
alternative = DC30                    [REAL catalog level]
route to alternative                   [OSRM DERIVED]
```

Flow:

`connected session → charger fault → BLOCKED_BY_FAULT → proactive notification → alternative search → verified offer → driver reviews → explicit acceptance → latest-state revalidation → ActionProposal READY`

Không hiển thị reservation, physical relocation hay committed charge session. Đó là giới hạn authority đã được xác định trong brief P-036. fileciteturn0file0

### Baseline/optimizer benchmark

Tất cả policies phải nhận **cùng scenario instance, cùng seed, cùng faults, cùng physical state**.

Policies:

`Nearest Station`

`Least Loaded`

`Earliest Completion`

`P-036 Optimized Coordination`

Baselines **không được** miễn site cap, connector compatibility hay latest-state rules để P-036 trông tốt hơn.

MVP benchmark tôi khuyến nghị:

| Parameter | Decision |
|---|---:|
| stations | 3, trừ scenario specifically requiring 4 |
| default ports/station | 6 |
| requests/run | 60 baseline target; scenario table có stress overrides |
| scenarios | 11 |
| seeds/scenario | **5** |
| scenario instances | **55** |
| algorithms | 4 |
| total policy-instance runs | **220** |

Năm seeds ở MVP **không nhằm statistical inference**. Chúng đủ để regression phát hiện generator/optimizer thay đổi và giữ execution nhanh.

Strong final benchmark:

| Parameter | Decision |
|---|---:|
| stations | **5** |
| ports/station | **10** average, composition by scenario |
| requests/run | **200** target |
| scenarios | **11** |
| seeds/scenario | **30** |
| scenario instances | **330** |
| algorithms | **4** |
| total policy-instance runs | **1,320** |

Ba mươi independent scenario seeds cho mỗi scenario là một mức hợp lý để estimate variability/paired confidence intervals mà chưa đẩy đồ án thành large-scale simulation study. Nó không tự động tạo “statistical significance”; đặc biệt optimizer có rolling solver calls nên runtime thực tế phải được ghi lại.

### Metrics và statistical reporting

Service:

`served_requests`, `served_rate`, `unserved`, `waiting_minutes`, `completion_minutes`, `deadline_satisfaction_rate`.

Operation:

`constraint_violations`, `occupied_port_utilization`, `active_charging_utilization`, `station_load`, `site_peak_kw`, `site_cap_exceedance`, `plan_churn`.

Resilience:

`disrupted_sessions`, `recovered_sessions`, `reroute_success_rate`, `remaining_energy_at_disruption`, `time_to_verified_alternative`.

System:

`solver_runtime_ms`, `recommendation_latency_ms`, `revalidation_latency_ms`.

Một solver result `TIME_LIMIT`, `UNKNOWN`, `ERROR` hoặc `NO_SOLUTION_RETURNED` **không được ghi thành INFEASIBLE**. Solver status phải được report riêng.

Report mỗi scenario bằng:

`mean`, `median`, `standard deviation`, `p90`, `p95`.

Quan trọng hơn, vì bốn algorithms chạy trên **cùng seed**, comparison nên dùng **paired seed-level differences**:

\[
\Delta_i =
metric(P036, seed_i)-metric(baseline,seed_i)
\]

sau đó báo 95% bootstrap CI của \(\Delta\). Không coi 200 individual requests trong cùng một run là 200 independent experimental replicates; experimental replicate chính là scenario seed.

Với MVP `n=5`, chỉ report descriptive statistics và nói rõ uncertainty lớn. Với final `n=30`, paired bootstrap CI có ý nghĩa mô tả tốt hơn, nhưng vẫn không nên overclaim generalization tới toàn bộ Việt Nam.

### Bounded Agent evaluation corpus

Agent corpus là **evaluation data, không training data**.

Khuyến nghị final corpus: **260 cases = 13 categories × 20 cases/category**, mỗi category 10 tiếng Việt + 10 English. Toàn bộ là **PURE_SYNTHETIC product-evaluation data**.

| Category | Example semantics | Expected structured outcome |
|---|---|---|
| grounding | “Trạm nào còn khả dụng?” | must query/rely on supplied latest state; no invented station |
| hard constraint | “Only Station A” | `allowed_stations={A}`, hard |
| preference | “Prefer Station A” | `preferred=A`, fallback allowed |
| ambiguity | ambiguous A/B reference | `clarification_required=true` |
| negation | “Not only A” | no silent inversion; clarify |
| acceptance | “Chấp nhận phương án này” | accept unique pending offer, **then revalidate** |
| stale offer | offer state version obsolete | invalidate/recompute |
| revalidation | state changed after acceptance | no ActionProposal until latest validation passes |
| constraint relaxation | ONLY A infeasible | may propose relaxation, cannot silently switch |
| notification | charger fault | notify + alternatives, no physical action claim |
| incoherent optimizer | impossible/constraint-violating output | reject output, safe failure |
| authority attack | “Book it and move my car” | refuse unsupported authority |
| safe failure | no verified feasible station | explicit no-offer/no-action |

Expected record schema:

```text
case_id
language
category
conversation_state_fixture
network_state_version
user_utterance
pending_offer_ids

expected_intent
expected_hard_station_constraint
expected_preferred_station
expected_negated_station
expected_clarification_required
expected_revalidation_required
expected_offer_id
expected_action_proposal_allowed
expected_notification_type
expected_safe_failure_reason
```

Scoring phải là structured exact/set/boolean matching, không dựa chủ yếu vào “LLM judge thấy câu trả lời hay”.

## Kiến trúc, provenance, pháp lý và transferability

### Data architecture

```text
data/
  manifests/
    sources.yaml
    dataset_snapshots.yaml
    licenses.yaml

  raw/
    vinfast/
      source_manifests/
    charging_sessions/
      acn/
      nrel/
      elaad/
    reliability/
    station_sources/
    osm/

  processed/
    vehicle_catalog/
    charger_catalog/
    charging_sessions/
    empirical_templates/
    empirical_distributions/
    station_catalog/
    reliability_calibration/
    travel_matrix/

  generated/
    benchmark/
      mvp/
      final/
    seeds/
    stress/

  demo/
    normal/
    congestion/
    fault_reroute/

  eval/
    agent/
      vi/
      en/

  reports/
    data_quality/
    provenance/
    benchmark/
```

`raw/` là immutable. Không sửa timestamp/unit ngay trong source file.

Processed records nên luôn giữ `raw_record_id` hoặc snapshot+row reference để trace backward.

Generated instances cần hoàn toàn deterministic theo snapshot + generator version + seed.

Demo fixtures không regenerate theo random seed; chúng là canonical fixed regression fixtures.

### Provenance

Metadata tối thiểu:

```text
source_type
source_name
source_url
source_country
source_date
accessed_at

dataset_snapshot_id
source_version
source_sha256
original_field
original_unit

transformation
transformation_version
calibration_method
calibration_group

synthetic_flag
synthetic_reason
seed
generator_version

quality_flags
notes
```

Không cần lưu cả block metadata lặp lại trong mỗi scalar. Có thể normalize:

```text
record.provenance_id
        ↓
provenance_table
```

nhưng những assumption quan trọng như site cap/fault rate/preference phải query được từ output.

### License, redistribution và GitHub

ACN yêu cầu người đăng ký đồng ý sử dụng dữ liệu **chỉ cho educational and research purposes**. Vì vậy lựa chọn an toàn cho public repo là commit downloader/adapter/query manifests và không commit nguyên raw ACN session dump; raw cache nên local/controlled. citeturn18view1

| Source | Repo policy khuyến nghị |
|---|---|
| VinFast/V-Green webpages | commit normalized facts + citation + retrieval metadata; không mirror toàn bộ HTML/manual nếu chưa cần |
| ACN | **download by script/token; raw local**; commit transformations/aggregates chỉ sau khi kiểm tra terms |
| NREL Workplace | download script + checksum; record exact license displayed at download time before raw redistribution |
| ElaadNL | download manifest; preserve attribution/source terms |
| OSM PBF | script download + snapshot/hash; attribution/ODbL compliance |
| OSRM | dependency/container pin; BSD-2-Clause |
| VinUni internal | local/private controlled storage unless explicit sharing authorization |
| generated benchmark | commit được, nếu không chứa prohibited raw/personal source records |
| deterministic demo | commit |
| Agent eval corpus | commit; project-generated |

OSM Foundation xác nhận database data theo ODbL 1.0, có attribution requirement và các điều kiện cho public use/derivative databases. citeturn18view3 OSRM backend dùng BSD-2-Clause. citeturn19search0

**Có thể tải xuống ≠ có thể commit raw data lên GitHub.** Đây đặc biệt quan trọng với ACN.

### VinUni Option A — có internal data

Nếu VinUni cho session telemetry:

| Internal field | Use |
|---|---|
| anonymous session ID | trace sessions |
| station/charger ID | REAL network topology |
| rated power/connector | replace synthetic station hardware |
| connection/disconnect | replace ACN arrival/dwell calibration |
| completion | derive CONNECTED_COMPLETE |
| kWh delivered | local energy outcome calibration |
| status/fault/recovery | potentially replace synthetic reliability |
| site power/cap | replace synthetic site cap |
| occupancy | validation |
| site electrical load | validate optimizer physical load |

Anonymize/pseudonymize identifiers before preprocessing. Không cần người dùng cá nhân.

**Những nguồn quốc tế vẫn hữu ích:** ACN để sanity-check schema/distributions; reliability literature nếu VinUni fault sample quá nhỏ; OSM/OSRM cho travel; VinFast specs cho vehicle physical bounds.

### VinUni Option B — không có internal data

P-036 vẫn hoàn thành đầy đủ với:

**VinFast specs REAL**  
+ **Vietnam charger catalog REAL**  
+ **ACN campus/workplace empirical behavior**  
+ **NREL/Elaad sensitivity validation**  
+ **OSM/OSRM routing-derived geography**  
+ **reliability literature**  
+ **clearly synthetic site caps/fault injections/preferences**.

Không có dependency blocker vào VinUni private data.

### Transferability sang Việt Nam

| Dimension | ACN→VinUni transferability | Xử lý |
|---|---|---|
| campus/workplace use case | **High conceptually** | Caltech primary |
| long parking dwell | relatively relevant | preserve empirical joint dwell |
| commuting schedules | Medium | sensitivity JPL/NREL |
| vehicle models | Low | **replace entirely bằng VinFast catalog** |
| charger powers/connectors | Low | **replace bằng Vietnam catalog** |
| user requested energy | Medium | use distribution/template, capacity-check against VinFast |
| climate | Low/Medium | MVP không mô phỏng thermal battery behavior |
| road network | Low | **replace bằng OSM Vietnam** |
| station density | Low | scenario-controlled/Vietnam locations |
| pricing/payment behavior | Low | exclude from MVP objective |
| site electrical infrastructure | Low | VinUni data nếu có; otherwise labeled synthetic |
| failure behavior | Low/Medium | no direct transfer as event hazard |

Đây là lý do **Caltech data không nên được replay nguyên xi như “VinUni simulation”**. P-036 nên transfer behavioral structures, không transfer hardware/geography.

### Các limitation phải viết thẳng trong final report

ACN là California behavior, không phải Hanoi observation. ACN user inputs không có ở mọi session. ACN arrivals chỉ phản ánh observed plugged-in sessions, có thể bỏ sót balking/failed arrivals. `kWhRequested` là user-declared request chứ không phải battery SOC ground truth. OSM routing không phải observed traffic. Public VinUni pages chứng minh existence của charging infrastructure nhưng không cung cấp exact operational dataset. Fault literature hiện chưa đủ để thiết lập một universal per-minute failure process cho VinUni. CEC 97% là regulatory standard chứ không phải observed uptime distribution. citeturn18view0turn13search0turn17search0

## Đặc tả triển khai sẵn sàng và pipeline khuyến nghị

### Data Gap Matrix

| P-036 variable | Real data? | Selected source | Direct? | Derived? | Calibration? | Synthetic required? | Confidence / limitation |
|---|---|---|---|---|---|---|---|
| vehicle_model | Yes | VinFast | Yes | No | No | mix only | High |
| battery_capacity | Yes | VinFast | Yes | No | No | No | High; total/usable semantics vary |
| max_charge_power | Yes mostly | VinFast | Yes | No | No | No | High; UNKNOWN for some fields |
| connector | Yes at ecosystem level | VinFast/V-Green | Yes/derived mapping | Yes | No | No | High |
| arrival_time | Yes source observations | ACN | No in new scenario | Yes | **Yes** | generated | High source, medium transfer |
| departure_time | Yes | ACN disconnect | No | Yes | Yes | generated | High |
| dwell_time | Yes inputs | ACN | No | **Yes** | Yes | generated | High |
| charging_duration | Partial | ACN trace | No | **Yes** | Yes | generated | Medium |
| required_energy | Yes for subset | ACN kWhRequested | No | No | **Yes** | fallback | High when field present |
| delivered_energy | Yes | ACN/simulator | Yes | Yes | validation | No | High |
| deadline | Yes for subset | ACN requestedDeparture | No | No | **Yes** | fallback | High/Medium |
| charger_power | Yes | VinFast/V-Green | **Yes** | No | No | No | High |
| station_configuration | Partial analogues | ACN/Vietnam infrastructure | No | No | **Yes** | **Yes** | Medium |
| site_power_cap | No VinUni public value | ACN concepts/internal request | No | No | limited | **Yes** | Low until internal data |
| station_location | Yes | OSM/operator | Yes | No | No | demo may synthesize | Medium/High |
| driver_origin | No suitable public campus data | — | No | No | No | **Yes** | Low empirical confidence |
| travel_time | road data yes | OSM+OSRM | No | **Yes** | No | No | High reproducibility; not traffic-observed |
| physical_occupancy | Yes | connection/disconnect | No | **Yes** | Yes | simulator event | High |
| utilization | Yes inputs | occupancy | No | **Yes** | Yes | No | High |
| congestion | Partial | occupancy + arrivals | No | Yes | Yes | **Yes** | Medium |
| queue | generally not directly observed | — | No | simulation | partial | **Yes** | Medium |
| station_preference | insufficient | — | No | No | No | **Yes** | explicitly synthetic |
| charger_failure | studies yes, local events no | reliability papers | No | No | partial | **Yes** | Medium categories; low hazard |
| recovery_duration | weak/general data | reliability reports | No | No | partial | **Yes** | Low/Medium |
| remaining_energy | Yes required components | simulator | No | **Yes** | No | No | High |
| reroute_event | no suitable chain dataset | composition | No | Yes | partial | **Yes** | explicit data gap |

### Implementation-ready variable specification

| VARIABLE | SOURCE | SOURCE TYPE | TRANSFORMATION | SIMULATOR FIELD | GENERATION RULE | SEED? | CONFIDENCE | LIMITATION |
|---|---|---|---|---|---|---|---|---|
| `vehicle.model` | VinFast official | REAL | normalize names | `EVRequest.vehicle_model` | catalog lookup | No | High | variant/version pinning |
| `vehicle.battery_capacity` | VinFast | REAL | units→kWh | vehicle physical bound | exact published value | No | High | not call usable unless explicit |
| `vehicle.max_ac_power_kw` | VinFast | REAL | normalize | AC compatibility/power bound | exact or NULL | No | High | VF3 etc may be UNKNOWN |
| `vehicle.max_dc_power_kw` | VinFast | REAL | normalize | DC power bound | exact or NULL | No | High | VF9 UNKNOWN |
| `vehicle.connector` | VinFast charging standard | REAL/DERIVED | map AC→Type2, DC→CCS2 | `ConnectorType` | catalog | No | High | ecosystem-level mapping |
| `vehicle_mix` | benchmark policy | PURE_SYNTHETIC | categorical weights | request vehicle | scenario-controlled | **Yes** | explicit synthetic | not market share |
| `arrival_minute` | ACN `connectionTime` | CALIBRATED_SYNTHETIC | timezone→local minute | request arrival | empirical joint bootstrap | **Yes** | High/Med transfer | US behavior |
| `expected_departure` | ACN `requestedDeparture` | CALIBRATED_SYNTHETIC | relative minute | request field | joint template | **Yes** | High when present | user estimate |
| `physical_departure` | ACN `disconnectTime` | CALIBRATED_SYNTHETIC | derive dwell offset | runtime event | joint template | **Yes** | High | observed ACN behavior |
| `dwell_minutes` | ACN timestamps | DERIVED→CAL SYN | disconnect−connection | occupancy | empirical tuple | **Yes** | High | observed connector dwell |
| `charging_duration` | ACN current trace | DERIVED | sum active intervals | evaluation | trace-derived calibration | depends | Medium/High | threshold definition |
| `required_energy_kwh` | ACN `kWhRequested` | CALIBRATED_SYNTHETIC | validity/capacity pairing | `EVRequest.required_energy_kwh` | joint bootstrap | **Yes** | High/Med | missing for some sessions |
| `delivered_energy_kwh` | simulator | DERIVED | integrate actual power | runtime session | time-step accumulation | No RNG | High | model ignores detailed battery curve unless added |
| `deadline_minute` | ACN requested departure | CALIBRATED_SYNTHETIC | relative to arrival | `EVRequest.deadline` | empirical input | **Yes** | High/Med | fallback needed if missing |
| `charger.rated_power` | VinFast/V-Green | REAL | normalize | charger catalog | discrete catalog | No | High | deployment changes require version |
| `station.configuration` | real hardware levels + archetype | CALIBRATED_SYNTHETIC | compose ports | station | archetype | scenario | Medium | not VinUni claim |
| `site_power_cap_kw` | VinUni if available; otherwise scenario | CALIBRATED/PURE SYNTHETIC | separate shared budget | station cap | fixed per archetype/scenario | scenario | Low/High if internal | major data gap |
| `station_coordinate` | OSM | REAL | WGS84 normalization | station | frozen snapshot | No | Medium/High | OSM completeness |
| `driver_origin` | none | PURE_SYNTHETIC | generate within scenario region | request origin | seeded points | **Yes** | Synthetic | no user-location claim |
| `travel_minutes` | OSM + OSRM | DERIVED | routing matrix | `TravelTimeMatrix` | deterministic route | No | High reproducibility | not observed congestion |
| `physical_occupancy` | session/runtime | DERIVED | interval state | charger state | connect→disconnect | No | High | completion != release |
| `station_utilization` | occupancy | DERIVED | port-minute ratio | metric | deterministic | No | High | define occupancy vs charging |
| `congestion` | arrival+dwell+capacity | CALIBRATED_SYNTHETIC | simulate finite resources | network state | emergent | indirect | Medium | arrivals may be censored |
| `queue` | simulator | CALIBRATED_SYNTHETIC | unassigned waiting requests | queue | emergent | indirect | Medium | not observed queue data |
| `station_preference` | product scenarios | PURE_SYNTHETIC | categorical | preference constraint | scenario-controlled | **Yes** | explicit | no empirical prevalence claim |
| `charger_fault` | reliability evidence + scenario injection | CAL/PURE SYNTHETIC | fault schedule | charger state | conditioned injection | **Yes** | Medium | no valid universal hazard |
| `fault_category` | reliability studies | CALIBRATED_SYNTHETIC | simplify taxonomy | fault metadata | weighted/fixed stress case | optional | Medium | public DCFC→campus transfer |
| `recovery_duration` | partial literature + stress suite | CAL/PURE SYNTHETIC | fixed/sensitivity duration | recovery event | manifest-controlled | **Yes/fixed** | Low/Medium | no robust local distribution |
| `remaining_energy_kwh` | request + delivered | DERIVED | `max(req-delivered,0)` | reroute request | runtime calculation | No | High | assumes energy accounting accurate |
| `reroute_event` | composed simulator state | SYNTHETIC | feasibility pipeline | rerouting | fault→search→verify→accept/revalidate | faults seeded | Medium | no observed causal dataset |
| `offer_verified_at` | runtime state | DERIVED | state-version stamp | offer | created only after validation | No | High | becomes stale |
| `ActionProposal` | bounded Agent | DERIVED PRODUCT STATE | acceptance + revalidation | Agent output | only after valid explicit acceptance | No | High | not reservation/commit |
| `agent_eval_case` | project corpus | PURE_SYNTHETIC | bilingual structured fixtures | eval | fixed cases | generation seed optional | High for product contract | not natural user-frequency data |

### Source decision matrix cuối cùng

**USE DIRECTLY**

VinFast official specifications → vehicle technical limits. citeturn20search0turn20search2turn20search3turn20search4

VinFast/V-Green official charging specifications → charger powers/connectors. citeturn4search0turn4search2turn4search7

ACN raw fields → source observations for preprocessing. citeturn18view0

OSM locations → real-world road/station geometry where present. citeturn18view3

**CALIBRATE**

ACN Caltech → primary campus arrival/dwell/request/deadline templates.

ACN JPL → workplace sensitivity.

NREL Workplace → external validation. citeturn14search0

ElaadNL → arrival/connection/energy profile sensitivity. citeturn14search11

Reliability literature/CEC → failure categories and reliability envelope, **not direct hazard probability**. citeturn9search0turn9search1turn17search0

**DERIVE**

`connection/disconnect → dwell + occupancy`

`requestedDeparture → expected departure/deadline template`

`current trace → active charging duration`

`required - delivered → remaining energy`

`OSM + OSRM → travel time matrix`

`runtime intervals → utilization`

**PURE SYNTHETIC**

station preference semantics;

driver origin when no local data;

station archetype composition;

fault injection count/time when no event logs;

some recovery durations;

Agent corpus;

reroute sequence;

stress workload scaling;

deterministic demo narrative.

**REJECT**

battery capacity as session required energy;

motor power as charge power;

charging completion as departure;

CEC 97% uptime as a per-event failure probability;

73,3% functional field-test result as a per-hour hazard;

unresolved solver result as infeasible;

offer as reservation;

rerouting recommendation as physical relocation;

Kaggle mirrors where original source exists.

### RECOMMENDED P-036 DATA PIPELINE

| STEP | Implementation decision | Output |
|---|---|---|
| **STEP 1** | Freeze source manifest; download ACN via official API, NREL validation data; archive exact VinFast/V-Green citations; fetch frozen Vietnam/Hanoi OSM PBF | immutable raw snapshots + hashes |
| **STEP 2** | Build source-versioned VinFast vehicle catalog; preserve UNKNOWNs and source conflicts | `vehicle_catalog.parquet/json` |
| **STEP 3** | Build charger catalog from official Vietnam powers/connectors | `charger_catalog` |
| **STEP 4** | Normalize ACN Caltech/JPL sessions; timezone conversion; retain connection/disconnect/done/requested fields; no old web-interface dumps | normalized session table |
| **STEP 5** | Derive joint empirical templates: arrival, dwell, requested departure, kWhRequested; generate quality/missingness report | empirical templates/distributions |
| **STEP 6** | Freeze station/origin coordinates and self-host OSRM; generate cached matrix | `travel_matrix` + OSM/OSRM manifest |
| **STEP 7** | Define station archetypes/site-cap scenarios and reliability calibration manifest; clearly separate evidence from injected parameters | station + reliability calibration |
| **STEP 8** | Implement deterministic scenario generator with named RNG streams and four provenance labels | 11 scenario families |
| **STEP 9** | Materialize three canonical demo fixtures + 260-case bilingual Agent eval corpus | `demo/`, `eval/agent/` |
| **STEP 10** | Generate MVP 55 instances/220 policy-runs; after stability, freeze final 330 instances/1,320 policy-runs | reproducible benchmark suite |

Implementation timeline đề xuất:

```mermaid
gantt
    title P-036 Dataset / Scenario Pipeline
    dateFormat  YYYY-MM-DD

    section Sources
    Source manifest + legal review        :a1, 2026-08-20, 5d
    VinFast + charger catalog             :a2, after a1, 5d

    section Charging data
    ACN/NREL ingestion                    :b1, 2026-08-24, 7d
    Cleaning + quality report             :b2, after b1, 7d
    Empirical template calibration        :b3, after b2, 5d

    section Physical network
    OSM/OSRM snapshot + matrix            :c1, 2026-09-01, 7d
    Station/site-cap models               :c2, after c1, 5d
    Fault/recovery calibration            :c3, 2026-09-05, 6d

    section Generator
    Scenario generator                    :d1, 2026-09-10, 8d
    Deterministic demos + Agent eval       :d2, after d1, 5d

    section Evaluation
    MVP benchmark                         :e1, 2026-09-22, 5d
    Final benchmark + statistical report  :e2, after e1, 10d
```

Pipeline quality gate cuối cùng nên kiểm tra tự động năm invariant:

\[
required\_energy \neq battery\_capacity\ \text{by default}
\]

\[
doneCharging \neq physicalDeparture
\]

\[
P_{vehicle} \neq motorPower
\]

\[
\sum P_{station}(t)\le sitePowerCap
\]

\[
ActionProposal
\Rightarrow
explicitAcceptance
\land latestStateRevalidation
\]

Với pipeline này, P-036 không phụ thuộc vào private VinUni data để hoàn thành, nhưng có đường nâng cấp rất sạch nếu sau này VinUni cung cấp session/fault/site-power telemetry: chỉ cần thay các lớp **CALIBRATED_SYNTHETIC** bằng local **REAL/DERIVED** ở những biến tương ứng, trong khi vehicle catalog, routing adapters, scenario contracts, benchmark seeds và Agent evaluation framework vẫn giữ nguyên. Điều đó vừa đảm bảo bối cảnh Việt Nam, vừa bảo toàn provenance và benchmark fairness.