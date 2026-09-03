import { readFile } from "node:fs/promises";
import path from "node:path";
import { describe, expect, it } from "vitest";

describe("SmartCharging branding", () => {
  it("configures the shared component to render the sized decorative logo", async () => {
    const component = await readFile(path.join(process.cwd(), "components/BrandLogo.js"), "utf8");

    expect(component).toContain('src="/favicon_logo.svg"');
    expect(component).toContain("className={className}");
    expect(component).toContain("width={size}");
    expect(component).toContain("height={size}");
    expect(component).toContain('alt=""');
    expect(component).toContain('aria-hidden="true"');
  });

  it("declares the SVG as the root favicon and serves it from public", async () => {
    const [layoutSource, favicon] = await Promise.all([
      readFile(path.join(process.cwd(), "app/layout.js"), "utf8"),
      readFile(path.join(process.cwd(), "public/favicon_logo.svg"), "utf8"),
    ]);

    expect(layoutSource).toContain('url: "/favicon_logo.svg"');
    expect(layoutSource).toContain('type: "image/svg+xml"');
    expect(layoutSource).toContain('shortcut: "/favicon_logo.svg"');
    expect(favicon).toMatch(/^<svg\b/);
  });
});
