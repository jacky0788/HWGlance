// CPU、GPU 的大卡：左邊弧形儀表（主溫度），右邊先是「用了幾成」的長條（負載、顯存），再來是其他數字；底下近 5 分鐘走勢。
// 沒有溫度的（內顯、少了驅動）不畫空的儀表，那個位置直接寫原因。
import { Cpu, Gpu } from "lucide-react";
import { Card } from "../../components/Card";
import { MeterRow, StatRow, TempRow, percentOf } from "../../components/Readout";
import { Sparkline } from "../../components/Sparkline";
import { TempGauge } from "../../components/TempGauge";
import type { Series } from "../../lib/useHistory";
import type { Device } from "../../types";

export function ChipCard({ device, series, onOpen }: { device: Device; series: Series; onOpen: (id: string) => void }) {
  const head = device.temps.find((t) => t.id === device.headline) ?? null;
  const others = device.temps.filter((t) => t !== head);
  const isCpu = device.kind === "cpu";
  const integrated = device.id.includes("integrated");
  const stats = device.stats.map((stat) => ({ stat, percent: percentOf(stat) }));
  const noTemp = isCpu ? "讀不到溫度：需要 PawnIO 驅動＋系統管理員"
    : integrated ? "內顯沒有自己的溫度：它跟 CPU 在同一顆晶片上，看 CPU 溫度就好"
      : "讀不到溫度：顯示卡驅動沒有回報";
  return (
    <Card kind={device.kind} icon={isCpu ? Cpu : Gpu} title={isCpu ? "CPU" : integrated ? "內顯" : "顯示卡"} sub={device.name}
      onOpen={() => onOpen(device.id)}>
      <div className="grid flex-1 grid-cols-[8rem_minmax(0,1fr)] content-between gap-x-5 gap-y-2">
        {head ? <TempGauge value={head.value} level={head.level} label={isCpu ? "CPU" : "GPU"} warm={head.warm} hot={head.hot} />
          : <p className="m-0 self-center text-xs text-fg-muted">{noTemp}</p>}
        <div className="min-w-0 self-center">
          <dl className="m-0 mb-1.5 grid grid-cols-[auto_minmax(0,1fr)_minmax(6.5rem,auto)] items-center gap-x-3 gap-y-1">
            {stats.map(({ stat, percent }) => percent == null ? null
              : <MeterRow key={stat.key} stat={stat} kind={device.kind} percent={percent} />)}
          </dl>
          {/* 放得下就兩欄、放不下一欄，不會變成三欄剩一個落單 */}
          <dl className="m-0 grid grid-cols-[repeat(auto-fit,minmax(min(100%,max(9rem,50%-0.75rem)),1fr))] gap-x-6">
            {stats.map(({ stat, percent }) => percent == null ? <StatRow key={stat.key} stat={stat} kind={device.kind} /> : null)}
            {others.map((t) => <TempRow key={t.id} t={t} />)}
          </dl>
        </div>
        {head ? <Sparkline values={series[head.id] ?? []} level={head.level} label="近 5 分鐘" /> : null}
      </div>
    </Card>
  );
}
