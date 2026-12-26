// 數值量的是什麼 → 圖示，監控頁的卡片與詳細資訊共用。只有圖示、不分顏色（SPEC D42、D43）。
import { Activity, ArrowLeftRight, Fan, Gauge, Info, Layers, Thermometer, Zap } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { Measure } from "../types";

export type MeasureOrNone = Measure | "none";

export const MEASURE_ICONS: Record<MeasureOrNone, LucideIcon> = {
  temp: Thermometer, load: Activity, clock: Gauge, power: Zap, fan: Fan, data: Layers, flow: ArrowLeftRight, none: Info,
};

// 快照 stats 的 key（後端 normalize.py）→ 量的是什麼
const STAT_MEASURES: Record<string, Measure> = {
  load: "load", activity: "load", clock: "clock", power: "power", fan: "fan", vram: "data", used: "data", free: "data",
};

export function statMeasure(key: string): MeasureOrNone {
  return STAT_MEASURES[key] ?? "none";
}
