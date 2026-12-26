// 每顆硬碟寫了多少：一顆一列，SSD 在前、機械硬碟在後（只統計）；下面是 SSD 壽命。原因在頁首的清單，這裡只放數字。
import { HardDrive } from "lucide-react";
import type { ReactNode } from "react";
import { Card } from "../../components/Card";
import { Name, Term, Terms } from "../../components/Explain";
import { Meter } from "../../components/Meter";
import { RowName } from "../../components/RowName";
import { Amount } from "./Amount";
import { DISK_IO_LEVEL, ioAmount, levelBadgeClass, ranges, short } from "./display";
import type { Disk } from "./display";

const MEDIA = { nvme: "NVMe", ssd: "SATA SSD", hdd: "機械硬碟", unknown: "種類不明" };
const TBW_SOURCE = { user: "你填的", drive: "照已用壽命推算", default: "照容量估計" };
const DAYS = 30;

const WRITE_TERMS = {
  寫入量: "只有 SSD 會判斷寫入太多，機械硬碟只統計。滑過數字看得到同一段時間的讀取量；讀取不耗 SSD 壽命。",
  "近 30 天每天寫入": "每一列自己的最高那天是滿格，不同硬碟不能直接比高矮，要比看右邊的數字。",
};
const LIFE_TERMS = {
  保固寫入量: "TBW，廠商保固的總寫入量，寫到這個量不會馬上壞。可以在設定填你那顆的數字；沒填就用已用壽命推算，或照容量估計（每 1 TB 算 300 TB）。",
  每天可寫: "保固寫入量平均分給 5 年，每天可以寫多少。",
  還能寫多久: "照近 7 天的平均寫下去，幾年後會到保固寫入量。",
};

interface Day { key: string; day?: Disk["daily"][number] }

function lastDays(daily: Disk["daily"], updated: number | null): Day[] {
  const byDate = new Map(daily.map((day) => [day.date, day]));
  const last = new Date((updated ?? Date.now() / 1000) * 1000);
  return Array.from({ length: DAYS }, (_, index) => {
    const key = new Date(Date.UTC(last.getFullYear(), last.getMonth(), last.getDate() - DAYS + 1 + index)).toISOString().slice(0, 10);
    return { key, day: byDate.get(key) };
  });
}

/** 一天一條。實心是硬碟自己回報的量，淡的是 HWGlance 開著時累計的（硬碟不回報時才用） */
function DailyBars({ days, peak }: { days: Day[]; peak: number }) {
  return (
    <ol className="m-0 grid h-6 list-none grid-cols-[repeat(30,minmax(0,1fr))] items-end gap-px p-0">
      {days.map(({ key, day }) => {
        const label = `${key.slice(5).replace("-", "/")}：${day ? `寫入 ${ioAmount(day.write)}${day.source === "counted" ? "（HWGlance 開著時累計）" : ""}` : "沒有資料"}`;
        return (
          <li key={key} title={label} className="flex h-full items-end border-b border-line-strong hover:bg-track">
            <span className="sr-only">{label}</span>
            {day?.write ? <span aria-hidden className={`block w-full rounded-t-[0.125rem] bg-(--kind) ${day.source === "counted" ? "opacity-45" : ""}`}
              style={{ height: `${Math.max(6, day.write / peak * 100)}%` }} /> : null}
          </li>
        );
      })}
    </ol>
  );
}

function DriveRow({ disk, updated }: { disk: Disk; updated: number | null }) {
  const days = lastDays(disk.daily, updated);
  const peak = Math.max(0, ...disk.daily.map((day) => day.write));
  const badge = disk.level === "warn" || disk.level === "hot" ? DISK_IO_LEVEL[disk.level] : null;
  const calm = disk.situations.filter((item) => item.level === "ok"); // 短時間寫很多、不用處理的（Windows 更新中）
  return (
    <tr>
      <th scope="row" className="max-w-0">
        <span className="flex min-w-0 items-center gap-2" title={disk.name}>
          <RowName name={disk.name} sub={MEDIA[disk.media]} />
          {badge ? <span className={`${badge.style} ${levelBadgeClass} shrink-0`}>{badge.label}</span> : null}
        </span>
        {calm.length ? <span className="block text-xs text-fg-muted"><Name label={calm.map((item) => item.title).join("、")} note={badge ? undefined : disk.reasons.join("")} /></span> : null}
      </th>
      <td className="n font-semibold"><Amount value={disk.writeRate} rate /></td>
      <td className="n"><Amount value={disk.readRate} rate /></td>
      {ranges.map(({ value, text }) => (
        <td key={value} className="n" title={`${text}讀取 ${ioAmount(disk.windows[value].read)}`}><Amount value={disk.windows[value].write} /></td>
      ))}
      <td className="align-bottom"><DailyBars days={days} peak={peak || 1} /></td>
      <td className="n text-fg-muted">{disk.daily.length ? <Amount value={peak} /> : "—"}</td>
    </tr>
  );
}

/** 兩層表頭的上層：底下一條細線橫跨它管的那幾欄 */
function Group({ span, last = false, children }: { span: number; last?: boolean; children: ReactNode }) {
  return (
    <th scope="colgroup" colSpan={span} className={last ? "pb-1" : "pe-3 pb-1"}>
      <span className="block border-b border-line-strong pb-0.5 text-center text-fg-muted">{children}</span>
    </th>
  );
}

