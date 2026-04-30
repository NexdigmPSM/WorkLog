import os
import ctypes

# ── 경로 설정 ────────────────────────────────────────────────────────────────
LOG_DIR      = r"E:\출근"
LOG_FILE     = os.path.join(LOG_DIR, "unlock-check.log")
CONFIG_FILE  = os.path.join(LOG_DIR, "settings.json")
HISTORY_FILE = os.path.join(LOG_DIR, "weekly_history.json")
DB_FILE      = os.path.join(LOG_DIR, "attendance.db")
DAYS_OF_WEEK = ["월", "화", "수", "목", "금"]
SIGNAL_PORT  = 47613

# ── 테마 팔레트 ──────────────────────────────────────────────────────────────
THEMES = {
    "라이트": {
        "BG":     "#F0F4F8",
        "CARD":   "#FFFFFF",
        "HDR_BG": "#2C3E50",
        "HDR_FG": "#ECF0F1",
        "ACCENT": "#2980B9",
        "TEXT":   "#2C3E50",
        "MUTED":  "#95A5A6",
        "GREEN":  "#27AE60",
        "BORDER": "#DCE1EC",
        "ROWS":   ["#EDF1F7", "#DDE5F3"],
        "TODAY":  "#C8DFFF",
    },
    "다크": {
        "BG":     "#1E1E2E",
        "CARD":   "#2A2A3E",
        "HDR_BG": "#13131F",
        "HDR_FG": "#CDD6F4",
        "ACCENT": "#89B4FA",
        "TEXT":   "#CDD6F4",
        "MUTED":  "#6C7086",
        "GREEN":  "#A6E3A1",
        "BORDER": "#45475A",
        "ROWS":   ["#2A2A3E", "#313244"],
        "TODAY":  "#3D405B",
    },
    "민트": {
        "BG":     "#F0FAF7",
        "CARD":   "#FFFFFF",
        "HDR_BG": "#1A7A5E",
        "HDR_FG": "#ECFDF5",
        "ACCENT": "#059669",
        "TEXT":   "#134E4A",
        "MUTED":  "#6B7280",
        "GREEN":  "#10B981",
        "BORDER": "#D1FAE5",
        "ROWS":   ["#ECFDF5", "#D1FAE5"],
        "TODAY":  "#A7F3D0",
    },
}

# ── Windows API 핸들 ─────────────────────────────────────────────────────────
user32   = ctypes.windll.user32
psapi    = ctypes.windll.psapi
kernel32 = ctypes.windll.kernel32
