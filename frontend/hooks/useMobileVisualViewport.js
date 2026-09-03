"use client";

import { useEffect, useRef, useState } from "react";

const MOBILE_BREAKPOINT = "(max-width: 860px)";
const MIN_KEYBOARD_PX = 100;
const KEYBOARD_VIEWPORT_RATIO = 0.18;

function isEditable(element) {
  return element instanceof HTMLElement && (
    element.matches("input, textarea, select") || element.isContentEditable
  );
}

function readViewport() {
  const viewport = window.visualViewport;
  return {
    height: Math.round(viewport?.height || window.innerHeight),
    offsetTop: Math.round(viewport?.offsetTop || 0),
    width: Math.round(viewport?.width || window.innerWidth),
  };
}

export function useMobileVisualViewport(active) {
  const [state, setState] = useState(() => ({ height: 0, offsetTop: 0, width: 0, keyboardOpen: false }));
  const layoutHeightRef = useRef(0);

  useEffect(() => {
    const media = window.matchMedia(MOBILE_BREAKPOINT);
    const viewport = window.visualViewport;
    let frame = 0;
    const update = () => {
      frame = 0;
      const next = readViewport();
      const focused = isEditable(document.activeElement);
      const currentLayoutHeight = Math.max(
        window.innerHeight,
        document.documentElement.clientHeight,
        next.height + next.offsetTop,
      );
      if (!active || !media.matches || !focused || !layoutHeightRef.current) {
        layoutHeightRef.current = currentLayoutHeight;
      } else {
        layoutHeightRef.current = Math.max(layoutHeightRef.current, currentLayoutHeight);
      }
      const occludedHeight = layoutHeightRef.current - next.height;
      const keyboardOpen = Boolean(
        active && media.matches && focused
        && occludedHeight >= Math.max(MIN_KEYBOARD_PX, layoutHeightRef.current * KEYBOARD_VIEWPORT_RATIO)
      );
      const value = { ...next, keyboardOpen };
      setState((current) => (
        current.height === value.height && current.offsetTop === value.offsetTop
        && current.width === value.width && current.keyboardOpen === value.keyboardOpen
          ? current : value
      ));
    };
    const scheduleUpdate = () => {
      if (!frame) frame = window.requestAnimationFrame(update);
    };
    const resetLayoutHeight = () => {
      layoutHeightRef.current = 0;
      scheduleUpdate();
    };
    update();
    viewport?.addEventListener("resize", scheduleUpdate);
    viewport?.addEventListener("scroll", scheduleUpdate);
    window.addEventListener("resize", scheduleUpdate);
    window.addEventListener("orientationchange", resetLayoutHeight);
    document.addEventListener("focusin", scheduleUpdate);
    document.addEventListener("focusout", scheduleUpdate);
    media.addEventListener("change", resetLayoutHeight);
    return () => {
      if (frame) window.cancelAnimationFrame(frame);
      viewport?.removeEventListener("resize", scheduleUpdate);
      viewport?.removeEventListener("scroll", scheduleUpdate);
      window.removeEventListener("resize", scheduleUpdate);
      window.removeEventListener("orientationchange", resetLayoutHeight);
      document.removeEventListener("focusin", scheduleUpdate);
      document.removeEventListener("focusout", scheduleUpdate);
      media.removeEventListener("change", resetLayoutHeight);
    };
  }, [active]);

  return state;
}
