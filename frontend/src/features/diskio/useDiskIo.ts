import { useEffect, useState } from "react";
import { api, errorMessage } from "../../lib/api";
import type { DiskIoRange, DiskIoStatus } from "../../types";

export function useDiskIo(range: DiskIoRange, revision: number) {
  const [latest, setLatest] = useState<{ range: DiskIoRange; status: DiskIoStatus } | null>(null);
  const [failure, setFailure] = useState<{ range: DiskIoRange; message: string } | null>(null);

  useEffect(() => {
    let timer = 0;
    let request: AbortController | null = null;

    async function tick() {
      if (document.hidden) return;
      const current = new AbortController();
      request = current;
      try {
        const status = await api.diskio(range, current.signal);
        if (current.signal.aborted) return;
        setLatest({ range, status });
        setFailure(null);
      } catch (e) {
        if (!current.signal.aborted) setFailure({ range, message: errorMessage(e) });
      } finally {
        if (!current.signal.aborted) {
          request = null;
          timer = window.setTimeout(tick, 10_000);
        }
      }
    }

    function pause() {
      window.clearTimeout(timer);
      request?.abort();
      request = null;
    }

    function onVisibility() {
      pause();
      if (!document.hidden) void tick();
    }

    document.addEventListener("visibilitychange", onVisibility);
    void tick();
    return () => {
      pause();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [range, revision]);

  return {
    status: latest?.status ?? null,
    ranked: latest?.range === range,
    error: failure?.range === range ? failure.message : null,
  };
}
