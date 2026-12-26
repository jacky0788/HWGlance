// 硬碟讀寫頁（SPEC D37、D44）：一句結論與要注意的事 → 每顆硬碟寫了多少、SSD 壽命 → 誰在寫。視窗很寬時後兩塊並排。
import { useState } from "react";
import { Explain } from "../components/Explain";
import { DriveTable } from "../features/diskio/DriveTable";
import { useIgnoreToggle } from "../features/diskio/useIgnoreToggle";
import { Verdict } from "../features/diskio/Verdict";
import { WriterTable } from "../features/diskio/WriterTable";
import { Notes } from "../features/status/StatusBar";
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
  const [explain, setExplain] = useState(false);
  const ignore = useIgnoreToggle(ignored, onSaved);
  return (
    <main className="flex flex-1 flex-col gap-3 px-5 py-4">
      <Explain value={explain}>
        {status ? (
          <>
            <Notes notes={status.notes} offline={error} />
            <Verdict status={status} ignore={ignore} explain={explain} onExplain={() => setExplain(!explain)} />
          </>
        ) : (
          <p className="m-0 text-sm text-fg-muted" role="status">{error ?? "正在讀取硬碟資料…"}</p>
        )}
        <div className="io-cols">
          {status ? <DriveTable disks={status.disks} updated={status.updated} /> : null}
          <WriterTable status={status} range={range} onRange={onRange} pending={!ranked} error={error} ignore={ignore} />
        </div>
      </Explain>
    </main>
  );
}
