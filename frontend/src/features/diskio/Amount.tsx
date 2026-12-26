import { ioAmount } from "./display";

/** 讀寫量：數字一般字色、單位小一號淡一點，跟詳細資訊的讀數同一種寫法 */
export function Amount({ value, rate = false }: { value: number | null; rate?: boolean }) {
  const [amount, unit] = ioAmount(value, rate).split(" ");
  return <>{amount}{unit ? <span className="ml-1 text-xs font-normal text-fg-subtle">{unit}</span> : null}</>;
}
