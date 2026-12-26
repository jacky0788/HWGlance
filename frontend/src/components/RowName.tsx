// 表格裡一列的名稱＋小字（型號、介面）。只有一行高：小字放不下就換到看不見的第二行，整個不顯示，
// 不會剩半截，位置也讓給名稱。
export function RowName({ name, sub }: { name: string; sub?: string }) {
  return (
    <span className="flex h-5 min-w-0 flex-wrap items-center gap-x-2 overflow-hidden text-sm">
      <span className="max-w-full truncate">{name}</span>
      {sub ? <span className="whitespace-nowrap text-xs leading-5 text-fg-subtle">{sub}</span> : null}
    </span>
  );
}
