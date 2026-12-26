// 記憶體卡片的組成長條與「釋放記憶體」（SPEC D32，後端 memory.py）。五段分成兩組：已用（程式在用、已壓縮、待寫回）
// 是種類色的深淺，可用（待命快取、完全空著）是灰，長條和下面兩欄清單都這樣分，一眼看得出還剩多少。
// 每 5 秒抓 /api/memory（畫面看不到就不抓）；按「釋放」先在卡片裡確認，結果把「可用」與「完全空著」分開寫（清待命快取只會讓後者變多）。
// 卡片整張可以點開詳細資訊，所以這裡的點擊一律 stopPropagation。
import { Eraser } from "lucide-react";
import { useEffect, useState } from "react";
import type { MouseEvent } from "react";
import { api, errorMessage } from "../../lib/api";
import type { MemoryRelease, MemorySegmentKey, MemoryStatus } from "../../types";

const POLL_MS = 5000;
const GB = 2 ** 30;
const SEGMENT_COLOR: Record<MemorySegmentKey, string> = {
  used: "bg-(--kind)",
  compressed: "bg-(--mem-compressed)",
  modified: "bg-(--mem-modified)",
  standby: "bg-(--mem-standby)",
  free: "bg-(--mem-free)",
};
const AVAILABLE: MemorySegmentKey[] = ["standby", "free"];
const small = "rounded-md border px-2 py-0.5 text-xs cursor-pointer disabled:opacity-50";
const plain = `${small} border-line text-fg-muted hover:text-fg hover:border-line-strong`;

const gb = (bytes: number) => (bytes / GB).toFixed(1);
const stop = (e: MouseEvent) => {
  e.stopPropagation();
};

export function useMemoryStatus(): [MemoryStatus | null, () => void] {
  const [status, setStatus] = useState<MemoryStatus | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    const load = async () => {
      if (!document.hidden) {
        try {
          const s = await api.memory();
          if (!cancelled) setStatus(s);
        } catch {
          if (!cancelled) setStatus(null); // 這個模式沒有（404）或本體關了：卡片退回只有用量條
        }
      }
      if (!cancelled) timer = window.setTimeout(() => void load(), POLL_MS);
    };
    void load();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [tick]);
  return [status, () => setTick((t) => t + 1)];
}

function ReleaseResult({ r }: { r: MemoryRelease }) {
  return (
    <div className="space-y-0.5">
      <p className="m-0 text-ok">
        可用 {gb(r.before)} → {gb(r.after)} GB{r.freed > 0 ? `（多 ${gb(r.freed)} GB）` : ""}・完全空著 {gb(r.freeBefore)} → {gb(r.freeAfter)} GB
      </p>
      <p className="m-0 text-fg-subtle">
        收回 {r.trimmed} 個程式的記憶體{r.skippedForeground ? "（跳過前景的程式）" : ""}
        {r.standby === "purged" ? "・待命快取已清" : r.standby === "needs_admin" ? "・待命快取沒清：要用系統管理員執行 HWGlance" : "・清待命快取失敗"}
      </p>
    </div>
  );
}

function Group({ title, segments, compression }: {
  title: string; segments: MemoryStatus["segments"]; compression?: MemoryStatus["compression"];
}) {
  return (
    <div className="min-w-0">
      <p className="m-0 mb-0.5 text-fg-subtle">{title}</p>
      <ul className="m-0 p-0 list-none space-y-0.5">
        {segments.map((s) => (
          <li key={s.key} className="flex items-center gap-1.5 min-w-0"
            title={s.key === "compressed" ? `${s.note}。Windows 記憶體壓縮${compression?.enabled ? "開著" : "沒開"}` : s.note}>
            <span aria-hidden className={`size-2 shrink-0 rounded-xs ${SEGMENT_COLOR[s.key]} ${s.key === "free" ? "border border-line-strong" : ""}`} />
            <span className="text-fg-muted truncate">{s.label}</span>
            <span className="ml-auto num whitespace-nowrap">
              {s.key === "compressed" && !compression?.enabled ? "沒開" : <>{gb(s.bytes)}<span className="ml-0.5 text-fg-subtle">GB</span></>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function MemoryBreakdown({ status, refresh }: { status: MemoryStatus; refresh: () => void }) {
  const [step, setStep] = useState<"idle" | "confirm" | "working">("idle");
  const [result, setResult] = useState<MemoryRelease | null>(null);
  const [error, setError] = useState<string | null>(null);

  const release = async () => {
    setStep("working");
    setError(null);
    try {
      setResult(await api.releaseMemory());
      refresh();
    } catch (e) {
      setError(errorMessage(e));
    }
    setStep("idle");
  };

  const shown = status.segments.filter((s) => s.bytes > 0);
  return (
    <div onClick={stop} className="flex flex-1 flex-col">
      <div className="flex h-3 rounded-full overflow-hidden" role="img"
        aria-label={shown.map((s) => `${s.label} ${gb(s.bytes)} GB`).join("、")}>
        {shown.map((s) => (
          <div key={s.key} className={`h-full border-e border-surface last:border-e-0 ${SEGMENT_COLOR[s.key]} transition-[width] duration-500`}
            title={`${s.label}：${s.note}`} style={{ width: `${(s.bytes / status.total) * 100}%` }} />
        ))}
      </div>
      <div className="mt-2.5 grid grid-cols-2 gap-x-5 text-xs">
        <Group title="已用" segments={status.segments.filter((s) => !AVAILABLE.includes(s.key))} compression={status.compression} />
        <Group title={`可用 ${gb(status.available)} GB`} segments={status.segments.filter((s) => AVAILABLE.includes(s.key))} />
      </div>

      <div className="mt-auto pt-3 text-xs">
        {step === "confirm" ? (
          <div role="alertdialog" aria-label="確認釋放記憶體" className="rounded-lg border border-line bg-surface-2 px-3 py-2 space-y-1.5">
            <p className="m-0 text-fg-muted">
              會收回各程式暫時沒在用的記憶體（目前在前景的程式會跳過）
              {status.canPurge ? "，並清掉待命快取" : "；待命快取要用系統管理員執行 HWGlance 才清得掉"}。
            </p>
            <p className="m-0 text-fg-subtle">「可用」會變多，但程式用到時要重新載入；遊戲中按可能短暫卡頓。</p>
            <div className="flex gap-2 pt-0.5">
              <button type="button" className={plain} onClick={() => void release()}>釋放</button>
              <button type="button" className={plain} onClick={() => setStep("idle")}>取消</button>
            </div>
          </div>
        ) : (
          <button type="button" className={`${plain} inline-flex items-center gap-1`} disabled={step === "working"}
            onClick={() => {
              setStep("confirm");
              setResult(null);
              setError(null);
            }}>
            <Eraser className="size-3" aria-hidden /> {step === "working" ? "釋放中…" : "釋放記憶體"}
          </button>
        )}
        {result ? <div role="status" className="mt-2"><ReleaseResult r={result} /></div> : null}
        {error ? <p role="alert" className="m-0 mt-2 text-warm">{error}</p> : null}
      </div>
    </div>
  );
}
