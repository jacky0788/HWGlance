import { number } from "../../lib/format";
import type { DiskIoStatus } from "../../types";

export type Disk = DiskIoStatus["disks"][number];

export const DISK_IO_LEVEL = {
  ok: { label: "正常", style: "level-ok" },
  warn: { label: "注意", style: "level-warm" },
  hot: { label: "警告", style: "level-hot" },
  collecting: { label: "收集中", style: "level-none" },
};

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

export const ranges = [
  { value: "1h", text: "1 小時" },
  { value: "today", text: "今天" },
  { value: "7d", text: "7 天" },
] as const;
