import { OtherDriveActivity, SsdActivity } from "../features/diskio/DriveActivity";
import { Patterns } from "../features/diskio/Patterns";
import { ProcessRanking } from "../features/diskio/ProcessRanking";
import { Notes } from "../features/status/StatusBar";
import { clockTime } from "../lib/format";
import type { DiskIoRange, DiskIoStatus } from "../types";

export function DiskIo({ status, range, onRange, ranked, error, ignored, onSaved }: {
  status: DiskIoStatus | null;
  range: DiskIoRange;
  onRange: (range: DiskIoRange) => void;
  ranked: boolean;
  error: string | null;
  ignored: string[] | null;
  onSaved: (ignore: string[]) => void;
}) {
  return (
    <main className="flex-1 space-y-4 px-5 py-4">
      <header className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h2 className="m-0 text-sm font-semibold">硬碟讀寫</h2>
        {status?.updated != null ? <span className="text-xs text-fg-subtle num">最後更新 {clockTime(status.updated)}</span> : null}
      </header>
      {status ? (
        <>
          <Notes notes={status.notes} offline={error} />
          {status.state === "collecting" ? (
            <p className="m-0 text-sm text-fg-muted">收集中（{status.collectedMinutes}/60 分鐘），滿 60 分鐘後會判斷是否持續寫入。</p>
          ) : null}
          <div className="cards-2">
            {status.disks.filter((disk) => disk.ssd).map((disk) => <SsdActivity key={disk.id} disk={disk} updated={status.updated} />)}
          </div>
          <Patterns rows={status.patterns ?? []} ignored={ignored} onSaved={onSaved} />
          <OtherDriveActivity disks={status.disks.filter((disk) => !disk.ssd)} range={range} />
        </>
      ) : (
        <p className="m-0 text-sm text-fg-muted" role="status">{error ?? "正在讀取硬碟資料…"}</p>
      )}
      <ProcessRanking rows={status?.processes ?? []} source={status?.processSource} range={range} onRange={onRange} ignored={ignored} onSaved={onSaved} pending={!ranked} error={error} />
    </main>
  );
}
