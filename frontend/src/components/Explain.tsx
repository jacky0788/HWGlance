// 「說明」：解釋名詞的話平常收起來，按「說明」才全部展開；滑過有虛線的名稱也看得到（SPEC D43）。
// 詳細資訊視窗與硬碟讀寫頁共用。這一台的事實（info）不算說明，一直顯示。
import { Info } from "lucide-react";
import { createContext, useContext } from "react";

/** 要不要展開說明 */
export const Explain = createContext(false);

export const hinted = "cursor-help underline decoration-dotted decoration-line-strong underline-offset-4";

export function ExplainButton({ open, onToggle }: { open: boolean; onToggle: () => void }) {
  return (
    <button type="button" aria-pressed={open} onClick={onToggle}
      title="每個名詞是什麼意思（滑過有虛線的名稱也看得到）"
      className={`shrink-0 flex items-center gap-1 rounded-lg px-2 py-1 text-xs cursor-pointer hover:text-fg ${open ? "bg-surface-2 text-fg" : "text-fg-muted"}`}>
      <Info className="size-3.5" aria-hidden />說明
    </button>
  );
}

/** 名稱：有說明的加一條虛線底線（滑過看得到），展開時說明寫在下一行 */
export function Name({ label, note, info }: { label: string; note?: string; info?: string }) {
  const open = useContext(Explain);
  return (
    <>
      <span title={note} className={note && !open ? hinted : ""}>{label}</span>
      {info ? <span className="ml-2 text-xs text-fg-subtle">{info}</span> : null}
      {note && open ? <span className="block text-xs text-fg-subtle">{note}</span> : null}
    </>
  );
}

/** 表頭放不下說明：展開時集中寫在表格上面，一個名詞一句 */
export function Terms({ terms }: { terms: Record<string, string> }) {
  if (!useContext(Explain)) return null;
  return (
    <dl className="m-0 mb-2 space-y-0.5 text-xs text-fg-subtle">
      {Object.entries(terms).map(([term, text]) => (
        <div key={term}><dt className="inline font-semibold text-fg-muted">{term}</dt><dd className="m-0 ml-2 inline">{text}</dd></div>
      ))}
    </dl>
  );
}

/** 表頭裡的名詞：滑過看得到說明（內容跟上面的 Terms 同一份） */
export function Term({ label, terms }: { label: string; terms: Record<string, string> }) {
  const open = useContext(Explain);
  return <span title={terms[label]} className={terms[label] && !open ? hinted : ""}>{label}</span>;
}
