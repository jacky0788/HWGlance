import { HardDrive } from "lucide-react";
import { Card } from "../../components/Card";
import { DISK_IO_LEVEL, ioAmount, levelBadgeClass, ranges, short, tagClass } from "./display";
import type { Disk } from "./display";

const TBW_SOURCE = { user: "你填的", drive: "依硬碟回報推算", default: "預設估計" };

function Metric({ label, value }: { label: string; value: string }) {
  return <div><dt className="text-xs text-fg-subtle">{label}</dt><dd className="m-0 num">{value}</dd></div>;
}

function withUnit(value: number | null, unit: string) {
  return value == null ? "—" : `${short(value)} ${unit}`;
}

function DailyWrites({ daily, updated }: { daily: Disk["daily"]; updated: number | null }) {
  const peak = Math.max(1, ...daily.map((day) => day.write));
  const byDate = new Map(daily.map((day) => [day.date, day]));
  const last = new Date((updated ?? Date.now() / 1000) * 1000);
  const days = Array.from({ length: 30 }, (_, index) => {
    const date = new Date(Date.UTC(last.getFullYear(), last.getMonth(), last.getDate() - 29 + index));
    const key = date.toISOString().slice(0, 10);
    return { key, day: byDate.get(key) };
  });
  return (
    <figure className="m-0 space-y-1.5">
      <figcaption className="flex flex-wrap justify-between gap-x-2 text-xs text-fg-muted">
        <span>最近 30 天每日寫入</span>
        <span className="num">單日最高 {daily.length ? ioAmount(Math.max(...daily.map((day) => day.write))) : "—"}</span>
      </figcaption>
      <ol className="m-0 grid h-14 list-none grid-cols-[repeat(30,minmax(0,1fr))] items-end gap-0.5 p-0">
        {days.map(({ key, day }) => {
          const source = day?.source === "smart" ? "硬碟回報" : "取樣累計";
          const label = day ? `${key}：寫入 ${ioAmount(day.write)}（${source}）` : `${key}：無資料`;
          return (
            <li key={key} title={label} className="flex h-full items-end rounded-sm bg-track">
              <span className="sr-only">{label}</span>
              {day ? <span aria-hidden className={`block w-full rounded-sm ${day.source === "smart" ? "bg-accent" : "bg-fg-subtle"}`}
                style={{ height: `${Math.max(3, day.write / peak * 100)}%` }} /> : null}
            </li>
          );
        })}
      </ol>
      <div className="flex justify-between gap-2 text-xs text-fg-subtle num">
        <span>{days[0].key.slice(5).replace("-", "/")}</span>
        <span className="flex flex-wrap justify-center gap-x-2">
          <span><i className="mr-1 inline-block size-1.5 rounded-sm bg-accent" aria-hidden />硬碟回報</span>
          <span><i className="mr-1 inline-block size-1.5 rounded-sm bg-fg-subtle" aria-hidden />取樣累計</span>
        </span>
        <span>今天</span>
      </div>
    </figure>
  );
}

/** 有警示或狀況時，同一段時間寫最多的程式：量多但只寫幾分鐘的（排程、安裝）和一直在寫的一眼分得出來。 */
function Writers({ writers }: { writers: Disk["writers"] }) {
  if (!writers?.length) return null;
  return (
    <section className="rounded-xl bg-surface-2 p-3">
      <h4 className="m-0 text-xs font-semibold text-fg-muted">最近 1 小時寫最多的程式</h4>
      <ol className="m-0 mt-1.5 list-none space-y-1 p-0 text-sm">
        {writers.map((row) => (
          <li key={row.name} className="flex flex-wrap items-baseline justify-between gap-x-3">
            <span className="min-w-0 wrap-anywhere">{row.name}</span>
            <span className="num text-xs text-fg-muted">
              {ioAmount(row.write)}{row.activeMinutes ? `・寫了 ${row.activeMinutes} 分鐘` : ""}
            </span>
          </li>
        ))}
      </ol>
      <p className="m-0 mt-1.5 text-xs text-fg-subtle">程式的計數分不出寫到哪顆硬碟，這裡是同一段時間所有程式的排行。</p>
    </section>
  );
}

export function SsdActivity({ disk, updated }: { disk: Disk; updated: number | null }) {
  const level = DISK_IO_LEVEL[disk.level];
  const life = disk.life;
  return (
    <Card kind="storage" icon={HardDrive} title={disk.name} sub={disk.media === "nvme" ? "NVMe" : "SSD"}>
      <div className="space-y-3">
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
          {disk.writeRate == null && disk.level === "ok" ? null : (
            <span className={`${level.style} ${levelBadgeClass}`}>{level.label}</span>
          )}
          {disk.situations.map((item) => (
            <span key={item.kind} className={`text-xs text-fg-muted ${tagClass}`}>{item.title}</span>
          ))}
          {disk.reasons.length ? <p className="m-0 basis-full text-xs text-fg-muted">{disk.reasons.join("")}</p> : null}
        </div>
        <Writers writers={disk.writers} />
        <dl className="m-0 grid grid-cols-2 gap-2 rounded-xl bg-surface-2 p-3 text-sm">
          <Metric label="目前讀取" value={ioAmount(disk.readRate, true)} />
          <Metric label="目前寫入" value={ioAmount(disk.writeRate, true)} />
        </dl>
        <dl className="m-0 grid grid-cols-3 gap-2 text-sm">
          {ranges.map(({ value, text }) => <Metric key={value} label={`${text}寫入`} value={ioAmount(disk.windows[value].write)} />)}
        </dl>
        <DailyWrites daily={disk.daily} updated={updated} />
        <section className="space-y-2 border-t border-line pt-3">
          <h4 className="m-0 text-xs font-semibold text-fg-muted">SSD 壽命</h4>
          <dl className="m-0 grid grid-cols-2 gap-x-2 gap-y-2 text-sm sm:grid-cols-3">
            <Metric label="已用壽命" value={withUnit(life.percentUsed, "%")} />
            <Metric label="總寫入" value={withUnit(life.writtenTB, "TB")} />
            <div>
              <dt className="text-xs text-fg-subtle">TBW</dt>
              <dd className="m-0 num">{withUnit(life.tbw, "TB")}
                {life.tbwSource ? <span className="block text-xs text-fg-subtle">{TBW_SOURCE[life.tbwSource]}</span> : null}
              </dd>
            </div>
            <Metric label="每日寫入額度" value={withUnit(life.dailyBudgetGB, "GB")} />
            <Metric label="近 7 天日均寫入" value={withUnit(life.avg7dGB, "GB")} />
            <Metric label="按日均估計距 TBW" value={life.yearsLeft === 0 ? "已達 TBW" : withUnit(life.yearsLeft, "年")} />
          </dl>
        </section>
      </div>
    </Card>
  );
}

export function OtherDriveActivity({ disks, range }: { disks: Disk[]; range: keyof Disk["windows"] }) {
  if (!disks.length) return null;
  return (
    <section className="rounded-2xl border border-line bg-surface px-4 pt-4">
      <h3 className="m-0 text-sm font-semibold">機械硬碟與其他磁碟</h3>
      <ul className="m-0 mt-2 list-none divide-y divide-line p-0">
        {disks.map((disk) => (
          <li key={disk.id} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 py-2.5 text-sm">
            <span className="min-w-0 wrap-anywhere">{disk.name}</span>
            <span className="num text-xs text-fg-muted">讀取 {ioAmount(disk.windows[range].read)}・寫入 {ioAmount(disk.windows[range].write)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
