import { describe, expect, it } from "vitest";
import { formatDateTime, localDateTimeToIso, STATUS_LABELS } from "@/lib/format";
import { normalizeApiError } from "@/lib/api/client";
import { validCoordinate } from "@/lib/map";

describe("frontend contract helpers",()=>{
  it("converts datetime-local to an ISO timestamp with timezone",()=>{
    expect(localDateTimeToIso("2026-08-12T07:00")).toBe("2026-08-12T00:00:00.000Z");
    expect(formatDateTime("2026-08-12T07:00:00Z")).not.toBe("—");
  });
  it("maps backend statuses without changing their values",()=>{
    expect(STATUS_LABELS.charging).toBe("Đang sạc");
    expect(STATUS_LABELS.pending).toBe("Đang chờ");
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
});
