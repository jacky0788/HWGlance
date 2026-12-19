import { useState } from "react";
import { api, errorMessage } from "../../lib/api";

/** 「不再提醒／恢復提醒」：程式排行與定期大量寫入共用，存進設定的不提醒清單（執行檔名小寫）。 */
export function useIgnoreToggle(onSaved: (ignore: string[]) => void) {
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  async function toggle(exe: string, ignored: boolean) {
    const name = exe.toLowerCase();
    setSaving(true);
    setSaveError(null);
    try {
      const saved = await api.updateDiskIoIgnore((ignore) => {
        if (ignored) return ignore.filter((entry) => entry !== name);
        if (ignore.includes(name)) return ignore;
        if (ignore.length >= 100) throw new Error("不提醒清單已滿，請先在設定移除一個程式。");
        return [...ignore, name];
      });
      onSaved(saved.ignore);
    } catch (e) {
      setSaveError(errorMessage(e));
    } finally {
      setSaving(false);
    }
  }
  return { saving, saveError, toggle };
}
