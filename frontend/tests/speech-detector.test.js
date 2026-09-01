import { describe, expect, it } from "vitest";

import {
  MIN_SPEECH_RMS,
  NOISE_CALIBRATION_MS,
  SILENCE_DURATION_MS,
  createSpeechDetector,
} from "@/features/chat/speechDetector";

/** Cho bộ nhận biết "nghe" một mức âm lượng cố định trong một khoảng thời gian. */
function feed(detector, { rms, fromMs, durationMs, stepMs = 50, listening = true }) {
  const outcomes = [];
  for (let at = fromMs; at < fromMs + durationMs; at += stepMs) {
    outcomes.push(detector.observe(rms, at, listening));
  }
  return outcomes;
}

const AFTER_CALIBRATION = NOISE_CALIBRATION_MS + 1;

describe("createSpeechDetector", () => {
  it("không quyết định gì trong lúc còn đang đo nền", () => {
    const detector = createSpeechDetector({ now: 0 });

    const outcomes = feed(detector, { rms: 0.3, fromMs: 0, durationMs: NOISE_CALIBRATION_MS });

    expect(outcomes.every((item) => item === null)).toBe(true);
  });

  it("nhận ra tiếng nói trong phòng yên tĩnh", () => {
    const detector = createSpeechDetector({ now: 0 });
    feed(detector, { rms: 0.002, fromMs: 0, durationMs: NOISE_CALIBRATION_MS });

    expect(detector.observe(0.05, AFTER_CALIBRATION)).toBe("speech");
  });

  it("chốt lượt nói sau khoảng im lặng", () => {
    const detector = createSpeechDetector({ now: 0 });
    feed(detector, { rms: 0.002, fromMs: 0, durationMs: NOISE_CALIBRATION_MS });
    detector.observe(0.05, AFTER_CALIBRATION);

    const outcomes = feed(detector, {
      rms: 0.001,
      fromMs: AFTER_CALIBRATION,
      durationMs: SILENCE_DURATION_MS + 100,
    });

    expect(outcomes.filter((item) => item === "commit")).toHaveLength(1);
  });

  it("vẫn chốt được lượt nói khi ngồi trong xe ồn", () => {
    // Đây là ca mà ngưỡng tuyệt đối 0,015 của bản cũ thất bại: nền xe cao hơn
    // ngưỡng nên hệ thống tưởng người dùng nói không ngừng và không bao giờ gửi.
    const detector = createSpeechDetector({ now: 0 });
    const carNoise = 0.02;
    feed(detector, { rms: carNoise, fromMs: 0, durationMs: NOISE_CALIBRATION_MS });

    // Nói to hơn nền -> nhận ra
    expect(detector.observe(0.09, AFTER_CALIBRATION)).toBe("speech");

    // Trở lại đúng mức ồn nền của xe -> phải coi là im lặng và chốt lượt
    const outcomes = feed(detector, {
      rms: carNoise,
      fromMs: AFTER_CALIBRATION,
      durationMs: SILENCE_DURATION_MS + 100,
    });

    expect(outcomes).toContain("commit");
  });

  it("ngưỡng bám theo mức ồn nền chứ không cố định", () => {
    const quiet = createSpeechDetector({ now: 0 });
    feed(quiet, { rms: 0.001, fromMs: 0, durationMs: NOISE_CALIBRATION_MS });

    const noisy = createSpeechDetector({ now: 0 });
    feed(noisy, { rms: 0.03, fromMs: 0, durationMs: NOISE_CALIBRATION_MS });

    expect(noisy.snapshot().enter).toBeGreaterThan(quiet.snapshot().enter);
  });

  it("giữ ngưỡng tối thiểu để phòng yên tĩnh không nhạy quá mức", () => {
    const detector = createSpeechDetector({ now: 0 });
    feed(detector, { rms: 0, fromMs: 0, durationMs: NOISE_CALIBRATION_MS });

    expect(detector.snapshot().enter).toBe(MIN_SPEECH_RMS);
  });

  it("không cắt lời khi người dùng ngập ngừng ngắn giữa câu", () => {
    const detector = createSpeechDetector({ now: 0 });
    feed(detector, { rms: 0.002, fromMs: 0, durationMs: NOISE_CALIBRATION_MS });
    detector.observe(0.05, AFTER_CALIBRATION);

    // Ngừng nửa giây rồi nói tiếp: chưa đủ dài để coi là kết thúc lượt.
    const pause = feed(detector, {
      rms: 0.001,
      fromMs: AFTER_CALIBRATION,
      durationMs: 500,
    });

    expect(pause).not.toContain("commit");
    expect(detector.observe(0.05, AFTER_CALIBRATION + 500)).toBe("speech");
  });

  it("không nhận tiếng nói khi micro đang tắt", () => {
    const detector = createSpeechDetector({ now: 0 });
    feed(detector, { rms: 0.002, fromMs: 0, durationMs: NOISE_CALIBRATION_MS });

    expect(detector.observe(0.09, AFTER_CALIBRATION, false)).toBe(null);
  });

  it("chỉ chốt một lần cho mỗi lượt nói", () => {
    const detector = createSpeechDetector({ now: 0 });
    feed(detector, { rms: 0.002, fromMs: 0, durationMs: NOISE_CALIBRATION_MS });
    detector.observe(0.05, AFTER_CALIBRATION);

    const outcomes = feed(detector, {
      rms: 0.001,
      fromMs: AFTER_CALIBRATION,
      durationMs: SILENCE_DURATION_MS * 3,
    });

    expect(outcomes.filter((item) => item === "commit")).toHaveLength(1);
  });
});
