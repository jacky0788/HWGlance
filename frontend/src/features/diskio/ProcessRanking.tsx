import { useState } from "react";
import { Segmented } from "../../components/Segmented";
import { api, errorMessage } from "../../lib/api";
import type { DiskIoRange, DiskIoStatus } from "../../types";
import { DISK_IO_LEVEL, ioAmount, levelBadgeClass, ranges } from "./display";

const labels = { sustained: "持續寫入", idle: "閒置時也在寫", system: "系統" };
const button = "shrink-0 rounded-lg border border-line px-2 py-1 text-xs text-fg-muted hover:border-line-strong hover:text-fg cursor-pointer disabled:opacity-50";

export function ProcessRanking({ rows, range, onRange, ignored: savedIgnore, onSaved, pending, error }: {
  rows: DiskIoStatus["processes"];
  range: DiskIoRange;
  onRange: (range: DiskIoRange) => void;
  ignored: string[] | null;
  onSaved: (ignore: string[]) => void;
  pending: boolean;
  error: string | null;
}) {
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  async function toggle(exe: string, ignored: boolean) {
    const name = exe.toLowerCase();
    setSaving(true);
    setSaveError(null);
    try {
      const saved = await api.updateDiskIoIgnore((ignore) => {
        if (ignored) return ignore.filter((entry) => entry !== name);
        if (ignore.includes(name)) return ignore;
        if (ignore.length >= 100) throw new Error("不提醒清單已滿，請先在設定移除一個程式。");
        return [...ignore, name];
      });
      onSaved(saved.ignore);
    } catch (e) {
      setSaveError(errorMessage(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="rounded-2xl border border-line bg-surface p-4">
      <header className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <h3 className="m-0 text-sm font-semibold">誰在寫</h3>
        <Segmented value={range} label="讀寫統計範圍" options={[...ranges]} onChange={onRange} />
      </header>
      <p className="my-2 text-xs text-fg-subtle">程式的數字是邏輯讀寫量，可能包含快取、管線或網路，無法辨別寫到哪一顆硬碟。讀取不耗 SSD 壽命。</p>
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
                  {row.flags.map((flag) => flag in labels
                    ? <span key={flag} className="rounded-md bg-surface-2 px-1.5 py-0.5">{labels[flag as keyof typeof labels]}</span>
                    : null)}
                  {ignored ? <span className="rounded-md bg-surface-2 px-1.5 py-0.5">已停止提醒</span> : null}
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