function Writes({ disks, updated }: { disks: Disk[]; updated: number | null }) {
  const counted = disks.some((disk) => disk.daily.some((day) => day.source === "counted"));
  const first = lastDays([], updated)[0].key.slice(5).replace("-", "/");
  return (
    <>
      <Terms terms={WRITE_TERMS} />
      <div className="relative overflow-x-auto">
        <table className="sheet min-w-[42rem] table-fixed text-sm">
          <colgroup>
            <col /><col className="w-[5.25rem]" /><col className="w-[5.25rem]" />
            <col className="w-[4.5rem]" /><col className="w-[4.5rem]" /><col className="w-[4.5rem]" />
            <col className="w-[24%] max-[56rem]:w-[17%]" /><col className="w-14" />
          </colgroup>
          <thead>
            <tr>
              <td /><Group span={2}>現在</Group>
              <Group span={3}><Term label="寫入量" terms={WRITE_TERMS} /></Group>
              <Group span={2} last><Term label="近 30 天每天寫入" terms={WRITE_TERMS} /></Group>
            </tr>
            <tr>
              <th scope="col">名稱</th><th scope="col" className="n">寫入</th><th scope="col" className="n">讀取</th>
              {ranges.map(({ value, text }) => <th key={value} scope="col" className="n">{text}</th>)}
              <th scope="col"><span className="flex justify-between num"><span>{first}</span><span>今天</span></span></th>
              <th scope="col" className="n" title="30 天裡寫最多的那一天">最高</th>
            </tr>
          </thead>
          <tbody>{disks.map((disk) => <DriveRow key={disk.id} disk={disk} updated={updated} />)}</tbody>
        </table>
      </div>
      {counted ? (
        <p className="m-0 mt-1.5 flex flex-wrap gap-x-4 text-xs text-fg-subtle">
          <span><i aria-hidden className="mr-1.5 inline-block size-2 rounded-[0.125rem] bg-(--kind)" />硬碟自己回報的量</span>
          <span><i aria-hidden className="mr-1.5 inline-block size-2 rounded-[0.125rem] bg-(--kind) opacity-45" />HWGlance 開著時累計的（硬碟不回報）</span>
        </p>
      ) : null}
    </>
  );
}

function Pair({ value, limit, unit }: { value: number | null; limit: number | null; unit: string }) {
  if (value == null && limit == null) return <>—</>;
  return (
    <><span className="font-semibold">{short(value)}</span><span className="text-fg-muted">／{short(limit)}</span><span className="ml-1 text-xs text-fg-subtle">{unit}</span></>
  );
}

function Life({ disks }: { disks: Disk[] }) {
  return (
    <section>
      <h4 className="m-0 mb-1.5 text-sm font-semibold">SSD 壽命</h4>
      <Terms terms={LIFE_TERMS} />
      <div className="relative overflow-x-auto">
        <table className="sheet min-w-[42rem] table-fixed text-sm">
          <colgroup><col /><col className="w-[22%]" /><col className="w-[25%]" /><col className="w-[18%]" /><col className="w-[12%]" /></colgroup>
          <thead>
            <tr>
              <th scope="col">名稱</th>
              <th scope="col">已用壽命</th>
              <th scope="col" className="n">總寫入／<Term label="保固寫入量" terms={LIFE_TERMS} /></th>
              <th scope="col" className="n">近 7 天每天／<Term label="每天可寫" terms={LIFE_TERMS} /></th>
              <th scope="col" className="n"><Term label="還能寫多久" terms={LIFE_TERMS} /></th>
            </tr>
          </thead>
          <tbody>
            {disks.map(({ id, name, life }) => (
              <tr key={id}>
                <th scope="row" className="max-w-0"><span title={name}><RowName name={name} /></span></th>
                <td>
                  {life.percentUsed == null ? "—" : (
                    <span className="flex items-center gap-2">
                      <span className="flex-1"><Meter percent={life.percentUsed} label={`${name} 已用壽命`} /></span>
                      <span className="w-10 text-right num">{short(life.percentUsed)}%</span>
                    </span>
                  )}
                </td>
                <td className="n">
                  {life.tbwSource ? <span className="mr-2 text-xs text-fg-subtle max-[56rem]:hidden">{TBW_SOURCE[life.tbwSource]}</span> : null}
                  <Pair value={life.writtenTB} limit={life.tbw} unit="TB" />
                </td>
                <td className="n"><Pair value={life.avg7dGB} limit={life.dailyBudgetGB} unit="GB" /></td>
                <td className="n">{life.yearsLeft === 0 ? "已經寫滿" : life.yearsLeft == null ? "—" : <>{short(life.yearsLeft)}<span className="ml-1 text-xs text-fg-subtle">年</span></>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function DriveTable({ disks, updated }: { disks: Disk[]; updated: number | null }) {
  const ssds = disks.filter((disk) => disk.ssd);
  const others = disks.filter((disk) => !disk.ssd);
  if (!disks.length) return null;
  return (
    <Card kind="storage" icon={HardDrive} title="硬碟" sub={`${disks.length} 顆`}>
      <div className="flex flex-col gap-4">
        <div><Writes disks={[...ssds, ...others]} updated={updated} /></div>
        {ssds.length ? <Life disks={ssds} /> : null}
      </div>
    </Card>
  );
}
