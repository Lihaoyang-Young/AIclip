import { describe, expect, it } from "vitest";
import { effectValues, sampleCurve } from "./effects";
import type { CurvePoint } from "./api/contracts";

describe("DU06 deterministic curves", () => {
  it.each(["linear", "hold", "smoothstep"] as const)("samples %s fixed vectors and sub-domain", (interpolation) => {
    const points: CurvePoint[] = [
      { property: "opacity", time_us: 0, value: 0, interpolation, curve_start: 0, curve_end: 1 },
      { property: "opacity", time_us: 4_000_000, value: 1, interpolation: "linear", curve_start: 0, curve_end: 1 },
    ];
    expect(sampleCurve(points, 1_000_000, -1)).toBe({ linear: 0.25, hold: 0, smoothstep: 0.15625 }[interpolation]);
    expect(sampleCurve(points, -1, -1)).toBe(0);
    expect(sampleCurve(points, 4_000_000, -1)).toBe(1);
    const trim: CurvePoint[] = [
      { property: "opacity", time_us: 0, value: interpolation === "hold" ? 0 : interpolation === "linear" ? 0.25 : 0.15625,
        interpolation, curve_start: 0.25, curve_end: 0.75 },
      { property: "opacity", time_us: 2_000_000, value: interpolation === "hold" ? 0 : interpolation === "linear" ? 0.75 : 0.84375,
        interpolation: "linear", curve_start: 0, curve_end: 1 },
    ];
    for (let t = 0; t <= 2_000_000; t += 125_000) {
      expect(sampleCurve(trim, t, -1)).toBeCloseTo(sampleCurve(points, t + 1_000_000, -1), 12);
    }
  });
  it("has explicit defaults and immediate fades", () => {
    expect(effectValues([], 0).opacity).toBe(1);
    expect(effectValues([{ registry_id: "fade_in", version: 1, params: {
      start_us: 1_000_000, duration_us: 2_000_000,
    }, keyframes: [] }], 2_000_000).opacity).toBe(0.5);
  });
  it("evaluates audio fades by clip-local time for immediate preview gain", () => {
    const effects = [
      { registry_id: "volume" as const, version: 1 as const, params: {}, keyframes: [
        { property: "gain", time_us: 0, value: 1, interpolation: "linear" as const, curve_start: 0, curve_end: 1 },
        { property: "gain", time_us: 2_000_000, value: 0.5, interpolation: "linear" as const, curve_start: 0, curve_end: 1 },
      ] },
      { registry_id: "fade_in" as const, version: 1 as const, params: { start_us: 0, duration_us: 500_000 }, keyframes: [] },
      { registry_id: "fade_out" as const, version: 1 as const, params: { start_us: 1_500_000, duration_us: 500_000 }, keyframes: [] },
    ];
    const at = (timeUs: number) => {
      const values = effectValues(effects, timeUs);
      return values.gain * values.opacity;
    };
    expect(at(0)).toBe(0);
    expect(at(250_000)).toBeCloseTo(0.9375 * 0.5, 10);
    expect(at(1_000_000)).toBeCloseTo(0.75, 10);
    expect(at(1_750_000)).toBeCloseTo(0.5625 * 0.5, 10);
    expect(at(2_000_000)).toBeCloseTo(0, 10);
  });
});
