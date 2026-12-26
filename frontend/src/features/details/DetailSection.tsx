// 詳細資訊視窗裡的一段：標題＋內容（溫度表、一般讀數、長條、排行、表格）。排版規則（SPEC D43）：
// 一個讀數一行；解釋名詞的話（note）收起來，按視窗右上角的「說明」才展開，滑過名稱也看得到；數字用一般字色，只有溫度照等級上色。
import { createContext, useContext } from "react";
import type { ReactNode } from "react";
import { HeatBar, HeatScale } from "../../components/HeatBar";
import { Meter } from "../../components/Meter";
import { number, temp, tempExact } from "../../lib/format";
import { heatVars } from "../../lib/heat";
import { MEASURE_ICONS } from "../../lib/measures";
import { useUnit } from "../../lib/prefs";
import type { DetailBars, DetailRanking, DetailRow, DetailSection, DetailTable, Unit } from "../../types";
import { RankingItem } from "./RankingItem";

/** 要不要展開說明（視窗標題列的開關） */
export const Explain = createContext(false);

const value = "num text-sm font-semibold whitespace-nowrap";
const small = "text-xs text-fg-subtle";

// 名稱：有說明的加一條虛線底線（滑過看得到），展開時說明寫在下一行
function Name({ label, note, info }: { label: string; note?: string; info?: string }) {
  const open = useContext(Explain);
  return (
    <>
      <span title={note} className={note && !open ? "cursor-help underline decoration-dotted decoration-line-strong underline-offset-4" : ""}>
        {label}
      </span>
      {info ? <span className={`ml-2 ${small}`}>{info}</span> : null}
      {note && open ? <span className={`block ${small}`}>{note}</span> : null}
    </>
  );
}

function shown(row: DetailRow, unit: Unit): string {
  if (typeof row.value !== "number") return row.value ?? "—";
  return row.temp ? tempExact(row.value, unit) : number(row.value);
}

function Value({ row }: { row: DetailRow }) {
  const unit = useUnit();
  return (
    <>
      {shown(row, unit)}
      {row.unit && !row.temp ? <span className={`ml-1 font-normal ${small}`}>{row.unit}</span> : null}
    </>
  );
}

/** 不會變的規格：名稱在上、值在下，排成一條，放不下就換行 */
export function Facts({ rows }: { rows: DetailRow[] }) {
  return (
    <dl className="m-0 flex flex-wrap gap-x-8 gap-y-2">
      {rows.map((row) => (
        <div key={row.label} className="min-w-0">
          <dt className={small}><Name label={row.label} note={row.note} /></dt>
          <dd className="m-0 num text-sm font-semibold">
            <Value row={row} />
            {row.info ? <span className={`ml-2 font-normal ${small}`}>{row.info}</span> : null}
          </dd>
        </div>
      ))}
    </dl>
  );
}

