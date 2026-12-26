// 點溫度總覽或硬碟的一列、任何一張卡片跳出的「詳細資訊」：規格＋所有讀數，開著時跟著快照一起更新。
// 內容由後端 src/hwglance/sensors/details.py 整理好（GET /api/device?id=），這裡只負責排版：
// 規格是標題下面的一條，其他分兩欄（窄的時候一欄），欄位多的表格在最下面佔滿整排。每一段的內容在 DetailSection.tsx。
import { CircuitBoard, Cpu, Droplets, EthernetPort, Gpu, HardDrive, Info, MemoryStick, Thermometer, X, Zap } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, errorMessage } from "../../lib/api";
import type { DetailSection, Device, DeviceDetail, Kind } from "../../types";
import { Explain, Facts, Section } from "./DetailSection";

const ICONS: Record<Kind, LucideIcon> = {
  cpu: Cpu, gpu: Gpu, board: CircuitBoard, cooler: Droplets, memory: MemoryStick, storage: HardDrive, network: EthernetPort, psu: Zap,
  other: Thermometer,
};

// 哪些段落放右欄（後端 details.py 的段落名稱，tests/test_details.py 會比對）；沒列到的在左欄，照後端的順序
const RIGHT: Partial<Record<Kind, string[]>> = {
  cpu: ["時脈", "每個核心"],
  gpu: ["顯存", "顯存被誰佔用", "PCIe 傳輸"],
  board: ["電壓"],
  memory: ["虛擬記憶體"],
  storage: ["健康", "空間"],
};
const OTHERS = "其他讀數"; // 沒有歸類的感測器：每種硬體都放右欄
const WIDE = ["插槽"]; // 欄位多，佔滿整排

function columns(sections: DetailSection[], kind: Kind): DetailSection[][] {
  const right = sections.filter((s) => s.title === OTHERS || RIGHT[kind]?.includes(s.title));
  const left = sections.filter((s) => !right.includes(s));
  if (left.length > 0 && right.length > 0) return [left, right];
  const half = Math.ceil(sections.length / 2); // 有一邊是空的（讀得到的東西少）就照順序平分
  return [sections.slice(0, half), sections.slice(half)].filter((c) => c.length > 0);
}

function Body({ data }: { data: DeviceDetail }) {
  const facts = data.sections.filter((s) => s.facts);
  const wide = data.sections.filter((s) => WIDE.includes(s.title));
  const rest = data.sections.filter((s) => !s.facts && !wide.includes(s));
  if (data.sections.length === 0) {
    return <p className="m-0 py-6 text-center text-sm text-fg-muted">這台電腦讀不到它的其他資料</p>;
  }
  return (
    <>
      {facts.map((s) => <Facts key={s.title} rows={s.rows ?? []} />)}
      {rest.length > 0 ? (
        <div className="detail-cols">
          {columns(rest, data.kind).map((column, i) => (
            <div key={i} className="flex min-w-0 flex-col gap-5">
              {column.map((s) => <Section key={s.title} section={s} />)}
            </div>
          ))}
        </div>
      ) : null}
      {wide.map((s) => <Section key={s.title} section={s} />)}
    </>
  );
}

export function DetailDialog({ deviceId, device, interval, onClose }: {
  deviceId: string | null;
  device: Device | null; // 快照裡的同一個硬體：詳細資料還沒到之前，標題先用它
  interval: number;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const [data, setData] = useState<DeviceDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [explain, setExplain] = useState(false);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (deviceId && !dialog.open) {
      dialog.showModal();
      body.current?.focus(); // 不然瀏覽器會停在第一顆按鈕上、畫出焦點框；停在內容上，方向鍵可以直接捲
    }
    if (!deviceId && dialog.open) dialog.close();
  }, [deviceId]);

  useEffect(() => {
    if (!deviceId) return;
    let cancelled = false;
    let timer: number | undefined;
    setData(null);
    setError(null);
    if (body.current) body.current.scrollTop = 0;
    const load = async () => {
      if (!document.hidden) {
        try {
          const d = await api.device(deviceId);
          if (!cancelled) {
            setData(d);
            setError(null);
          }
        } catch (e) {
          if (!cancelled) setError(errorMessage(e));
        }
      }
      if (!cancelled) timer = window.setTimeout(() => void load(), Math.max(1, interval) * 1000);
    };
    void load();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [deviceId, interval]);

  const kind = data?.kind ?? device?.kind ?? "other";
  const Icon = ICONS[kind] ?? Thermometer;
  const title = data?.name ?? device?.name ?? "";
  const sub = data?.sub ?? device?.sub ?? "";
  const notes = data?.sections.some((s) => s.note || s.rows?.some((r) => r.note) || s.ranking?.summary?.some((r) => r.note));

  return (
    <dialog ref={ref} onClose={onClose} aria-labelledby="detail-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose(); // 點視窗外面（背景）關掉
      }}
      className={`kind-${kind} m-auto w-[min(64rem,95vw)] max-w-none max-h-[94vh] overflow-hidden rounded-2xl border border-line-strong bg-surface text-fg p-0 backdrop:bg-black/60`}>
      <div className="flex max-h-[94vh] flex-col">
        <header className="card-head flex items-center gap-2.5 border-b border-line px-4 py-2">
          <span className="grid size-6 shrink-0 place-items-center rounded-md bg-(--kind) text-(--on-kind)">
            <Icon className="size-4" aria-hidden />
          </span>
          <h2 id="detail-title" className="m-0 min-w-0 truncate text-base font-semibold" title={title}>{title}</h2>
          {sub && !title.includes(sub) ? <span className="shrink-0 text-xs text-fg-muted">{sub}</span> : null}
          <span className="flex-1" />
          {notes ? (
            <button type="button" aria-pressed={explain} onClick={() => setExplain(!explain)}
              title="每個名詞是什麼意思（滑過有虛線的名稱也看得到）"
              className={`shrink-0 flex items-center gap-1 rounded-lg px-2 py-1 text-xs cursor-pointer hover:text-fg ${explain ? "bg-surface-2 text-fg" : "text-fg-muted"}`}>
              <Info className="size-3.5" aria-hidden />說明
            </button>
          ) : null}
          <button type="button" onClick={onClose} aria-label="關閉"
            className="shrink-0 rounded-lg p-1.5 text-fg-muted hover:bg-surface-2 hover:text-fg cursor-pointer">
            <X className="size-4" aria-hidden />
          </button>
        </header>
        <div ref={body} tabIndex={-1} className="relative flex flex-col gap-4 overflow-y-auto px-4 pt-3 pb-4 outline-none!">
          {error && data ? <p role="alert" className="m-0 text-xs text-warm">更新失敗：{error}（顯示的是上一次的數字）</p> : null}
          {data == null ? (
            <p className="m-0 py-6 text-sm text-fg-muted text-center">{error ?? "讀取中…"}</p>
          ) : (
            <Explain value={explain}><Body data={data} /></Explain>
          )}
        </div>
      </div>
    </dialog>
  );
}
