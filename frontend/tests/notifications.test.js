import { describe, expect, it } from "vitest";

import { deduplicateNotifications } from "@/lib/notifications";

describe("notification deduplication", () => {
  it("collapses legacy fact notifications for the same event and schedule", () => {
    const notifications = [
      { id: "new", payload: { event: "schedule_start_reminder", entity_key: "schedule_id", entity_id: "s1" } },
      { id: "legacy", payload: { event: "schedule_start_reminder", evidence: { schedule_id: "s1" } } },
    ];

    expect(deduplicateNotifications(notifications).map((item) => item.id)).toEqual(["new"]);
  });
});
