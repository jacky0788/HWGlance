// 主畫面：溫度總覽 → CPU／GPU 大卡 → 主機板｜記憶體 → 硬碟｜網路。只負責排版，內容在 features/。
// 點總覽或硬碟的一列、任何一張卡片，都會打開那個硬體的詳細資訊（features/details/）。
import { useState } from "react";
import { BoardCard } from "../features/devices/BoardCard";
import { ChipCard } from "../features/devices/ChipCard";
import { MemoryCard } from "../features/devices/MemoryCard";
import { NetworkCard } from "../features/devices/NetworkCard";
import { StorageCard } from "../features/devices/StorageCard";
import { DetailDialog } from "../features/details/DetailDialog";
import { Overview } from "../features/overview/Overview";
import { Footer, Notes } from "../features/status/StatusBar";
import type { Series } from "../lib/useHistory";
import type { DiskIoStatus, Snapshot } from "../types";

export function Dashboard({ snap, series, offline, diskIo }: {
  snap: Snapshot; series: Series; offline: string | null; diskIo: DiskIoStatus | null;
}) {
  const [detailId, setDetailId] = useState<string | null>(null);
  const of = (kind: string) => snap.devices.filter((d) => d.kind === kind);
  const chips = [...of("cpu"), ...of("gpu")];
  const side = [...of("board"), ...of("cooler"), ...of("psu"), ...of("other")];
  const memory = of("memory");
  const drives = of("storage");
  return (
    <>
      <main className="flex-1 px-5 pt-3 pb-2 space-y-3">
        <Notes notes={snap.source.notes} offline={offline} />
        <Overview tiles={snap.overview} onPick={setDetailId} />
        {chips.length > 0 ? (
          <div className="cards-2">
            {chips.map((d) => <ChipCard key={d.id} device={d} series={series} onOpen={setDetailId} />)}
          </div>
        ) : null}
        <div className="cards-rest">
          {side.length > 0 ? (
            <div className="grid gap-3 min-w-0">{side.map((d) => <BoardCard key={d.id} device={d} onOpen={setDetailId} />)}</div>
          ) : null}
          {memory.map((d) => <MemoryCard key={d.id} device={d} onOpen={setDetailId} />)}
          {drives.length > 0 ? <StorageCard drives={drives} activity={diskIo?.disks} onOpen={setDetailId} /> : null}
          {snap.network ? <NetworkCard status={snap.network} series={series} /> : null}
        </div>
      </main>
      <Footer snap={snap} />
      <DetailDialog deviceId={detailId} device={snap.devices.find((d) => d.id === detailId) ?? null}
        interval={snap.interval} onClose={() => setDetailId(null)} />
    </>
  );
}
