// MOCK/TODO(home-assistant-api): replace this deterministic fallback when the
// backend exposes a resident Home recommendation endpoint.
export function getMockHomeAssistantSuggestion() {
  return {
    source: "mock",
    eyebrow: "Gợi ý mẫu",
    title: "Tìm trạm phù hợp với hành trình của bạn",
    description: "Chia sẻ điểm đến với Trợ lý để nhận phương án đã được kiểm tra trước khi xác nhận.",
    actionLabel: "Hỏi Trợ lý",
  };
}
