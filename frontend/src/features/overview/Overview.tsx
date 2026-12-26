// 溫度總覽：先用一句話說有沒有問題，再來是一張表，一個溫度一列。「一眼看出所有硬體的溫度」就靠它。
// 橫條是「離那個零件的上限多近」（lib/heat.ts），黃區、紅區上下對齊，不同零件可以直接比；點一列看那個硬體的詳細資訊。
import { CircleCheck, CircuitBoard, Cpu, Droplets, Flame, Gpu, HardDrive, MemoryStick, Thermometer, TriangleAlert, Zap } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { HeatBar } from "../../components/HeatBar";
import { RowName } from "../../components/RowName";
import { temp, tempExact } from "../../lib/format";
import { LEVEL_TEXT, heat, heatVars } from "../../lib/heat";
import { useUnit } from "../../lib/prefs";
import type { Kind, Tile } from "../../types";

const ICONS: Partial<Record<Kind, LucideIcon>> = {
  cpu: Cpu, gpu: Gpu, board: CircuitBoard, cooler: Droplets, memory: MemoryStick, storage: HardDrive, psu: Zap,
};
const STATE_ICONS = { ok: CircleCheck, warm: TriangleAlert, hot: Flame };
const HEADLINE_ROWS = 3; // 那一句話大約佔表格的幾列高

function Headline({ tiles }: { tiles: Tile[] }) {
  const unit = useUnit();
  const state = tiles.some((t) => t.level === "hot") ? "hot" : tiles.some((t) => t.level === "warm") ? "warm" : "ok";
  const Icon = STATE_ICONS[state];
  const missing = tiles.filter((t) => t.level === "none").length;
  const over = tiles.filter((t) => t.level === state)
    .sort((a, b) => (heat(b.value, b.warm, b.hot) ?? 0) - (heat(a.value, a.warm, a.hot) ?? 0));
  const title = state !== "ok" ? `${over.length} 個溫度${LEVEL_TEXT[state]}`
    : missing > 0 ? `${missing} 個溫度暫時讀不到，其他正常` : "溫度全部正常";
  const names = over.slice(0, 2)
    .map((t) => `${t.label} ${temp(t.value, unit)}（${temp(state === "hot" ? t.hot : t.warm, unit)} 起算${LEVEL_TEXT[state]}）`).join("、");
  const warm = state === "hot" ? tiles.filter((t) => t.level === "warm").length : 0;
  return (
    <div className={`level-${state} flex items-start gap-2.5 pb-3`}>
      <Icon className="mt-0.5 size-6 shrink-0 text-(--level)" aria-hidden />
      <div className="min-w-0">
        <h2 id="overview-title" className="m-0 text-xl font-semibold leading-tight text-(--level)">{title}</h2>
        <p className="m-0 mt-1 text-sm text-fg-muted">
          {state === "ok" ? "橫條越長，離那個零件的上限越近：碰到黃區是偏高，碰到紅區是過熱。" : `${names}${over.length > 2 ? " 等" : ""}${warm > 0 ? `，另有 ${warm} 個偏高` : ""}`}
        </p>
      </div>
    </div>
  );
}

function Row({ tile, onPick }: { tile: Tile; onPick: (deviceId: string) => void }) {
  const unit = useUnit();
  const Icon = ICONS[tile.kind] ?? Thermometer;
  return (
    <tr onClick={() => onPick(tile.device)} className={`kind-${tile.kind} level-${tile.level} cursor-pointer hover:bg-surface-2`}
      title={`${tile.label}（${tile.sub}）：${tempExact(tile.value, unit)}，開啟以來最高 ${tempExact(tile.max, unit)}。${temp(tile.warm, unit)} 起算偏高、${temp(tile.hot, unit)} 起算過熱`}>
      <th scope="row">
        <button type="button" aria-label={`${tile.label}（${tile.sub}）${LEVEL_TEXT[tile.level]}：詳細資訊`}
          className="flex w-full min-w-0 items-center gap-2 text-left cursor-pointer">
          <Icon className="size-4 shrink-0 text-(--kind)" aria-hidden />
          <RowName name={tile.label} sub={tile.sub} />
        </button>
      </th>
      <td className="n text-lg leading-none font-semibold text-(--level)">{temp(tile.value, unit)}</td>
      <td className="heat-zone"><HeatBar value={tile.value} max={tile.max} warm={tile.warm} hot={tile.hot} /></td>
      <td className="n text-xs text-fg-subtle">{temp(tile.max, unit)}</td>
    </tr>
  );
}

function HeatTable({ title, tiles, onPick }: { title: string; tiles: Tile[]; onPick: (deviceId: string) => void }) {
  return (
    <table className="sheet table-fixed text-sm" style={heatVars}>
      <colgroup><col /><col className="w-12" /><col className="w-[32%] max-[56rem]:w-[36%]" /><col className="w-10" /></colgroup>
      <thead>
        <tr>
          <th scope="col">{title}</th>
          <th scope="col" className="n">現在</th>
          <th scope="col" className="pe-0">
            <span className="grid grid-cols-[var(--warm-at)_1fr_1fr] text-center">
              <span>正常</span><span className="text-warm">偏高</span><span className="text-hot">過熱</span>
            </span>
          </th>
          <th scope="col" className="n" title="HWGlance 開啟以來的最高溫，橫條上用一條細線標出來">
            <span aria-hidden className="mr-1 inline-block h-2.5 w-0.5 bg-fg-subtle align-middle" />最高
          </th>
        </tr>
      </thead>
      <tbody>{tiles.map((t) => <Row key={t.id} tile={t} onPick={onPick} />)}</tbody>
    </table>
  );
}

// 左欄（上面還有那一句話）放主要零件、右欄放硬碟；兩邊差太多（例如十幾個零件配一顆硬碟）就照順序平分
function columns(tiles: Tile[]): { title: string; tiles: Tile[] }[] {
  const drives = tiles.filter((t) => t.kind === "storage");
  const parts = tiles.filter((t) => t.kind !== "storage");
  const gap = Math.abs(parts.length + HEADLINE_ROWS - drives.length);
  const split = Math.max(1, Math.ceil((tiles.length + HEADLINE_ROWS) / 2) - HEADLINE_ROWS);
  const pair = parts.length > 0 && drives.length > 0 && gap <= 4
    ? [{ title: "主要零件", tiles: parts }, { title: "硬碟", tiles: drives }]
    : [{ title: "零件", tiles: tiles.slice(0, split) }, { title: "零件", tiles: tiles.slice(split) }];
  return pair.filter((c) => c.tiles.length > 0);
}

export function Overview({ tiles, onPick }: { tiles: Tile[]; onPick: (deviceId: string) => void }) {
  if (tiles.length === 0) {
    return (
      <p className="m-0 rounded-xl border border-dashed border-line-strong px-4 py-6 text-sm text-fg-muted text-center">
        還沒有讀到任何溫度
      </p>
    );
  }
  return (
    <section aria-labelledby="overview-title" className="overview-cols rounded-xl border border-line bg-surface px-4 py-3">
      {columns(tiles).map((c, i) => (
        <div key={i} className="min-w-0">
          {i === 0 ? <Headline tiles={tiles} /> : null}
          <HeatTable title={c.title} tiles={c.tiles} onPick={onPick} />
        </div>
      ))}
    </section>
  );
}
