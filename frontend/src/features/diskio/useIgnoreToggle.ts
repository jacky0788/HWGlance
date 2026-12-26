import { useState } from "react";
import { api, errorMessage } from "../../lib/api";

export interface IgnoreList {
  has: (exe: string, fallback: boolean) => boolean; // 剛存過就看存的清單，不然用後端給的
  saving: boolean;
  error: string | null;
  toggle: (exe: string, ignored: boolean) => Promise<void>;
}

/** 「不再提醒／恢復提醒」：頁首清單與程式排行共用，存進設定的不提醒清單（執行檔名小寫）。 */
export function useIgnoreToggle(saved: string[] | null, onSaved: (ignore: string[]) => void): IgnoreList {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function toggle(exe: string, ignored: boolean) {
    const name = exe.toLowerCase();
    setSaving(true);
    setError(null);
    try {
      const settings = await api.updateDiskIoIgnore((ignore) => {
        if (ignored) return ignore.filter((entry) => entry !== name);
        if (ignore.includes(name)) return ignore;
        if (ignore.length >= 100) throw new Error("不提醒清單已滿，請先在設定移除一個程式。");
        return [...ignore, name];
      });
      onSaved(settings.ignore);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setSaving(false);
    }
  }
  return { has: (exe, fallback) => saved?.includes(exe.toLowerCase()) ?? fallback, saving, error, toggle };
}
