import { describe, expect, it } from "vitest";
import {
  formatLicensePlateInput,
  isValidLicensePlate,
  licensePlateHint,
} from "@/lib/license-plate";

describe("license plate input", () => {
  it("guides the letter and inserts separators while typing", () => {
    expect(formatLicensePlateInput("30")).toBe("30");
    expect(licensePlateHint("30")).toContain("chữ cái");
    expect(formatLicensePlateInput("30a")).toBe("30A-");
    expect(licensePlateHint("30A-")).toBe("");
    expect(formatLicensePlateInput("30a123")).toBe("30A-123.");
    expect(licensePlateHint("30A-123.")).toBe("");
    expect(formatLicensePlateInput("30a12345")).toBe("30A-123.45");
  });

  it("ignores characters that do not match the current position", () => {
    expect(formatLicensePlateInput("3A0a12x345")).toBe("30A-123.45");
    expect(isValidLicensePlate("30A-123.45")).toBe(true);
    expect(isValidLicensePlate("30A-123.4")).toBe(false);
  });
});
