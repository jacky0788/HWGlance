// 記憶體：用了幾成＋組成長條＋「釋放記憶體」（MemoryBreakdown，讀 /api/memory）；那個抓不到時退回只有用量條。
// 有的話再列每條 DIMM 的溫度；DDR4 大多沒有溫度感測器，說明寫在詳細資訊裡。
import { MemoryStick } from "lucide-react";
import { Card } from "../../components/Card";
import { Meter } from "../../components/Meter";
import { TempRow } from "../../components/Readout";
import type { Device } from "../../types";
import { MemoryBreakdown, useMemoryStatus } from "./MemoryBreakdown";

export function MemoryCard({ device, onOpen }: { device: Device; onOpen: (id: string) => void }) {
  const used = device.stats.find((s) => s.key === "used");
  const load = device.stats.find((s) => s.key === "load");
  const percent = load?.value ?? (used?.total ? (used.value / used.total) * 100 : null);
  const [status, refresh] = useMemoryStatus();
  return (
    <Card kind="memory" icon={MemoryStick} title={device.name} onOpen={() => onOpen(device.id)}
      sub={used?.total != null ? `共 ${used.total.toFixed(1)} GB` : undefined}>
      {percent != null ? (
        <>
          <p className="m-0 mb-1.5 flex items-baseline justify-between gap-3 num">
            <span className="text-sm text-fg-muted">
              已用 <span className="text-base font-semibold text-fg">{used ? used.value.toFixed(1) : "—"}</span>
              {used ? <span className="ml-1 text-xs text-fg-subtle">GB</span> : null}
            </span>
            <span className="text-base font-semibold">{Math.round(percent)}<span className="ml-0.5 text-xs font-normal text-fg-subtle">%</span></span>
          </p>
          {status == null ? <Meter percent={percent} label="記憶體使用率" /> : null}
        </>
      ) : (
        <p className="m-0 text-sm text-fg-muted">讀不到用量</p>
      )}
      {status != null ? <MemoryBreakdown status={status} refresh={refresh} /> : null}
      {device.temps.length > 0 ? <dl className="m-0 mt-3">{device.temps.map((t) => <TempRow key={t.id} t={t} />)}</dl> : null}
    </Card>
  );
}
