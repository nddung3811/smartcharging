import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/api/domain", () => ({
  createRealtimeTranscriptionCall: vi.fn(),
}));

import { useSpeechToText } from "@/features/chat/useSpeechToText";

function deferred() {
  let resolve;
  const promise = new Promise((resolvePromise) => {
    resolve = resolvePromise;
  });
  return { promise, resolve };
}

describe("useSpeechToText", () => {
  beforeEach(() => {
    globalThis.RTCPeerConnection = vi.fn();
  });

  it("stops a media stream that arrives after voice mode was disabled", async () => {
    const media = deferred();
    const stopTrack = vi.fn();
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn(() => media.promise) },
    });
    const { result } = renderHook(() => useSpeechToText());

    let startPromise;
    await act(async () => {
      startPromise = result.current.start();
    });
    act(() => result.current.stop());
    await act(async () => {
      media.resolve({
        getTracks: () => [{ stop: stopTrack }],
      });
      await startPromise;
    });

    expect(stopTrack).toHaveBeenCalledOnce();
    expect(globalThis.RTCPeerConnection).not.toHaveBeenCalled();
    expect(result.current.enabled).toBe(false);
  });

  it("turns voice mode off when its parent UI becomes inactive", async () => {
    const media = deferred();
    const stopTrack = vi.fn();
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn(() => media.promise) },
    });
    const { result, rerender } = renderHook(
      ({ active }) => useSpeechToText({ active }),
      { initialProps: { active: true } },
    );

    let startPromise;
    await act(async () => {
      startPromise = result.current.start();
    });
    rerender({ active: false });
    await act(async () => {
      media.resolve({
        getTracks: () => [{ stop: stopTrack }],
      });
      await startPromise;
    });

    expect(stopTrack).toHaveBeenCalledOnce();
    expect(globalThis.RTCPeerConnection).not.toHaveBeenCalled();
    expect(result.current.enabled).toBe(false);
    expect(result.current.connecting).toBe(false);
  });
});
