import { describe, expect, it } from "vitest";
import { decisionMethodLabel, formatDateTime, localDateTimeToIso, optimizationTriggerLabel, STATUS_LABELS, userRoleLabel } from "@/lib/format";
import { normalizeApiError } from "@/lib/api/client";
import { validCoordinate } from "@/lib/map";
import { resolveSessionEquipment, VISIBLE_SESSION_STATUSES } from "@/lib/charging-session";
import { publicEquipmentName, routingSourceLabel, verificationLabel } from "@/lib/vehicle-image";
import { preferLocation } from "@/lib/location";
import { safeMessageHtml } from "@/lib/message-markup";

describe("frontend contract helpers",()=>{
  it("converts datetime-local to an ISO timestamp with timezone",()=>{
    expect(localDateTimeToIso("2026-08-12T07:00")).toBe("2026-08-12T00:00:00.000Z");
    expect(formatDateTime("2026-08-12T07:00:00Z")).not.toBe("—");
  });
  it("maps backend statuses without changing their values",()=>{
    expect(STATUS_LABELS.charging).toBe("Đang sạc");
    expect(STATUS_LABELS.pending).toBe("Đang chờ");
    expect(STATUS_LABELS.succeeded).toBe("Thành công");
    expect(optimizationTriggerLabel("resident_request")).toBe("Yêu cầu của tài xế");
    expect(decisionMethodLabel("verified_m3")).toBe("Đã kiểm tra tính khả thi");
    expect(userRoleLabel("operator")).toBe("Điều hành viên");
  });
  it("turns internal decision codes into natural Vietnamese labels",()=>{
    expect(publicEquipmentName("OCP3-1-VF_DC_300_1-001")).toBe("Trụ sạc nhanh DC 300 kW");
    expect(routingSourceLabel("mapbox_driving")).toBe("dữ liệu giao thông Mapbox");
    expect(verificationLabel("PASS")).toBe("Đã kiểm tra và đạt yêu cầu");
  });
  it("normalizes FastAPI validation errors",()=>{
    const error=normalizeApiError(422,{detail:[{msg:"Field required"}],code:"validation"});
    expect(error.status).toBe(422);expect(error.code).toBe("validation");expect(error.message).toBe("Field required");
  });
  it("does not interpret an absent Mapbox selection as coordinate zero",()=>{
    expect(validCoordinate(null, null)).toBeNull();
    expect(validCoordinate(undefined, undefined)).toBeNull();
    expect(validCoordinate(0, 0)).toEqual({lat:0, lon:0});
  });
  it("resolves station and charger details for every visible session",()=>{
    const equipment=resolveSessionEquipment(
      {station_id:"station-1",charger_id:"charger-1"},
      [{id:"station-1",name:"Trạm A",chargers:[{id:"charger-1",name:"DC 150",max_power_kw:"150"}]}],
    );
    expect(equipment.stationName).toBe("Trạm A");
    expect(equipment.chargerName).toBe("DC 150");
    expect(equipment.chargerPowerKw).toBe("150");
    expect(VISIBLE_SESSION_STATUSES.has("charging")).toBe(true);
  });
  it("keeps a recent reliable location when a noisy GPS sample jumps away",()=>{
    const current={latitude:21.028,longitude:105.834,accuracy_m:20,observed_at:new Date().toISOString()};
    const noisy={latitude:21.2,longitude:106.1,accuracy_m:400,observed_at:new Date().toISOString()};
    expect(preferLocation(current,noisy)).toBe(current);
    expect(preferLocation(current,{...noisy,latitude:21.0281,longitude:105.8341})).not.toBe(current);
  });
  it("renders common Markdown and removes unsafe HTML",()=>{
    const html=safeMessageHtml("**Trạm gần nhất**\n\n<script>alert(1)</script><a href=\"javascript:alert(1)\">x</a>");
    expect(html).toContain("<strong>Trạm gần nhất</strong>");
    expect(html).not.toContain("<script");
    expect(html).not.toContain("javascript:");
  });
  it("keeps numbered stations in one ordered list when each has bullet details",()=>{
    const html=safeMessageHtml("1. Trạm A\n\n- 1 km\n- 5 phút\n\n1. Trạm B\n\n- 2 km\n\n1. Trạm C");
    const document=new DOMParser().parseFromString(html,"text/html");
    const list=document.body.querySelector("ol");
    expect(document.body.querySelectorAll("ol")).toHaveLength(1);
    expect(list.children).toHaveLength(3);
    expect([...list.children].map((item)=>item.childNodes[0].textContent)).toEqual(["Trạm A","Trạm B","Trạm C"]);
  });
});
