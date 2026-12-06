// 硬碟詳細資訊用列內的按鈕開啟，SSD 的讀寫警示另有連結。
import { HardDrive } from "lucide-react";
import { Card } from "../../components/Card";
import { size, temp, tempExact } from "../../lib/format";
import { useUnit } from "../../lib/prefs";
import type { Device } from "../../types";
import { DISK_IO_LEVEL, ioAmount, levelBadgeClass } from "../diskio/display";
import type { Disk } from "../diskio/display";

function DriveRow({ device, activity, onOpen }: { device: Device; activity?: Disk; onOpen: (id: string) => void }) {
  const unit = useUnit();
  const head = device.temps.find((t) => t.id === device.headline) ?? null;
  const used = device.stats.find((s) => s.key === "used");
  const free = device.stats.find((s) => s.key === "free");
  const ssd = device.media === "nvme" || device.media === "ssd" || activity != null;
  const today = activity && (activity.writeRate != null || activity.daily.length > 0)
    ? ioAmount(activity.windows.today.write) : "—";
  const badge = activity?.level === "warn" || activity?.level === "hot" ? DISK_IO_LEVEL[activity.level] : null;
  return (
    <li className="border-t border-line first:border-t-0">
      <button type="button" onClick={() => onOpen(device.id)} aria-label={`${device.name}：詳細資訊`}
        className={`level-${head?.level ?? "none"} block w-[calc(100%+1rem)] -mx-2 px-2 py-2 rounded-lg text-left cursor-pointer hover:bg-surface-2 transition-colors`}>
        <span className="flex items-baseline justify-between gap-3">
          <span className="min-w-0 flex items-baseline gap-2">
            <span className="text-sm truncate" title={device.name}>{device.name}</span>
            <span className="shrink-0 text-xs text-fg-subtle">{device.sub}</span>
          </span>
          <span className="num text-sm shrink-0" title={head ? `最高 ${tempExact(head.max, unit)}` : undefined}>
            <span className="font-semibold text-(--level)">{temp(head?.value, unit)}</span>
          </span>
        </span>
        {used ? (
          <span className="mt-1.5 flex items-center gap-2">
            <span className="h-1.5 flex-1 rounded-full bg-track overflow-hidden">
              <span className="block h-full rounded-full bg-fg-subtle" style={{ width: `${Math.min(100, used.value)}%` }} />
            </span>
            <span className="text-xs text-fg-subtle num shrink-0">
              已用 {used.value}%{free ? `・剩 ${size(free.value)}` : ""}
            </span>
          </span>
        ) : null}
      </button>
      {ssd ? (
        <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 pb-2">
          <span className="text-xs text-fg-subtle num">
            今天寫 {today}
          </span>
          {badge ? (
            <a href="#diskio" className={`${badge.style} ${levelBadgeClass} hover:underline`}
              aria-label={`${device.name}：${badge.label}，查看硬碟讀寫`}>{badge.label}</a>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

export function StorageCard({ drives, activity, onOpen }: { drives: Device[]; activity?: Disk[]; onOpen: (id: string) => void }) {
  const byId = new Map(activity?.filter((disk) => disk.ssd).map((disk) => [disk.id, disk]));
  return (
    <Card kind="storage" icon={HardDrive} title="硬碟" sub={`${drives.length} 顆・點一顆看詳細`}>
      <ul className="m-0 p-0 list-none">
        {drives.map((d) => <DriveRow key={d.id} device={d} activity={byId.get(d.id)} onOpen={onOpen} />)}
      </ul>
    </Card>
  );
}
