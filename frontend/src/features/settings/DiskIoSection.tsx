import type { Device, DiskIoSettings } from "../../types";

const thresholds = [
  { key: "diskWarnGB", label: "SSD 注意", min: 0.5 },
  { key: "diskHotGB", label: "SSD 警告", min: 0.5 },
  { key: "procWarnGB", label: "程式注意", min: 0.1 },
  { key: "procHotGB", label: "程式警告", min: 0.1 },
] as const;

type Threshold = typeof thresholds[number]["key"];
type Draft = Omit<DiskIoSettings, Threshold | "tbw"> & Record<Threshold, string> & { tbw: Record<string, string> };

export function diskIoDraft(value: DiskIoSettings): Draft {
  return {
    ...value,
    diskWarnGB: String(value.diskWarnGB),
    diskHotGB: String(value.diskHotGB),
    procWarnGB: String(value.procWarnGB),
    procHotGB: String(value.procHotGB),
    tbw: Object.fromEntries(Object.entries(value.tbw).map(([id, tb]) => [id, String(tb)])),
  };
}

export function diskIoBody(draft: Draft): DiskIoSettings {
  for (const { key, label, min } of thresholds) {
    const value = Number(draft[key]);
    if (!(min <= value && value <= 1000)) throw new Error(`${label}門檻須在 ${min}～1,000 GB／小時。`);
  }
  const diskWarnGB = Number(draft.diskWarnGB);
  const diskHotGB = Number(draft.diskHotGB);
  const procWarnGB = Number(draft.procWarnGB);
  const procHotGB = Number(draft.procHotGB);
  if (diskHotGB < diskWarnGB || procHotGB < procWarnGB) {
    throw new Error("SSD 和程式的警告門檻都須大於或等於注意門檻。");
  }
  const tbw = Object.fromEntries(Object.entries(draft.tbw).filter(([, tb]) => tb.trim() !== "").map(([id, tb]) => {
    const value = Number(tb);
    if (!(10 <= value && value <= 100_000)) throw new Error("TBW 須在 10～100,000 TB，留空會自動估計。");
    return [id, value];
  }));
  return { notify: draft.notify, diskWarnGB, diskHotGB, procWarnGB, procHotGB, tbw, ignore: draft.ignore };
}

const input = "w-full rounded-md border border-line bg-surface-2 px-2 py-1 num text-right";

export function DiskIoSection({ value, disks, onChange }: {
  value: Draft;
  disks: Pick<Device, "id" | "name">[];
  onChange: (draft: Draft) => void;
}) {
  return (
    <section id="settings-diskio" aria-labelledby="settings-diskio-title" className="space-y-3">
      <h3 id="settings-diskio-title" className="m-0 text-sm font-semibold">硬碟讀寫監控</h3>
      <label className="flex items-center gap-2 text-sm cursor-pointer">
        <input type="checkbox" className="size-4 accent-(--accent)" checked={value.notify}
          onChange={(e) => onChange({ ...value, notify: e.target.checked })} />
        發現持續寫入或寫入量超出額度時顯示系統匣通知
      </label>
      <fieldset className="m-0 min-w-0 rounded-xl border border-line px-3 pb-3">
        <legend className="px-1 text-xs text-fg-muted">寫入門檻（GB／小時）</legend>
        <div className="grid grid-cols-2 gap-2 text-sm">
          {thresholds.map(({ key, label, min }) => (
            <label key={key} className="flex min-w-0 flex-col gap-1">
              <span className="text-xs text-fg-muted">{label}</span>
              <input type="number" min={min} max={1000} step="any" className={input} value={value[key]}
                onChange={(e) => onChange({ ...value, [key]: e.target.value })} />
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset className="m-0 min-w-0 space-y-2 rounded-xl border border-line px-3 pb-3">
        <legend className="px-1 text-xs text-fg-muted">SSD 耐寫量（TBW，留空自動估計）</legend>
        {disks.length ? disks.map((disk) => (
          <label key={disk.id} className="grid grid-cols-[minmax(0,1fr)_6rem] items-center gap-2 text-sm">
            <span className="wrap-anywhere">{disk.name}</span>
            <input type="number" min={10} max={100000} step="any" className={input} placeholder="自動"
              aria-label={`${disk.name} 的 TBW`} value={value.tbw[disk.id] ?? ""}
              onChange={(e) => onChange({ ...value, tbw: { ...value.tbw, [disk.id]: e.target.value } })} />
          </label>
        )) : <p className="m-0 text-xs text-fg-subtle">目前沒有可設定耐寫量的 SSD。</p>}
      </fieldset>
      <fieldset className="m-0 min-w-0 rounded-xl border border-line px-3 pb-3">
        <legend className="px-1 text-xs text-fg-muted">不提醒的程式</legend>
        {value.ignore.length ? (
          <ul className="m-0 list-none divide-y divide-line p-0">
            {value.ignore.map((exe) => (
              <li key={exe} className="flex items-baseline justify-between gap-2 py-1 text-sm">
                <span className="min-w-0 wrap-anywhere">{exe}</span>
                <button type="button" aria-label={`將 ${exe} 移出不提醒清單`} className="shrink-0 text-xs text-accent hover:underline cursor-pointer"
                  onClick={() => onChange({ ...value, ignore: value.ignore.filter((name) => name !== exe) })}>移除</button>
              </li>
            ))}
          </ul>
        ) : <p className="m-0 text-xs text-fg-subtle">清單目前是空的。可以在「誰在寫」選擇不再提醒。</p>}
      </fieldset>
    </section>
  );
}
