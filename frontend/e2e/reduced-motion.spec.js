import { expect, test } from "@playwright/test";
import { REQUEST_TEXT, resetProduct } from "./driver-helpers.js";

test("reduced-motion removes continuous loading pulse and smooth transcript motion", async ({ page, request }) => {
  await resetProduct(request);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/driver");
  await page.locator("#driver-message").fill(REQUEST_TEXT);
  await page.getByRole("button", { name: "Gửi tới P-036" }).click();
  await expect(page.getByText("Đang đánh giá mạng sạc…")).toBeVisible();

  const motion = await page.evaluate(() => {
    const status = [...document.querySelectorAll('[role="status"]')]
      .find((element) => element.textContent?.includes("Đang đánh giá mạng sạc"));
    const pulse = status?.firstElementChild;
    const transcript = status?.parentElement;
    return {
      prefersReduce: matchMedia("(prefers-reduced-motion: reduce)").matches,
      pulseAnimation: pulse ? getComputedStyle(pulse).animationName : null,
      transcriptScroll: transcript ? getComputedStyle(transcript).scrollBehavior : null,
    };
  });

  expect(motion.prefersReduce).toBe(true);
  expect(motion.pulseAnimation).toBe("none");
  expect(motion.transcriptScroll).toBe("auto");
  await expect(page.getByText("Đang đánh giá mạng sạc…")).toHaveCount(0, { timeout: 90_000 });
});
