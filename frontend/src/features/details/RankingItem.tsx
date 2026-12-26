// 「顯存被誰佔用」排行的一行：名稱（後面小字是 PID，同名的程式靠它分）、佔總量的長條、用量；有 process 的多一顆「關閉」（SPEC D31）。
// 關閉的流程（先問、原地確認、關不掉才問強制結束）在 features/processes/CloseProcess.tsx，暫存檔頁也用同一套。
import { Meter } from "../../components/Meter";
import { RowName } from "../../components/RowName";
import { number } from "../../lib/format";
import type { DetailRanking } from "../../types";
import { CloseButton, ClosePanel, useCloseProcess } from "../processes/CloseProcess";

type Item = DetailRanking["items"][number];

export function RankingItem({ item }: { item: Item }) {
  const flow = useCloseProcess(item.process);
  const percent = item.share < 0.01 ? "不到 1" : Math.round(item.share * 100);
  return (
    <li className="min-w-0 border-t border-line py-1 first:border-t-0" title={`${item.label}（${item.note}）：佔 ${percent}%`}>
      <div className="grid grid-cols-[minmax(0,1fr)_18%_3.75rem_2.25rem] items-center gap-2.5">
        <RowName name={item.label} sub={item.note} />
        <Meter percent={Math.max(1, item.share * 100)} label={`${item.label} 佔總量`} />
        <span className="num text-right text-sm font-semibold whitespace-nowrap">
          {number(item.value)}<span className="ml-1 text-xs font-normal text-fg-subtle">{item.unit}</span>
        </span>
        {item.process ? <CloseButton flow={flow} label={item.label} quiet /> : <span />}
      </div>
      <ClosePanel flow={flow} />
    </li>
  );
}
