// 硬碟：一顆一列的表格。點一列看那顆的詳細資訊；SSD 有讀寫警示時，名稱旁多一個標籤連到「硬碟讀寫」頁。
import { HardDrive } from "lucide-react";
import { Card } from "../../components/Card";
import { Meter } from "../../components/Meter";
import { RowName } from "../../components/RowName";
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
  const today = activity && (activity.writeRate != null || activity.daily.length > 0)
    ? ioAmount(activity.windows.today.write) : "—";
  const badge = activity?.level === "warn" || activity?.level === "hot" ? DISK_IO_LEVEL[activity.level] : null;
  return (
    <tr onClick={() => onOpen(device.id)} className={`level-${head?.level ?? "none"} cursor-pointer hover:bg-surface-2`}>
      <th scope="row" className="max-w-0">
        <span className="flex items-center gap-2 min-w-0">
          <button type="button" aria-label={`${device.name}：詳細資訊`} title={device.name}
            className="flex min-w-0 text-left cursor-pointer">
            <RowName name={device.name} sub={device.sub} />
          </button>
          {badge ? (
            <a href="#diskio" onClick={(e) => e.stopPropagation()} aria-label={`${device.name}：${badge.label}，查看硬碟讀寫`}
              className={`${badge.style} ${levelBadgeClass} shrink-0 hover:underline`}>{badge.label}</a>
          ) : null}
        </span>
      </th>
      <td className="n font-semibold text-(--level)" title={head ? `開啟以來最高 ${tempExact(head.max, unit)}` : undefined}>
        {temp(head?.value, unit)}
      </td>
      <td>
        {used ? (
          <span className="flex items-center gap-2">
            <span className="flex-1"><Meter percent={used.value} label={`${device.name} 已用容量`} /></span>
            <span className="w-8 num text-right text-xs">{used.value}%</span>
          </span>
        ) : null}
      </td>
      <td className="n">{free ? size(free.value) : "—"}</td>
      <td className="n text-fg-muted">{today}</td>
    </tr>
  );
}

export function StorageCard({ drives, activity, onOpen }: { drives: Device[]; activity?: Disk[]; onOpen: (id: string) => void }) {
  const byId = new Map(activity?.filter((disk) => disk.ssd).map((disk) => [disk.id, disk]));
  return (
    <Card kind="storage" icon={HardDrive} title="硬碟" sub={`${drives.length} 顆，點一列看詳細`}>
      <div className="overflow-x-auto">
        <table className="sheet min-w-[27rem] text-sm">
          <colgroup><col /><col className="w-12" /><col className="w-[27%]" /><col className="w-20" /><col className="w-20" /></colgroup>
          <thead>
            <tr>
              <th scope="col">名稱</th>
              <th scope="col" className="n">溫度</th>
              <th scope="col">已用</th>
              <th scope="col" className="n">剩餘</th>
              <th scope="col" className="n" title="只統計 SSD">今天寫入</th>
            </tr>
          </thead>
          <tbody>
            {drives.map((d) => <DriveRow key={d.id} device={d} activity={byId.get(d.id)} onOpen={onOpen} />)}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