// 溫度表：跟監控頁的總覽同一把尺。有門檻才有橫條；沒有等級的（CCD 瞬間值）橫條是灰的
function Temps({ rows }: { rows: DetailRow[] }) {
  const unit = useUnit();
  const bars = rows.some((r) => r.warm != null);
  return (
    <table className="sheet table-fixed text-sm" style={heatVars}>
      <colgroup><col /><col className="w-16" />{bars ? <col className="w-[30%] max-[56rem]:w-[36%]" /> : null}<col className="w-[4.75rem]" /></colgroup>
      <thead>
        <tr>
          <th scope="col"><span className="sr-only">名稱</span></th>
          <th scope="col" className="n">現在</th>
          {bars ? <th scope="col" className="pe-0"><HeatScale /></th> : null}
          <th scope="col" className="n" title="HWGlance 開啟以來的最低溫與最高溫">最低～最高</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => {
          const v = typeof r.value === "number" ? r.value : null;
          return (
            <tr key={`${i}:${r.label}`} className={`level-${r.level ?? "none"}`}>
              <th scope="row" className="text-fg-muted"><Name label={r.label} note={r.note} info={r.info} /></th>
              <td className={`n font-semibold ${r.level ? "text-(--level)" : ""}`}>{tempExact(v, unit)}</td>
              {bars ? (
                <td className="heat-zone">
                  {r.warm != null && r.hot != null ? <HeatBar value={v} max={r.max ?? null} warm={r.warm} hot={r.hot} /> : null}
                </td>
              ) : null}
              <td className={`n ${small}`}>{temp(r.min, unit)}～{temp(r.max, unit)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

// 一般讀數，一個一行。meters：用了幾成的（負載、容量）中間畫一條
function Rows({ rows, meters }: { rows: DetailRow[]; meters: boolean }) {
  return (
    <dl className="m-0">
      {rows.map((row, i) => (
        // 名稱可能重複，key 要加上位置，不然 React 會把列搞混
        <div key={`${i}:${row.label}`} className="flex items-center gap-3 border-t border-line py-1 first:border-t-0">
          <dt className="min-w-0 flex-1 text-sm text-fg-muted"><Name label={row.label} note={row.note} info={row.info} /></dt>
          {meters && row.unit === "%" && typeof row.value === "number" ? (
            <dd className="m-0 w-[30%] shrink-0"><Meter percent={row.value} label={row.label} /></dd>
          ) : null}
          <dd className={`m-0 min-w-14 shrink-0 text-right ${value}`}><Value row={row} /></dd>
        </div>
      ))}
    </dl>
  );
}

const share = (v: number | null, max: number) => Math.min(100, Math.max(0, ((v ?? 0) / max) * 100));

// 各執行緒：一排直條，超過 16 個分兩排
function DenseBars({ bars }: { bars: DetailBars }) {
  const n = bars.items.length;
  const columns = n > 16 ? Math.ceil(n / 2) : n;
  return (
    <ul className="m-0 grid list-none gap-x-1 gap-y-2 p-0" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
      {bars.items.map((item, i) => (
        <li key={`${i}:${item.label}`} className="min-w-0 text-center text-[0.6875rem] leading-tight" title={`${item.label}：${number(item.value)}${bars.unit}`}>
          <span className="num">{number(item.value)}</span>
          <span aria-hidden className="my-0.5 flex h-8 items-end overflow-hidden rounded-sm bg-track">
            <span className="block w-full bg-(--kind) transition-[height] duration-500" style={{ height: `${share(item.value, bars.max)}%` }} />
          </span>
          <span className="text-fg-subtle">{item.label.replace("#", "")}</span>
        </li>
      ))}
    </ul>
  );
}

function Bars({ bars }: { bars: DetailBars }) {
  return (
    <div className="mt-2">
      <p className={`m-0 mb-1.5 ${small}`}>{bars.label}（{bars.unit}）</p>
      {bars.dense ? <DenseBars bars={bars} /> : (
        <ul className="m-0 grid list-none grid-cols-2 gap-x-6 gap-y-1.5 p-0">
          {bars.items.map((item, i) => (
            <li key={`${i}:${item.label}`} className={`min-w-0 text-xs ${item.value ? "" : "text-fg-subtle"}`}>
              <span className="mb-0.5 flex justify-between gap-2">
                <span className={`truncate ${item.value ? "text-fg-muted" : ""}`}>{item.label}</span>
                <span className="num">{number(item.value)}</span>
              </span>
              <Meter percent={share(item.value, bars.max)} label={item.label} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// 排行：名稱、佔總量的長條、用量；程式可以關的多一顆「關閉」（RankingItem）。
// 最下面的合計把排行補到等於整張卡的「已用」（SPEC D40）
function Ranking({ ranking }: { ranking: DetailRanking }) {
  return (
    <>
      <ol className="m-0 list-none p-0">
        {ranking.items.map((item, i) => (
          // 每秒重排，key 用 pid（確認到一半時跟著那個程式走）；沒有 pid 的照舊用位置＋名稱
          <RankingItem key={item.process ? `pid:${item.process.pid}` : `${i}:${item.label}`} item={item} />
        ))}
      </ol>
      {ranking.summary ? (
        <dl className="m-0 mt-1.5 border-t border-line-strong pt-1 text-sm">
          {ranking.summary.map((row, i, all) => {
            const total = i === all.length - 1;
            return (
              <div key={row.label} className="flex items-baseline justify-between gap-3 py-0.5">
                <dt className={`min-w-0 ${total ? "font-semibold" : "text-fg-muted"}`}><Name label={row.label} note={row.note} /></dt>
                <dd className={`m-0 num shrink-0 ${total ? "font-semibold" : ""}`}>
                  {number(row.value)}<span className={`ml-1 font-normal ${small}`}>{row.unit}</span>
                </dd>
              </div>
            );
          })}
        </dl>
      ) : null}
    </>
  );
}

const decimals = (v: number) => String(v).split(".")[1]?.length ?? 0;

const ABSENT = new Set(["沒接", "停轉", "（空）"]);

function Table({ table }: { table: DetailTable }) {
  const unit = useUnit();
  // 數字欄靠右、文字欄（廠牌、型號）靠左；整欄都沒有值的不列
  const columns = table.columns
    .map((c, i) => {
      const numbers = table.rows.map((r) => r.cells[i]).filter((v) => typeof v === "number");
      return { ...c, i, numeric: numbers.length > 0, digits: Math.max(0, ...numbers.map(decimals)) };
    })
    .filter((c) => table.rows.some((r) => r.cells[c.i] != null && r.cells[c.i] !== ""));
  return (
    <div className="overflow-x-auto">
      <table className="sheet text-sm">
        <thead>
          <tr>
            <th scope="col"><span className="sr-only">項目</span></th>
            {columns.map((c) => (
              <th key={c.label} scope="col" className={`align-bottom whitespace-nowrap ${c.numeric ? "n" : ""}`}>
                {c.label}{c.unit ? <span className="block text-[0.6875rem]">{c.temp ? `°${unit}` : c.unit}</span> : null}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((r, i) => (
            <tr key={`${i}:${r.label}`} className={r.cells.some((c) => typeof c === "string" && ABSENT.has(c)) ? "text-fg-subtle" : ""}>
              <th scope="row" className="whitespace-nowrap"><span className="opacity-80">{r.label}</span></th>
              {columns.map((c) => {
                const cell = r.cells[c.i];
                return (
                  <td key={c.label} className={c.numeric ? "n" : ""}>
                    {typeof cell !== "number" ? (cell ?? "—") : c.temp ? temp(cell, unit) : number(cell, c.digits)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Section({ section }: { section: DetailSection }) {
  const open = useContext(Explain);
  const Icon = section.measure ? MEASURE_ICONS[section.measure] : null;
  const total = section.ranking?.total;
  const rows = section.rows ?? [];
  // 有最低最高或等級的才是量到的溫度；警告溫度、降頻溫度是固定的門檻，跟一般讀數一樣列
  const measured = (r: DetailRow) => r.temp === true && (r.level != null || r.min != null || r.max != null);
  const temps = rows.filter(measured);
  const others = rows.filter((r) => !measured(r));
  const parts: ReactNode[] = [
    temps.length > 0 ? <Temps key="temps" rows={temps} /> : null,
    others.length > 0 ? (
      <div key="rows" className={temps.length > 0 ? "border-t border-line" : ""}>
        <Rows rows={others} meters={section.measure === "load" || section.measure === "data"} />
      </div>
    ) : null,
    section.bars ? <Bars key="bars" bars={section.bars} /> : null,
    section.ranking ? <Ranking key="ranking" ranking={section.ranking} /> : null,
    section.table ? <Table key="table" table={section.table} /> : null,
  ];
  return (
    <section className="min-w-0">
      <h3 className="m-0 mb-1 flex items-center gap-1.5 border-b border-line-strong pb-1 text-sm font-semibold">
        {Icon ? <Icon className="size-4 shrink-0 text-fg-subtle" aria-hidden /> : null}
        <span title={section.note} className={section.note && !open ? "cursor-help underline decoration-dotted decoration-line-strong underline-offset-4" : ""}>
          {section.title}
        </span>
        {total ? <span className={`ml-auto shrink-0 num font-normal ${small}`}>共 {number(total.value)} {total.unit}</span> : null}
      </h3>
      {section.info ? <p className={`m-0 my-1 ${small}`}>{section.info}</p> : null}
      {section.note && open ? <p className={`m-0 my-1 ${small}`}>{section.note}</p> : null}
      {parts}
    </section>
  );
}
