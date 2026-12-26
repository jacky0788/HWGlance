// 卡片外框：一個硬體一張。標題列用種類色淡淡染過、圖示是實心方塊，先寫這是什麼（CPU、硬碟），型號是後面的小字。
// 給了 onOpen 的卡片整張都可以點，打開那個硬體的詳細資訊；標題列的「詳細」是給鍵盤與螢幕報讀用的按鈕（點了一樣往上傳到卡片）。
import { ChevronRight } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import type { Kind } from "../types";

interface Props {
  kind: Kind; // 種類色：標題列、圖示、長條、走勢（溫度數字不受影響）
  icon: LucideIcon;
  title: string;
  sub?: string;
  onOpen?: () => void;
  action?: ReactNode; // 標題列右邊的控制項（硬碟讀寫頁的時間範圍）
  children: ReactNode;
}

export function Card({ kind, icon: Icon, title, sub, onOpen, action, children }: Props) {
  return (
    <section onClick={onOpen}
      className={`kind-${kind} flex flex-col rounded-xl border border-line bg-surface overflow-hidden min-w-0 ${onOpen ? "cursor-pointer hover:border-line-strong transition-colors" : ""}`}>
      <header className="card-head flex items-center gap-2.5 border-b border-line px-3.5 py-1.5 min-w-0">
        <span className="grid size-6 shrink-0 place-items-center rounded-md bg-(--kind) text-(--on-kind)">
          <Icon className="size-4" aria-hidden />
        </span>
        <h3 className="m-0 text-sm font-semibold truncate" title={title}>{title}</h3>
        {sub ? <span className="min-w-0 shrink-[4] text-xs text-fg-muted truncate" title={sub}>{sub}</span> : null}
        {onOpen ? (
          <button type="button" aria-label={`${title}${sub ? `（${sub}）` : ""}：詳細資訊`}
            className="ml-auto shrink-0 flex items-center gap-0.5 rounded-md px-1.5 py-0.5 text-xs text-fg-muted hover:text-fg cursor-pointer">
            詳細<ChevronRight className="size-3.5" aria-hidden />
          </button>
        ) : null}
        {action ? <span className="ml-auto shrink-0">{action}</span> : null}
      </header>
      <div className="flex flex-1 flex-col px-3.5 py-2.5 min-w-0">{children}</div>
    </section>
  );
}
