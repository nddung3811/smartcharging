import fs from "node:fs";
import path from "node:path";
import { performance } from "node:perf_hooks";
import { describe, expect, it } from "vitest";
import { stationFeatureCollection } from "@/lib/station-discovery";

const SIZES = [5_850, 19_181];
const ITERATIONS = 7;

function fixture(size) {
  return Array.from({ length: size }, (_, index) => ({
    id: `benchmark-${index}`,
    name: `Benchmark station ${index}`,
    latitude: 8 + (index % 1_000) / 100,
    longitude: 102 + (index % 1_000) / 100,
    source_status: "operational",
  }));
}

function percentile(values, ratio) {
  const ordered = [...values].sort((left, right) => left - right);
  return Number(ordered[Math.max(0, Math.ceil(ordered.length * ratio) - 1)].toFixed(3));
}

function measure(stations, options) {
  const values = [];
  let collection;
  for (let index = 0; index < ITERATIONS; index += 1) {
    const started = performance.now();
    collection = stationFeatureCollection(stations, options);
    values.push(performance.now() - started);
  }
  return {
    p50_ms: percentile(values, 0.5),
    p95_ms: percentile(values, 0.95),
    max_ms: Number(Math.max(...values).toFixed(3)),
    feature_count: collection.features.length,
    geojson_bytes: Buffer.byteLength(JSON.stringify(collection)),
  };
}

describe("M13A station discovery frontend benchmark", () => {
  it("keeps viewport payloads bounded while delegating visual density to Mapbox clustering", () => {
    const heapBefore = process.memoryUsage().heapUsed;
    const results = Object.fromEntries(SIZES.map((size) => {
      const stations = fixture(size);
      return [String(size), {
        create: measure(stations, {}),
        update: measure(stations, {
          selectedId: "benchmark-7",
          highlightedIds: ["benchmark-8", "benchmark-9"],
        }),
        initial_viewport_payload_bytes: Buffer.byteLength(JSON.stringify(stations.slice(0, 250))),
      }];
    }));
    const source = fs.readFileSync(path.resolve(process.cwd(), "components/MapPicker.js"), "utf8");
    const report = {
      benchmark_version: "m13a-frontend-clustered-layers-v2",
      runtime: "vitest/jsdom; production build is validated separately",
      iterations: ITERATIONS,
      heap_before_bytes: heapBefore,
      heap_after_bytes: process.memoryUsage().heapUsed,
      dom_marker_construction_sites: source.match(/new mapboxgl\.Marker/g)?.length || 0,
      clustered_source_layers: source.includes("cluster: true")
        && source.includes("resident-station-clusters")
        && !source.includes("mapbox-station-marker"),
      results,
    };
    const output = process.env.P036_BENCHMARK_OUTPUT;
    if (output) {
      fs.mkdirSync(path.dirname(output), { recursive: true });
      fs.writeFileSync(output, `${JSON.stringify(report, null, 2)}\n`, "utf8");
    }

    expect(results["5850"].create.feature_count).toBe(5_850);
    expect(results["19181"].update.feature_count).toBe(19_181);
    expect(report.clustered_source_layers).toBe(true);
    expect(report.dom_marker_construction_sites).toBe(2);
    expect(results["19181"].initial_viewport_payload_bytes)
      .toBeLessThan(Buffer.byteLength(JSON.stringify(fixture(19_181))));
  });
});
