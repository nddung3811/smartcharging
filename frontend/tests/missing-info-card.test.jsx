import React from "react";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/components/Icons", () => ({
  NavIcon: ({ name }) => <span data-testid={`icon-${name}`} />,
}));

import { MissingInfoCard } from "@/components/chat/MissingInfoCard";

describe("MissingInfoCard", () => {
  afterEach(() => vi.restoreAllMocks());

  it("renders known backend fields in their supplied order", () => {
    render(
      <MissingInfoCard
        leadingText="Bạn vui lòng cung cấp thêm thông tin sau để mình tiếp tục:"
        fields={["target_soc", "vehicle_id"]}
      />,
    );

    const card = screen.getByLabelText("Thông tin cần bổ sung");
    expect(card).toHaveTextContent(
      "Bạn vui lòng cung cấp thêm thông tin sau để mình tiếp tục:",
    );
    expect(card).toHaveTextContent("Mức pin bạn muốn sạc đến");
    expect(card).toHaveTextContent("Xe (nếu bạn có nhiều xe, cho biết xe nào)");
    expect(card.children[1]).toHaveTextContent("Mức pin bạn muốn sạc đến");
    expect(card.children[2]).toHaveTextContent("Xe (nếu bạn có nhiều xe, cho biết xe nào)");
  });

  it("warns and omits fields without a frontend mapping", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});

    const { container } = render(<MissingInfoCard fields={["future_field"]} />);

    expect(container).toBeEmptyDOMElement();
    expect(warn).toHaveBeenCalledWith(
      'MissingInfoCard: chưa có mapping cho field "future_field".',
    );
  });
});
