// 小折線圖：最近幾分鐘的走勢。沒有值（null）的地方斷開；上下範圍至少 10 度，免得雜訊被放大成波浪。
// 說明放左邊、線在右邊：外層是兩欄的格線時（CPU／GPU 卡）用 subgrid 對齊儀表與數值。
import { temp } from "../lib/format";
import { useUnit } from "../lib/prefs";
import type { Level } from "../types";

interface Props {
  values: (number | null)[];
  level: Level;
  minSpan?: number;
  label: string;
}

export function Sparkline({ values, level, minSpan = 10, label }: Props) {
  const unit = useUnit();
  const nums = values.filter((v): v is number => v != null);
  if (nums.length < 2) {
    return <p className="col-span-2 m-0 h-8 text-xs text-fg-subtle flex items-center">{label}：資料累積中</p>;
  }
  const lowest = Math.min(...nums);
  const highest = Math.max(...nums);
  let lo = lowest;
  let hi = highest;
  if (hi - lo < minSpan) {
    const mid = (hi + lo) / 2;
    lo = mid - minSpan / 2;
    hi = mid + minSpan / 2;
  }
  const n = values.length;
  let d = "";
  let pen = false;
  values.forEach((v, i) => {
    if (v == null) {
      pen = false;
      return;
    }
    const x = n === 1 ? 100 : (i / (n - 1)) * 100;
    const y = 22 - ((v - lo) / (hi - lo)) * 20;
    d += `${pen ? "L" : "M"}${x.toFixed(2)} ${y.toFixed(2)}`;
    pen = true;
  });
  return (
    <figure className={`level-${level} col-span-2 grid grid-cols-subgrid items-center m-0`}>
      <figcaption className="text-xs text-center text-fg-subtle num">
        {label}
        <span className="block text-fg-muted">{temp(lowest, unit)}～{temp(highest, unit)}</span>
      </figcaption>
      <svg viewBox="0 0 100 24" preserveAspectRatio="none" className="block w-full h-8" role="img"
        aria-label={`${label}：最低 ${temp(lowest, unit)}、最高 ${temp(highest, unit)}`}>
        <path d={d} fill="none" stroke="var(--deco)" strokeWidth={1.5} vectorEffect="non-scaling-stroke"
          strokeLinejoin="round" strokeLinecap="round" />
      </svg>
    </figure>
  );
}
