// 卡片裡的一列數值：圖示＋名稱在左、數字在右。數字一律用一般字色，只有溫度照等級上色（SPEC D42）。
// 外層是 <dl>；MeterRow 用三欄的格線（名稱｜長條｜數字），同一個 dl 裡的長條才會等長。
import { Thermometer } from "lucide-react";
import { stat as showStat, temp, tempExact } from "../lib/format";
import { MEASURE_ICONS, statMeasure } from "../lib/measures";
import { useUnit } from "../lib/prefs";
import type { Kind, Stat, Temp } from "../types";
import { Meter } from "./Meter";

const label = "flex items-center gap-1.5 text-sm text-fg-muted min-w-0";
const icon = "size-3.5 shrink-0 text-fg-subtle";
const row = "flex items-center justify-between gap-2 border-t border-line py-1 min-w-0";

/** 有上限的數值佔幾 %（負載、顯存）；沒有上限的（時脈、功耗）是 null */
export function percentOf(stat: Stat): number | null {
  if (stat.unit === "%") return stat.value;
  return stat.total ? (stat.value / stat.total) * 100 : null;
}

export function MeterRow({ stat, kind, percent }: { stat: Stat; kind: Kind; percent: number }) {
  const shown = showStat(stat, kind);
  const Icon = MEASURE_ICONS[statMeasure(stat.key)];
  return (
    <div className="contents">
      <dt className={label}><Icon className={icon} aria-hidden />{stat.label}</dt>
      <dd className="m-0"><Meter percent={percent} label={stat.label} /></dd>
      <dd className="m-0 num text-right whitespace-nowrap">
        <span className="font-semibold">{shown.value}</span>
        <span className="ml-1 text-xs text-fg-subtle">{shown.unit}</span>
      </dd>
    </div>
  );
}

export function StatRow({ stat, kind }: { stat: Stat; kind: Kind }) {
  const shown = showStat(stat, kind);
  const Icon = MEASURE_ICONS[statMeasure(stat.key)];
  return (
    <div className={row}>
      <dt className={label}><Icon className={icon} aria-hidden /><span className="truncate">{stat.label}</span></dt>
      <dd className="m-0 num text-sm whitespace-nowrap">
        <span className="font-semibold">{shown.value}</span>
        <span className="ml-1 text-xs text-fg-subtle">{shown.unit}{shown.note ? `・${shown.note}` : ""}</span>
      </dd>
    </div>
  );
}

export function TempRow({ t }: { t: Temp }) {
  const unit = useUnit();
  return (
    <div className={`level-${t.level} ${row}`}
      title={`最低 ${tempExact(t.min, unit)}、最高 ${tempExact(t.max, unit)}；${temp(t.warm, unit)} 起算偏高`}>
      <dt className={label}><Thermometer className={icon} aria-hidden /><span className="truncate">{t.label}</span></dt>
      <dd className="m-0 num text-sm font-semibold text-(--level)">{temp(t.value, unit)}</dd>
    </div>
  );
}
