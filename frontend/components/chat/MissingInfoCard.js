import { createElement } from "react";
import { NavIcon } from "@/components/Icons";

const FIELD_PRESENTATION = {
  vehicle_id: {
    icon: "car",
    label: "Xe (nếu bạn có nhiều xe, cho biết xe nào)",
  },
  current_soc: {
    icon: "battery",
    label: "Mức pin hiện tại của xe",
  },
  target_soc: {
    icon: "batteryTarget",
    label: "Mức pin bạn muốn sạc đến",
  },
  departure_time: {
    icon: "calendar",
    label: "Thời điểm bạn muốn lấy xe / sạc xong",
  },
  charging_preference: {
    icon: "clock",
    label: "Bạn muốn sạc ngay hay đặt lịch sạc sau",
  },
};

export function MissingInfoCard({ fields, leadingText }) {
  const items = fields.flatMap((field) => {
    const presentation = FIELD_PRESENTATION[field];
    if (!presentation) {
      console.warn(`MissingInfoCard: chưa có mapping cho field "${field}".`);
      return [];
    }
    return [{ field, ...presentation }];
  });

  if (!items.length) return null;

  return createElement(
    "div",
    { className: "missing-info-card", "aria-label": "Thông tin cần bổ sung" },
    leadingText
      ? createElement("p", { className: "missing-info-leading" }, leadingText)
      : null,
    items.map((item) => createElement(
      "div",
      { className: "missing-info-row", key: item.field },
      createElement(
        "span",
        { className: "missing-info-icon" },
        createElement(NavIcon, { name: item.icon }),
      ),
      createElement("span", null, item.label),
    )),
  );
}
