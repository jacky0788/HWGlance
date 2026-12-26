import { number } from "../../lib/format";
import type { DiskIoProcess, DiskIoStatus } from "../../types";

export type Disk = DiskIoStatus["disks"][number];

export const DISK_IO_LEVEL = {
  ok: { label: "正常", style: "level-ok" },
  warn: { label: "注意", style: "level-warm" },
  hot: { label: "警告", style: "level-hot" },
  collecting: { label: "收集中", style: "level-none" },
};

export const ignoreButton = "shrink-0 rounded-lg border border-line px-2 py-1 text-xs text-fg-muted hover:border-line-strong hover:text-fg cursor-pointer disabled:opacity-50";

// 短時間大量寫入的程式屬於哪種工作（後端 situations.kind_of）
export const CATEGORY_LABEL = { update: "Windows 更新", install: "下載／安裝", copy: "複製／解壓縮" };

export const levelBadgeClass = "rounded-full bg-(--level-soft) px-2 py-0.5 text-xs font-semibold text-(--level)";

const tenths = new Intl.NumberFormat("zh-TW", { maximumFractionDigits: 1 });
const whole = new Intl.NumberFormat("zh-TW", { maximumFractionDigits: 0 });

/** 讀寫量、TBW、年數用：未滿 100 留一位小數，100 以上取整數（18.3 GB、103 GB、600 TB），不顯示 18.288 這種長小數。 */
export function short(value: number | null): string {
  if (value == null) return "—";
  return Math.abs(value) < 100 ? tenths.format(value) : whole.format(value);
}

// 門檻、SMART 與 TBW 一律用十進位單位。
export function ioAmount(value: number | null, rate = false): string {
  if (value == null) return "—";
  const suffix = rate ? "/s" : "";
  if (value >= 1e12) return `${short(value / 1e12)} TB${suffix}`;
  if (value >= 1e9) return `${short(value / 1e9)} GB${suffix}`;
  if (value >= 1e6) return `${short(value / 1e6)} MB${suffix}`;
  if (value >= 1e3) return `${short(value / 1e3)} KB${suffix}`;
  return `${number(value)} B${suffix}`;
}

/** 後端給的原因；同名的好幾個程序合成一列時，原因說的是寫最多的那個 */
export function reasonOf(row: DiskIoProcess): string {
  const text = row.reasons.join("");
  return text && row.count ? `寫最多的那個程序：${text}` : text;
}

/** 寫了幾分鐘：2 小時以上換成小時（7 天的合計會到上千分鐘） */
export function minutes(value: number): string {
  if (!value) return "—";
  return value < 120 ? `${value} 分鐘` : `${short(value / 60)} 小時`;
}

export const ranges = [
  { value: "1h", text: "1 小時" },
  { value: "today", text: "今天" },
  { value: "7d", text: "7 天" },
] as const;
