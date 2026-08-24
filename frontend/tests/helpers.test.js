import { describe, expect, it } from "vitest";
import { formatDateTime, localDateTimeToIso, STATUS_LABELS } from "@/lib/format";
import { normalizeApiError } from "@/lib/api/client";
import { validCoordinate } from "@/lib/map";
import { resolveSessionEquipment, VISIBLE_SESSION_STATUSES } from "@/lib/charging-session";
import { publicEquipmentName, routingSourceLabel, verificationLabel } from "@/lib/vehicle-image";

describe("frontend contract helpers",()=>{
  it("converts datetime-local to an ISO timestamp with timezone",()=>{
    expect(localDateTimeToIso("2026-08-12T07:00")).toBe("2026-08-12T00:00:00.000Z");
    expect(formatDateTime("2026-08-12T07:00:00Z")).not.toBe("—");
  });
  it("maps backend statuses without changing their values",()=>{
    expect(STATUS_LABELS.charging).toBe("Đang sạc");
    expect(STATUS_LABELS.pending).toBe("Đang chờ");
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
});
