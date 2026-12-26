// 弧形溫度儀表（270°）。弧長跟溫度表同一把尺（lib/heat.ts）：弧外面的黃線、紅線是偏高、過熱開始的地方。
import type { Level } from "../types";
import { temp, tempExact } from "../lib/format";
import { HOT_AT, LEVEL_TEXT, WARM_AT, heat } from "../lib/heat";
import { useUnit } from "../lib/prefs";

const R = 40;
const CIRCUMFERENCE = 2 * Math.PI * R;
const ARC = CIRCUMFERENCE * 0.75;
const LINE_R = 47;
const LINE_CIRCUMFERENCE = 2 * Math.PI * LINE_R;
const LINE_ARC = LINE_CIRCUMFERENCE * 0.75;

interface Props {
  value: number | null;
  level: Level;
  label: string; // 給螢幕報讀：CPU、GPU
  warm: number;
  hot: number;
}

function Limit({ from, to, className }: { from: number; to: number; className: string }) {
  return (
    <circle cx="50" cy="50" r={LINE_R} className={className} strokeWidth={2} transform="rotate(135 50 50)"
      strokeDasharray={`0 ${LINE_ARC * from} ${LINE_ARC * (to - from)} ${LINE_CIRCUMFERENCE}`} />
  );
}

export function TempGauge({ value, level, label, warm, hot }: Props) {
  const unit = useUnit();
  const fraction = heat(value, warm, hot) ?? 0;
  return (
    <svg viewBox="0 0 100 92" className={`level-${level} block w-full h-auto`} role="img"
      aria-label={`${label} ${tempExact(value, unit)}，${LEVEL_TEXT[level]}`}>
      <circle cx="50" cy="50" r={R} className="gauge-track" strokeWidth={8}
        strokeDasharray={`${ARC} ${CIRCUMFERENCE}`} transform="rotate(135 50 50)" />
      <Limit from={WARM_AT} to={HOT_AT} className="gauge-warm" />
      <Limit from={HOT_AT} to={1} className="gauge-hot" />
      <circle cx="50" cy="50" r={R} className="gauge-value" strokeWidth={8}
        strokeDasharray={`${ARC * fraction} ${CIRCUMFERENCE}`} transform="rotate(135 50 50)" />
      <text x="50" y="57" textAnchor="middle" fontSize={25} className="gauge-number">{temp(value, unit)}</text>
      <text x="50" y="74" textAnchor="middle" fontSize={10.5} className="gauge-label">{LEVEL_TEXT[level]}</text>
    </svg>
  );
}
