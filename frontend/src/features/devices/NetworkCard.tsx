// 網路：下載、上傳各一條，數字旁邊就是近 5 分鐘的走勢。讀的是網路卡實際收送的量（含區域網路），不是測速（SPEC D41）。
import { ArrowDown, ArrowUp, EthernetPort, Wifi } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Card } from "../../components/Card";
import { bits, bytes, fileSpeed, speed } from "../../lib/format";
import type { Series } from "../../lib/useHistory";
import type { NetworkStatus } from "../../types";

const FLOOR = 125_000; // 刻度最上面至少 1 Mbps，閒置時的零星流量才不會被放大成高峰

// 沒有值（null）的地方斷開；每一段都從底線畫起，填滿底下
function shapes(values: (number | null)[], top: number): { line: string; area: string } {
  let line = "";
  let area = "";
  let start: string | null = null;
  let x = "";
  values.forEach((v, i) => {
    if (v == null) {
      if (start != null) area += `L${x} 24Z`;
      start = null;
      return;
    }
    x = ((i / Math.max(1, values.length - 1)) * 100).toFixed(2);
    const y = (23.5 - (v / top) * 22).toFixed(2);
    if (start == null) area += `M${x} 24`;
    line += `${start == null ? "M" : "L"}${x} ${y}`;
    area += `L${x} ${y}`;
    start = x;
  });
  if (start != null) area += `L${x} 24Z`;
  return { line, area };
}

function Lane({ icon: Icon, label, value, values, top }: {
  icon: LucideIcon; label: string; value: number | null; values: (number | null)[]; top: number;
}) {
  const shown = speed(value);
  const { line, area } = shapes(values, top);
  return (
    <div className="flex flex-1 flex-col min-w-0">
      <p className="m-0 flex items-baseline gap-2 num">
        <span className="flex items-center gap-1 self-center text-sm text-fg-muted">
          <Icon className="size-3.5 shrink-0 text-(--kind)" aria-hidden />{label}
        </span>
        <span className="ml-auto text-xs text-fg-subtle" title="下載檔案時看到的單位">{fileSpeed(value)}</span>
        <span className="whitespace-nowrap">
          <span className="text-lg font-semibold leading-tight">{shown.value}</span>
          <span className="ml-1 text-xs text-fg-subtle">{shown.unit}</span>
        </span>
      </p>
      {/* 圖用絕對定位：SVG 不會照自己的長寬比把卡片撐高，而是填滿旁邊硬碟卡留下的高度 */}
      <div className="relative mt-0.5 min-h-8 flex-1 border-b border-line-strong">
        <svg viewBox="0 0 100 24" preserveAspectRatio="none" className="absolute inset-0 size-full" aria-hidden>
          <path d={area} fill="var(--kind)" opacity={0.22} />
          <path d={line} fill="none" stroke="var(--kind)" strokeWidth={1.5} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
        </svg>
      </div>
    </div>
  );
}

function linkText(link: number | null): string {
  if (link == null) return "";
  const shown = bits(link);
  return `，連線 ${shown.value} ${shown.unit}`;
}

export function NetworkCard({ status, series }: { status: NetworkStatus; series: Series }) {
  const { adapters } = status;
  const only = adapters.length === 1 ? adapters[0] : null;
  const wifi = adapters.length > 0 && adapters.every((a) => a.wifi);
  const down = series["network#down"] ?? [];
  const up = series["network#up"] ?? [];
  const highest = Math.max(0, ...[...down, ...up].filter((v): v is number => v != null));
  const peak = speed(highest);
  return (
    <Card kind="network" icon={wifi ? Wifi : EthernetPort} title="網路"
      sub={only ? `${only.name}${linkText(only.link)}` : adapters.length > 1 ? `${adapters.length} 張網路卡合計` : undefined}>
      {adapters.length === 0 ? (
        <p className="m-0 text-sm text-fg-muted">沒有連線的網路卡</p>
      ) : (
        <>
          <div className="flex flex-1 flex-col gap-2">
            <Lane icon={ArrowDown} label="下載" value={status.down} values={down} top={Math.max(FLOOR, highest)} />
            <Lane icon={ArrowUp} label="上傳" value={status.up} values={up} top={Math.max(FLOOR, highest)} />
          </div>
          <p className="m-0 mt-1 flex justify-between text-xs text-fg-subtle num" title="兩張圖同一個刻度，高度可以直接比">
            <span>近 5 分鐘</span>
            <span>最高 {peak.value} {peak.unit}</span>
          </p>
          {adapters.length > 1 ? (
            <ul className="mt-2 mb-0 p-0 list-none">
              {adapters.map((a, i) => (
                <li key={`${a.name}${i}`} title={`${a.model}${linkText(a.link)}`}
                  className="flex items-baseline justify-between gap-3 py-1 border-t border-line text-xs">
                  <span className="text-fg-muted truncate">{a.name}</span>
                  <span className="num shrink-0">
                    ↓ {speed(a.down).value} {speed(a.down).unit}　↑ {speed(a.up).value} {speed(a.up).unit}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </>
      )}
      <p className="mt-2 mb-0 border-t border-line pt-2 flex justify-between gap-3 text-xs text-fg-subtle num"
        title="目前實際用掉的量（含區域網路），不是測速">
        <span>開啟以來</span>
        <span>↓ {bytes(status.totalDown)}　↑ {bytes(status.totalUp)}</span>
      </p>
    </Card>
  );
}
