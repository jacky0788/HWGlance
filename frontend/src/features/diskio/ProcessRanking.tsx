import { Segmented } from "../../components/Segmented";
import type { DiskIoRange, DiskIoStatus } from "../../types";
import { CATEGORY_LABEL, DISK_IO_LEVEL, ignoreButton as button, ioAmount, levelBadgeClass, ranges, tagClass } from "./display";
import { useIgnoreToggle } from "./useIgnoreToggle";

const labels = { sustained: "持續寫入", idle: "閒置時也在寫", system: "系統" };

export function ProcessRanking({ rows, source, range, onRange, ignored: savedIgnore, onSaved, pending, error }: {
  rows: DiskIoStatus["processes"];
  source?: DiskIoStatus["processSource"];
  range: DiskIoRange;
  onRange: (range: DiskIoRange) => void;
  ignored: string[] | null;
  onSaved: (ignore: string[]) => void;
  pending: boolean;
  error: string | null;
}) {
  const { saving, saveError, toggle } = useIgnoreToggle(onSaved);

  return (
    <section className="rounded-2xl border border-line bg-surface p-4">
      <header className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <h3 className="m-0 text-sm font-semibold">誰在寫</h3>
        <Segmented value={range} label="讀寫統計範圍" options={[...ranges]} onChange={onRange} />
      </header>
      <p className="my-2 text-xs text-fg-subtle">{source === "disk"
        ? "程式的數字是真的讀寫硬碟的量，不含程式之間傳資料；無法辨別是哪一顆硬碟。讀取不耗 SSD 壽命。"
        : "程式的數字是邏輯讀寫量，可能包含快取、管線或網路，無法辨別寫到哪一顆硬碟。讀取不耗 SSD 壽命。"}</p>
      {saveError ? <p role="alert" className="text-sm text-hot">{saveError}</p> : null}
      {pending || !rows.length ? (
        <p className="my-3 text-sm text-fg-muted" role="status">{pending ? (error ?? "正在讀取這段時間的排行…") : "這段時間沒有程式讀寫資料。"}</p>
      ) : (
        <ol className="m-0 list-none divide-y divide-line border-t border-line p-0">
          {rows.map((row) => {
            const system = row.flags.includes("system");
            const ignored = savedIgnore?.includes(row.exe.toLowerCase()) ?? row.flags.includes("ignored");
            const level = DISK_IO_LEVEL[row.level];
            return (
              <li key={row.key} className="space-y-1.5 py-3">
                <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                  <strong className="min-w-0 text-sm font-semibold wrap-anywhere">{row.name}</strong>
                  <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-xs num">
                    <span>寫入 {ioAmount(row.write)}</span>
                    <span className="text-fg-muted">讀取 {ioAmount(row.read)}</span>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
                  {!ignored && row.level !== "ok" ? <span className={`${level.style} ${levelBadgeClass}`}>{level.label}</span> : null}
                  {row.category ? <span className={tagClass}>{CATEGORY_LABEL[row.category]}</span> : null}
                  {row.flags.map((flag) => flag in labels
                    ? <span key={flag} className={tagClass}>{labels[flag as keyof typeof labels]}</span>
                    : null)}
                  {ignored ? <span className={tagClass}>已停止提醒</span> : null}
                  {!system && row.exe ? (
                    <button type="button" disabled={saving} aria-label={`${row.name}：${ignored ? "恢復提醒" : "不再提醒"}`}
                      className={button} onClick={() => void toggle(row.exe, ignored)}>
                      {ignored ? "恢復提醒" : "不再提醒"}
                    </button>
                  ) : null}
                </div>
                {!ignored && row.reasons.length ? <p className="m-0 text-xs text-fg-subtle">{row.reasons.join("")}</p> : null}
                {row.pid === 4 || row.exe.toLowerCase() === "system" ? (
                  <p className="m-0 text-xs text-fg-subtle">快取寫回與對應檔案寫回會算在 System，無法辨別原本是哪個程式在寫。</p>
                ) : null}
                {row.known ? (
                  <details className="rounded-lg bg-surface-2 px-2.5 py-1.5 text-xs text-fg-muted">
                    <summary className="cursor-pointer text-accent">新聞上有類似案例・{row.known.date}</summary>
                    <p className="mb-1 mt-2">{row.known.title}。僅供比對。</p>
                    <p className="m-0">{row.known.advice}</p>
                  </details>
                ) : null}
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
