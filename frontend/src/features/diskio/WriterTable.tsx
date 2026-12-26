// 誰在寫：一個程式一列，照寫入量排。先列 10 個，其他的按一下才展開。
import { Bell, BellOff, PencilLine } from "lucide-react";
import { useState } from "react";
import { Card } from "../../components/Card";
import { Name, Term, Terms } from "../../components/Explain";
import { Meter } from "../../components/Meter";
import { Segmented } from "../../components/Segmented";
import type { DiskIoProcess, DiskIoRange, DiskIoStatus } from "../../types";
import { Amount } from "./Amount";
import { CATEGORY_LABEL, DISK_IO_LEVEL, levelBadgeClass, minutes, ranges, reasonOf } from "./display";
import type { IgnoreList } from "./useIgnoreToggle";
import { NewsCase } from "./Verdict";

const FIRST = 10;
const TERMS = {
  寫入: "程式真的寫進硬碟的量，不含程式之間傳資料；Windows 分不出寫到哪一顆。讀取不耗 SSD 壽命。",
  寫了多久: "那一分鐘寫了 5 MB 以上才算。量一樣多時，幾分鐘寫完（更新、下載）比一直在寫（可能是程式有問題）正常。",
  提醒: "按鈴鐺關掉或恢復這個程式的警示與通知。",
};

function Row({ row, max, ignore }: { row: DiskIoProcess; max: number; ignore: IgnoreList }) {
  const system = row.flags.includes("system");
  const ignored = ignore.has(row.exe, row.flags.includes("ignored"));
  const flagged = row.level !== "ok" && !ignored;
  const tags = [
    system ? "系統" : null,
    row.category ? CATEGORY_LABEL[row.category] : null,
    row.flags.includes("idle") ? "閒置時也在寫" : null,
    row.count ? `${row.count} 個程序` : null,
  ].filter((tag) => tag != null);
  // 要注意的程式，原因已經寫在頁首的清單
  const note = flagged ? undefined : reasonOf(row) || undefined;
  const action = `${row.name}：${ignored ? "恢復提醒" : "不再提醒"}`;
  return (
    <tr>
      <th scope="row" className="wrap-anywhere">
        <Name label={row.name} note={note} info={tags.join("、")} />
        {flagged ? <span className={`${DISK_IO_LEVEL[row.level].style} ${levelBadgeClass} ml-2`}>{DISK_IO_LEVEL[row.level].label}</span> : null}
        {row.known && !flagged ? <NewsCase known={row.known} /> : null}
      </th>
      <td><Meter percent={row.write ? Math.max(1, row.write / max * 100) : 0} label={`${row.name} 寫入量，跟寫最多的比`} /></td>
      <td className="n font-semibold"><Amount value={row.write} /></td>
      <td className="n text-fg-muted"><Amount value={row.read} /></td>
      <td className="n">{minutes(row.activeMinutes)}</td>
      <td className="n">
        {!system && row.exe ? (
          <button type="button" disabled={ignore.saving} aria-label={action} title={action} onClick={() => void ignore.toggle(row.exe, ignored)}
            className={`rounded-md p-1 align-middle cursor-pointer hover:bg-surface-2 hover:text-fg disabled:opacity-50 ${ignored ? "text-fg" : "text-fg-subtle"}`}>
            {ignored ? <BellOff className="size-3.5" aria-hidden /> : <Bell className="size-3.5" aria-hidden />}
          </button>
        ) : null}
      </td>
    </tr>
  );
}

export function WriterTable({ status, range, onRange, pending, error, ignore }: {
  status: DiskIoStatus | null;
  range: DiskIoRange;
  onRange: (range: DiskIoRange) => void;
  pending: boolean;
  error: string | null;
  ignore: IgnoreList;
}) {
  const [all, setAll] = useState(false);
  const rows = status?.processes ?? [];
  const shown = all ? rows : rows.slice(0, FIRST);
  const max = Math.max(1, ...rows.map((row) => row.write));
  const logical = status?.processSource === "logical";
  return (
    <Card kind="storage" icon={PencilLine} title="誰在寫"
      action={<Segmented value={range} label="讀寫統計範圍" options={[...ranges]} onChange={onRange} />}>
      {logical ? <p className="m-0 mb-2 text-xs text-fg-muted">這版 Windows 只給邏輯讀寫量，可能包含快取、管線或網路，會比真的寫進硬碟的多。</p> : null}
      {pending || !rows.length ? (
        <p className="my-2 text-sm text-fg-muted" role="status">{pending ? (error ?? "正在讀取這段時間的排行…") : "這段時間沒有程式讀寫資料。"}</p>
      ) : (
        <>
          <Terms terms={TERMS} />
          <div className="relative overflow-x-auto">
            <table className="sheet min-w-[34rem] table-fixed text-sm">
              <colgroup>
                <col /><col className="w-[18%]" /><col className="w-[4.75rem]" /><col className="w-[4.75rem]" /><col className="w-[5rem]" /><col className="w-10" />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">程式</th><td />
                  <th scope="col" className="n"><Term label="寫入" terms={TERMS} /></th>
                  <th scope="col" className="n">讀取</th>
                  <th scope="col" className="n"><Term label="寫了多久" terms={TERMS} /></th>
                  <th scope="col" className="n"><Term label="提醒" terms={TERMS} /></th>
                </tr>
              </thead>
              <tbody>{shown.map((row) => <Row key={row.key} row={row} max={max} ignore={ignore} />)}</tbody>
            </table>
          </div>
          {rows.length > FIRST ? (
            <button type="button" aria-expanded={all} onClick={() => setAll(!all)}
              className="mt-1.5 self-start rounded-md px-1.5 py-1 text-xs text-fg-muted hover:bg-surface-2 hover:text-fg cursor-pointer">
              {all ? `只看前 ${FIRST} 個` : `再列 ${rows.length - FIRST} 個`}
            </button>
          ) : null}
        </>
      )}
    </Card>
  );
}
