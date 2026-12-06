"""新聞上回報的案例，依執行檔名比對。"""

KNOWN = {
    "nvdisplay.container.exe": {
        "title": "NVIDIA 驅動 621.14／621.24 被回報閒置時一直重寫記錄檔（nvlog.nvlgstg），每小時可達數 GB～30 GB",
        "date": "2026-11",
        "advice": "更新到 621.35 以後的驅動",
    },
    "nvcontainer.exe": {
        "title": "NVIDIA App 在驅動 621.47 被回報找不到遊戲啟動器時一直寫 backend.log",
        "date": "2026-12",
        "advice": "報導當時還沒修；可以先關掉 NVIDIA App",
    },
    "atieclxx.exe": {
        "title": "AMD Adrenalin 26.5～26.10 的 External Events Utility 被回報閒置時持續寫入（約 0.3～5 MB/s）",
        "date": "2026-11",
        "advice": "更新到 Adrenalin 26.11.1 以後（舊顯示卡 26.12.1）",
    },
    "codex.exe": {
        "title": "OpenAI Codex 被回報診斷記錄一直寫（約 21 天 37 TB）",
        "date": "2026-06",
        "advice": "更新到最新版",
    },
}
