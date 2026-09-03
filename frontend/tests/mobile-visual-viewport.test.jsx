import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useMobileVisualViewport } from "@/hooks/useMobileVisualViewport";

class MockVisualViewport extends EventTarget {
  constructor() {
    super();
    this.height = 844;
    this.width = 390;
    this.offsetTop = 0;
  }
}

describe("mobile visual viewport", () => {
  let viewport;
  let frameCallbacks;

  beforeEach(() => {
    viewport = new MockVisualViewport();
    frameCallbacks = [];
    Object.defineProperty(window, "visualViewport", { configurable: true, value: viewport });
    Object.defineProperty(window, "innerHeight", { configurable: true, writable: true, value: 844 });
    Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: 390 });
    Object.defineProperty(document.documentElement, "clientHeight", { configurable: true, value: 844 });
    window.matchMedia = vi.fn(() => ({
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    window.requestAnimationFrame = vi.fn((callback) => {
      frameCallbacks.push(callback);
      return frameCallbacks.length;
    });
    window.cancelAnimationFrame = vi.fn();
  });

  afterEach(() => {
    document.body.innerHTML = "";
    vi.restoreAllMocks();
  });

  function flushFrame() {
    const callbacks = frameCallbacks.splice(0);
    callbacks.forEach((callback) => callback());
  }

  it("confirms the keyboard from focus plus a substantial viewport reduction", () => {
    const textarea = document.createElement("textarea");
    document.body.append(textarea);
    const { result } = renderHook(() => useMobileVisualViewport(true));

    act(() => {
      textarea.focus();
      flushFrame();
      viewport.height = 500;
      viewport.offsetTop = 24;
      viewport.dispatchEvent(new Event("resize"));
      viewport.dispatchEvent(new Event("scroll"));
      flushFrame();
    });

    expect(result.current).toEqual({ height: 500, offsetTop: 24, width: 390, keyboardOpen: true });

    act(() => {
      viewport.height = 844;
      viewport.offsetTop = 0;
      viewport.dispatchEvent(new Event("resize"));
      flushFrame();
    });
    expect(result.current.keyboardOpen).toBe(false);
  });

  it("does not treat focus or small browser chrome changes alone as a keyboard", () => {
    const input = document.createElement("input");
    document.body.append(input);
    const { result } = renderHook(() => useMobileVisualViewport(true));
    act(() => {
      input.focus();
      viewport.height = 760;
      viewport.dispatchEvent(new Event("resize"));
      flushFrame();
    });
    expect(result.current.keyboardOpen).toBe(false);
  });

  it("uses the window resize fallback without Visual Viewport", () => {
    Object.defineProperty(window, "visualViewport", { configurable: true, value: undefined });
    const input = document.createElement("input");
    document.body.append(input);
    const { result } = renderHook(() => useMobileVisualViewport(true));
    act(() => {
      input.focus();
      window.innerHeight = 500;
      window.dispatchEvent(new Event("resize"));
      flushFrame();
    });
    expect(result.current.height).toBe(500);
    expect(result.current.keyboardOpen).toBe(true);
  });

  it("coalesces events and removes every viewport listener on unmount", () => {
    const add = vi.spyOn(viewport, "addEventListener");
    const remove = vi.spyOn(viewport, "removeEventListener");
    const { unmount } = renderHook(() => useMobileVisualViewport(true));
    act(() => {
      viewport.dispatchEvent(new Event("resize"));
      viewport.dispatchEvent(new Event("resize"));
      viewport.dispatchEvent(new Event("scroll"));
    });
    expect(window.requestAnimationFrame).toHaveBeenCalledTimes(1);
    unmount();
    expect(add).toHaveBeenCalledWith("resize", expect.any(Function));
    expect(add).toHaveBeenCalledWith("scroll", expect.any(Function));
    expect(remove).toHaveBeenCalledWith("resize", expect.any(Function));
    expect(remove).toHaveBeenCalledWith("scroll", expect.any(Function));
  });

});
