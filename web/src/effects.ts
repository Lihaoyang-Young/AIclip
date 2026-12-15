import type { CurvePoint, Effect } from "./api/contracts";

export const TRANSFORM_DEFAULTS: Record<string, number> = {
  scale: 1, position_x: 0, position_y: 0, opacity: 1,
  crop_left: 0, crop_right: 0, crop_top: 0, crop_bottom: 0,
};
export function parameter(effect: Effect | undefined, property: string, fallback: number): number {
  const params = effect?.params as Record<string, unknown> | undefined;
  return Number(params?.[property] ?? fallback);
}
export function sampleCurve(points: CurvePoint[], timeUs: number, fallback: number): number {
  if (!points.length) return fallback;
  if (timeUs <= points[0].time_us) return points[0].value;
  for (let i = 0; i + 1 < points.length; i++) {
    const left = points[i], right = points[i + 1];
    if (timeUs >= right.time_us) continue;
    let u = (timeUs - left.time_us) / (right.time_us - left.time_us);
    if (left.interpolation === "hold") u = 0;
    if (left.interpolation === "smoothstep") {
      const a = left.curve_start ?? 0, b = left.curve_end ?? 1;
      const smooth = (x: number) => x * x * (3 - 2 * x);
      u = (smooth(a + (b - a) * u) - smooth(a)) / (smooth(b) - smooth(a));
    }
    return left.value + (right.value - left.value) * u;
  }
  return points[points.length - 1].value;
}
export function effectValues(effects: Effect[] | undefined, timeUs: number): Record<string, number> {
  const values: Record<string, number> = { ...TRANSFORM_DEFAULTS, gain: 1 };
  for (const effect of effects ?? []) {
    for (const property of Object.keys(effect.registry_id === "volume" ? { gain: 1 } : TRANSFORM_DEFAULTS)) {
      if (!["transform", "volume"].includes(effect.registry_id)) continue;
      values[property] = sampleCurve((effect.keyframes ?? []).filter((p) => p.property === property),
        timeUs, parameter(effect, property, values[property]));
    }
    if (effect.registry_id === "fade_in" || effect.registry_id === "fade_out") {
      const start = parameter(effect, "start_us", 0);
      const duration = parameter(effect, "duration_us", 1_000_000);
      const u = Math.min(1, Math.max(0, (timeUs - start) / duration));
      values.opacity *= effect.registry_id === "fade_in" ? u : 1 - u;
    }
  }
  return values;
}
