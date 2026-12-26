// 溫度表裡的橫條：越長離上限越近，伸進黃區是偏高、紅區是過熱（底色在 index.css 的 .heat-zone，位置算法在 lib/heat.ts）。
// 細的直線是 HWGlance 開啟以來到過的最高點。
import { heat } from "../lib/heat";

export function HeatBar({ value, max, warm, hot }: { value: number | null; max: number | null; warm: number; hot: number }) {
  const at = heat(value, warm, hot);
  const peak = heat(max, warm, hot);
  return (
    <span className="relative block h-2" aria-hidden>
      {at != null ? <span className="heat-fill" style={{ inlineSize: `${Math.max(1.5, at * 100)}%` }} /> : null}
      {peak != null ? <span className="heat-peak" style={{ insetInlineStart: `${peak * 100}%` }} /> : null}
    </span>
  );
}
