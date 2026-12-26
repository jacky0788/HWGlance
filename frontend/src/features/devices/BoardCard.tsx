// 主機板（含水冷頭、電源、其他）：左邊溫度、右邊有在轉的風扇，兩張小表並排；放不下就上下排。
import { CircuitBoard, Droplets, Thermometer, Zap } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Card } from "../../components/Card";
import { temp, tempExact } from "../../lib/format";
import { useUnit } from "../../lib/prefs";
import type { Device, Fan, Temp } from "../../types";

const LOOKS: Partial<Record<Device["kind"], { icon: LucideIcon; title: string }>> = {
  board: { icon: CircuitBoard, title: "主機板" },
  cooler: { icon: Droplets, title: "水冷" },
  psu: { icon: Zap, title: "電源" },
};

function Temps({ temps }: { temps: Temp[] }) {
  const unit = useUnit();
  return (
    <table className="sheet self-start text-sm">
      <thead>
        <tr><th scope="col">溫度</th><th scope="col" className="n">現在</th><th scope="col" className="n">最高</th></tr>
      </thead>
      <tbody>
        {temps.map((t) => (
          <tr key={t.id} className={`level-${t.level}`} title={`${temp(t.warm, unit)} 起算偏高、${temp(t.hot, unit)} 起算過熱`}>
            <th scope="row" className="text-fg-muted">{t.label}</th>
            <td className="n font-semibold text-(--level)">{temp(t.value, unit)}</td>
            <td className="n text-xs text-fg-subtle" title={tempExact(t.max, unit)}>{temp(t.max, unit)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Fans({ fans }: { fans: Fan[] }) {
  return (
    <table className="sheet self-start text-sm">
      <thead>
        <tr><th scope="col">風扇</th><th scope="col" className="n">轉速 RPM</th><th scope="col" className="n">輸出</th></tr>
      </thead>
      <tbody>
        {fans.map((f) => (
          <tr key={f.id}>
            <th scope="row" className="text-fg-muted">{f.label}</th>
            <td className="n font-semibold">{f.value == null ? "—" : f.value.toLocaleString("zh-TW")}</td>
            <td className="n text-xs text-fg-subtle">{f.percent != null ? `${f.percent}%` : "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function BoardCard({ device, onOpen }: { device: Device; onOpen: (id: string) => void }) {
  const look = LOOKS[device.kind];
  return (
    <Card kind={device.kind} icon={look?.icon ?? Thermometer} title={look?.title ?? device.name}
      sub={look ? device.name : device.sub} onOpen={() => onOpen(device.id)}>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,12rem),1fr))] gap-x-8 gap-y-3">
        <div className="flex flex-col gap-3">
          {device.temps.length > 0 ? <Temps temps={device.temps} /> : (
            <p className="m-0 text-sm text-fg-muted">
              {device.kind === "board"
                ? "沒有讀到主機板的溫度：桌機要 PawnIO 驅動＋系統管理員；筆電通常沒有這種感測器"
                : "沒有溫度感測器"}
            </p>
          )}
          {device.unplugged > 0 ? (
            <p className="mt-auto mb-0 text-xs text-fg-subtle">另有 {device.unplugged} 個風扇接頭沒接（或從沒轉過）</p>
          ) : null}
        </div>
        {device.fans.length > 0 ? <Fans fans={device.fans} /> : null}
      </div>
    </Card>
  );
}
