import { clockTime } from "../../lib/format";
import type { DiskIoStatus } from "../../types";
import { CATEGORY_LABEL, DISK_IO_LEVEL, ignoreButton, ioAmount, levelBadgeClass, tagClass } from "./display";
import { useIgnoreToggle } from "./useIgnoreToggle";

/** 定期大量寫入（SPEC D38）：每次只寫幾分鐘、1 小時的判斷看不出來，但一天好幾次（排程的備份、同步）。沒有就不顯示。 */
export function Patterns({ rows, ignored: savedIgnore, onSaved }: {
  rows: DiskIoStatus["patterns"];
  ignored: string[] | null;
  onSaved: (ignore: string[]) => void;
}) {
  const { saving, saveError, toggle } = useIgnoreToggle(onSaved);
  if (!rows.length) return null;
  return (
    <section className="rounded-2xl border border-line bg-surface p-4">
      <h3 className="m-0 text-sm font-semibold">定期大量寫入</h3>
      <p className="my-2 text-xs text-fg-subtle">今天同一個程式好幾次在短時間內寫很多、間隔差不多，像排程的備份或同步。每次不長，但一天累積起來也會耗壽命。</p>
      {saveError ? <p role="alert" className="text-sm text-hot">{saveError}</p> : null}
      <ol className="m-0 list-none divide-y divide-line border-t border-line p-0">
        {rows.map((row) => {
          const ignored = savedIgnore?.includes(row.exe.toLowerCase()) ?? row.ignored;
          const level = DISK_IO_LEVEL[row.level];
          return (
            <li key={row.key} className="space-y-1.5 py-3">
              <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                <strong className="min-w-0 text-sm font-semibold wrap-anywhere">{row.name}</strong>
                <span className="text-xs num text-fg-muted">
                  {row.count} 次・每次約 {ioAmount(row.eachBytes)}・約每 {row.intervalMinutes} 分鐘・最近一次 {clockTime(row.last)}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
                {!ignored && row.level !== "ok" ? <span className={`${level.style} ${levelBadgeClass}`}>{level.label}</span> : null}
                {row.category ? <span className={tagClass}>{CATEGORY_LABEL[row.category]}</span> : null}
                {ignored ? <span className={tagClass}>已停止提醒</span> : null}
                <button type="button" disabled={saving} aria-label={`${row.name}：${ignored ? "恢復提醒" : "不再提醒"}`}
                  className={ignoreButton} onClick={() => void toggle(row.exe, ignored)}>
                  {ignored ? "恢復提醒" : "不再提醒"}
                </button>
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
