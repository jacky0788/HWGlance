// 溫度離那個零件的上限多近。門檻每種硬體不一樣（機械硬碟 45° 就偏高、CPU 要到 80°），
// 換算到同一把尺上，「偏高」「過熱」的位置才會上下對齊，不同零件可以直接比。溫度表（HeatBar）與儀表（TempGauge）共用。
import type { CSSProperties } from "react";
import type { Level } from "../types";

const COOL = 20; // 尺的起點，大約是室溫（°C）
const OVER = 15; // 超過過熱門檻這麼多度就到底

export const WARM_AT = 0.6; // 偏高門檻在尺的 60%
export const HOT_AT = 0.8; // 過熱門檻在尺的 80%

/** 給 index.css 的 .heat-zone 畫黃區、紅區；放在表格最外層 */
export const heatVars = { "--warm-at": `${WARM_AT * 100}%`, "--hot-at": `${HOT_AT * 100}%` } as CSSProperties;

export const LEVEL_TEXT: Record<Level, string> = { ok: "正常", warm: "偏高", hot: "過熱", none: "讀不到" };

/** 在尺上的位置（0～1）。沒有值就是 null；本體還是舊版、沒給門檻時也是 null，畫面只是少了橫條 */
export function heat(value: number | null, warm: number, hot: number): number | null {
  if (value == null || warm == null || hot == null) return null;
  if (value >= hot) return Math.min(1, HOT_AT + ((value - hot) / OVER) * (1 - HOT_AT));
  if (value >= warm) return WARM_AT + ((value - warm) / (hot - warm)) * (HOT_AT - WARM_AT);
  return Math.max(0, ((value - COOL) / Math.max(1, warm - COOL)) * WARM_AT);
}
