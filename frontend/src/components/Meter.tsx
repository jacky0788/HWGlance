// 「用了幾成」的長條（負載、顯存、硬碟容量…），顏色是那張卡片的種類色。溫度不用這個，用 HeatBar。
export function Meter({ percent, label }: { percent: number; label: string }) {
  const p = Math.min(100, Math.max(0, percent));
  return (
    <span role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(p)}
      className="block h-1.5 rounded-full bg-track overflow-hidden">
      <span className="block h-full rounded-full bg-(--kind) transition-[width] duration-500" style={{ width: `${p}%` }} />
    </span>
  );
}
