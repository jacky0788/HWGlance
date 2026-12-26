// 頁首：先用一句話說寫入有沒有太多，要注意的程式、硬碟、定期大量寫入集中成一張清單，一件事一列（SPEC D44）。
// 原因只寫在這裡；下面的表格只放數字與標籤，不重複。
import { CircleCheck, CircleSlash, Flame, Hourglass, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { ExplainButton, Name } from "../../components/Explain";
import { clockTime, hm } from "../../lib/format";
import type { DiskIoLevel, DiskIoProcess, DiskIoStatus } from "../../types";
import { DISK_IO_LEVEL, ignoreButton, ioAmount, levelBadgeClass, reasonOf, short } from "./display";
import type { IgnoreList } from "./useIgnoreToggle";

const HEADLINES = {
  ok: { icon: CircleCheck, style: "level-ok", title: "寫入量都正常" },
  warn: { icon: TriangleAlert, style: "level-warm", title: "寫入偏多" },
  hot: { icon: Flame, style: "level-hot", title: "寫入太多" },
  collecting: { icon: Hourglass, style: "level-none", title: "收集中" },
  unavailable: { icon: CircleSlash, style: "level-none", title: "讀不到硬碟讀寫" },
};
const PERIODIC = "今天同一個程式好幾次在短時間內寫很多、間隔差不多，像排程的備份或同步。每次不長，但一天累積起來也會耗壽命。";
const ORDER = { hot: 0, warn: 1, ok: 2 };

interface Entry {
  key: string;
  level: DiskIoLevel;
  name: string;
  what?: ReactNode;
  text: string;
  exe?: string; // 可以「不再提醒」的才有
  known?: DiskIoProcess["known"];
}

/** 新聞上有類似案例：預設收起來，點開看是什麼、怎麼辦 */
export function NewsCase({ known }: { known: NonNullable<DiskIoProcess["known"]> }) {
  return (
    <details className="text-xs text-fg-muted">
      <summary className="w-fit cursor-pointer text-accent">新聞上有類似案例（{known.date}）</summary>
      <p className="m-0 mt-0.5">{known.title}。{known.advice}。僅供比對。</p>
    </details>
  );
}

function entries(status: DiskIoStatus, ignore: IgnoreList): Entry[] {
  const programs = (status.flagged ?? status.processes)
    .filter((row) => row.level !== "ok" && !ignore.has(row.exe, row.flags.includes("ignored")))
    .map((row): Entry => ({ key: `p:${row.key}`, level: row.level, name: row.name, what: "一直在寫", text: reasonOf(row), exe: row.exe, known: row.known }));
  const drives = status.disks
    .filter((disk) => disk.level === "warn" || disk.level === "hot")
    .map((disk): Entry => ({
      key: `d:${disk.id}`, level: disk.level as DiskIoLevel, name: disk.name,
      what: disk.situations.filter((s) => s.level !== "ok").map((s) => s.title).join("、"), text: disk.reasons.join(""),
    }));
  const periodic = (status.patterns ?? []).map((row): Entry => ({
    key: `r:${row.key}`, level: ignore.has(row.exe, row.ignored) ? "ok" : row.level, name: row.name,
    what: <Name label="定期大量寫入" note={PERIODIC} />, exe: row.exe,
    text: `今天 ${row.count} 次，每次約 ${ioAmount(row.eachBytes)}，大約每 ${row.intervalMinutes < 120 ? `${row.intervalMinutes} 分鐘` : `${short(row.intervalMinutes / 60)} 小時`}一次，最近一次 ${hm(row.last)}。`,
  }));
  return [...programs, ...drives, ...periodic].sort((a, b) => ORDER[a.level] - ORDER[b.level]);
}

function Item({ entry, ignore }: { entry: Entry; ignore: IgnoreList }) {
  const { exe } = entry;
  const ignored = exe != null && ignore.has(exe, entry.level === "ok");
  const badge = DISK_IO_LEVEL[entry.level];
  return (
    <li className="flex items-start gap-3 border-t border-line py-2">
      <span className="mt-0.5 w-13 shrink-0">
        {ignored ? <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs text-fg-subtle">不提醒</span>
          : <span className={`${badge.style} ${levelBadgeClass}`}>{badge.label}</span>}
      </span>
      <div className="min-w-0 flex-1">
        <p className="m-0 text-sm wrap-anywhere">
          <strong className="font-semibold">{entry.name}</strong>
          {entry.what ? <span className="ml-2 text-fg-muted">{entry.what}</span> : null}
        </p>
        <p className="m-0 text-xs text-fg-muted">{entry.text}</p>
        {entry.known ? <NewsCase known={entry.known} /> : null}
      </div>
      {exe ? (
        <button type="button" disabled={ignore.saving} aria-label={`${entry.name}：${ignored ? "恢復提醒" : "不再提醒"}`}
          className={ignoreButton} onClick={() => void ignore.toggle(exe, ignored)}>
          {ignored ? "恢復提醒" : "不再提醒"}
        </button>
      ) : null}
    </li>
  );
}

export function Verdict({ status, ignore, explain, onExplain }: {
  status: DiskIoStatus;
  ignore: IgnoreList;
  explain: boolean;
  onExplain: () => void;
}) {
  const items = entries(status, ignore);
  const worst = items[0]?.level ?? "ok"; // 剛按「不再提醒」的馬上不算，不用等下一次更新
  const state = worst !== "ok" ? worst : status.state;
  const { icon: Icon, style, title } = HEADLINES[state];
  const text = state === "ok" ? "沒有程式長時間大量寫入，也沒有 SSD 超過每天可以寫的量。"
    : status.state === "collecting" ? `已經收集 ${status.collectedMinutes}／60 分鐘，滿 60 分鐘才會判斷是不是一直在寫。` : null;
  return (
    <section aria-labelledby="diskio-title" className="rounded-xl border border-line bg-surface px-4 py-3">
      <header className={`${style} flex items-start gap-2.5`}>
        <Icon className="mt-0.5 size-6 shrink-0 text-(--level)" aria-hidden />
        <div className="min-w-0 flex-1">
          <h2 id="diskio-title" className="m-0 text-xl font-semibold leading-tight text-(--level)">{title}</h2>
          {text ? <p className="m-0 mt-1 text-sm text-fg-muted">{text}</p> : null}
        </div>
        {status.updated != null ? <span className="shrink-0 py-1 text-xs text-fg-subtle num max-[40rem]:hidden">最後更新 {clockTime(status.updated)}</span> : null}
        <ExplainButton open={explain} onToggle={onExplain} />
      </header>
      {ignore.error ? <p role="alert" className="m-0 mt-2 text-sm text-hot">{ignore.error}</p> : null}
      {items.length ? <ul className="m-0 mt-2.5 list-none p-0">{items.map((entry) => <Item key={entry.key} entry={entry} ignore={ignore} />)}</ul> : null}
    </section>
  );
}
