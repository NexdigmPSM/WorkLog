import tkinter as tk
import datetime

from constants import THEMES
from config_manager import load_cfg, save_cfg


class VacationWindow:
    """휴가 관리 팝업 창"""

    @staticmethod
    def _fmt_day8(hours: float) -> str:
        """8시간=1일 기준으로 D.H 형식(예: 1.5일 = 1일 5시간)으로 표시."""
        total_h = int(round(hours))
        days = total_h // 8
        rem_h = total_h % 8
        return f"{days}.{rem_h}일"

    @staticmethod
    def _parse_nonneg_int(raw: str, default: int = 0) -> int:
        try:
            return max(0, int(raw))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _owned_total_hours_from_cfg(cfg: dict) -> int:
        if "total_vacation_hours" in cfg:
            return VacationWindow._parse_nonneg_int(cfg["total_vacation_hours"], 15 * 8)
        days = VacationWindow._parse_nonneg_int(cfg["total_vacation_days"], 15)
        return days * 8

    def __init__(self, parent, history, current_week=None, theme=None):
        self.win = tk.Toplevel(parent)
        self.win.title("휴가 관리")
        self.win.geometry("520x660")
        self.win.minsize(500, 620)
        self.win.resizable(False, True)

        _t     = theme if theme else THEMES["라이트"]
        BG     = _t["BG"]
        CARD   = _t["CARD"]
        HDR_BG = _t["HDR_BG"]
        HDR_FG = _t["HDR_FG"]
        ACCENT = _t["ACCENT"]
        TEXT   = _t["TEXT"]
        MUTED  = _t["MUTED"]
        GREEN  = _t["GREEN"]
        BORDER = _t["BORDER"]
        ROWS   = _t["ROWS"]

        self.win.configure(bg=BG)
        self._BG = BG; self._CARD = CARD; self._ACCENT = ACCENT
        self._TEXT = TEXT; self._MUTED = MUTED; self._GREEN = GREEN
        self._BORDER = BORDER; self._ROWS = ROWS

        cfg = load_cfg()
        owned_total_h = self._owned_total_hours_from_cfg(cfg)
        self._owned_days_var = tk.StringVar(value=str(owned_total_h // 8))
        self._owned_hours_var = tk.StringVar(value=str(owned_total_h % 8))

        # 모든 주 데이터 수집 (current_week 와 history 중복 주차 제거)
        all_weeks_map = {}
        for week in history:
            ws = week.get("week_start")
            if ws:
                all_weeks_map[ws] = week
        if current_week and current_week.get("week_start"):
            all_weeks_map[current_week["week_start"]] = current_week
        all_weeks = list(all_weeks_map.values())

        # 월별 휴가 집계
        self._monthly = {}  # "YYYY-MM" -> {"full_days": int, "partial_h": float}
        for week in all_weeks:
            for day in week.get("days", []):
                date_str = day.get("date", "")
                if not date_str:
                    continue
                try:
                    d = datetime.datetime.strptime(date_str, "%Y-%m-%d").date()
                except Exception:
                    continue
                mk = d.strftime("%Y-%m")
                if mk not in self._monthly:
                    self._monthly[mk] = {"full_days": 0, "partial_h": 0.0}
                day_off = day.get("day_off", "")
                if day_off == "휴가":
                    self._monthly[mk]["full_days"] += 1
                elif day.get("adj", 0) > 0:
                    self._monthly[mk]["partial_h"] += float(day.get("adj", 0))

        # ── 헤더 ──────────────────────────────────────────────────────────────
        banner = tk.Frame(self.win, bg=HDR_BG, pady=6)
        banner.pack(fill="x")
        tk.Label(banner, text="휴가 관리",
                 font=("Malgun Gothic", 17, "bold"),
                 fg=HDR_FG, bg=HDR_BG).pack()

        # ── 보유 연차 설정 ─────────────────────────────────────────────────────
        setting_frame = tk.Frame(self.win, bg=CARD, padx=16, pady=10)
        setting_frame.pack(fill="x", padx=10, pady=(10, 4))
        setting_frame.columnconfigure(0, weight=0, minsize=84)
        setting_frame.columnconfigure(1, weight=0, minsize=58)
        setting_frame.columnconfigure(2, weight=0, minsize=34)
        setting_frame.columnconfigure(3, weight=0, minsize=58)
        setting_frame.columnconfigure(4, weight=1)
        setting_frame.columnconfigure(5, weight=0)

        tk.Label(setting_frame, text="보유 연차",
             font=("Malgun Gothic", 13), fg=MUTED, bg=CARD,
             anchor="w").grid(row=0, column=0, sticky="w")

        vcmd = self.win.register(lambda s: s.isdigit() or s == "")
        tk.Entry(
            setting_frame, textvariable=self._owned_days_var,
            width=5, font=("Malgun Gothic", 13), justify="center",
            validate="key", validatecommand=(vcmd, "%P"),
            bg=CARD, fg=TEXT, insertbackground=TEXT, relief="flat",
            highlightthickness=1, highlightbackground=BORDER,
        ).grid(row=0, column=1, padx=(6, 8), sticky="w")

        tk.Label(setting_frame, text="일",
                 font=("Malgun Gothic", 12), fg=MUTED, bg=CARD,
                 anchor="w").grid(row=0, column=2, sticky="w")

        tk.Entry(
            setting_frame, textvariable=self._owned_hours_var,
            width=5, font=("Malgun Gothic", 13), justify="center",
            validate="key", validatecommand=(vcmd, "%P"),
            bg=CARD, fg=TEXT, insertbackground=TEXT, relief="flat",
            highlightthickness=1, highlightbackground=BORDER,
        ).grid(row=0, column=3, padx=(4, 8), sticky="w")

        tk.Label(setting_frame, text="시간  (= 1일 8시간 기준)",
                 font=("Malgun Gothic", 12), fg=MUTED, bg=CARD,
                 anchor="w").grid(row=0, column=4, sticky="w")

        tk.Button(
            setting_frame, text="저장",
            font=("Malgun Gothic", 11), bg=ACCENT, fg="white",
            relief="flat", padx=12, cursor="hand2",
            command=self._save_owned_vacation,
        ).grid(row=0, column=5, sticky="e")

        # ── 구분선 ────────────────────────────────────────────────────────────
        tk.Frame(self.win, bg=BORDER, height=1).pack(fill="x", padx=10, pady=(2, 0))

        # ── 월별 현황 (스크롤 가능) ───────────────────────────────────────────
        tk.Label(self.win, text="월별 사용 현황",
                 font=("Malgun Gothic", 11, "bold"),
                 fg=MUTED, bg=BG).pack(anchor="w", padx=16, pady=(8, 2))

        tbl_outer = tk.Frame(self.win, bg=CARD)
        tbl_outer.pack(fill="both", expand=True, padx=10)

        # 헤더 행 (스크롤 영역 밖 고정)
        hdr = tk.Frame(tbl_outer, bg=CARD)
        hdr.pack(fill="x")
        col_mins = [156, 88, 88, 102]
        for col, lbl in enumerate(["월", "휴가(일)", "휴가(h)", "합산(일)"]):
            hdr.columnconfigure(col, weight=1, minsize=col_mins[col])
            tk.Label(hdr, text=lbl,
                     font=("Malgun Gothic", 11, "bold"),
                     fg=MUTED, bg=CARD, anchor="center").grid(
                         row=0, column=col, padx=6, pady=4, sticky="ew")

        tk.Frame(tbl_outer, bg=BORDER, height=1).pack(fill="x")

        # 스크롤 영역
        canvas = tk.Canvas(tbl_outer, bg=CARD, highlightthickness=0)
        scrollbar = tk.Scrollbar(tbl_outer, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        inner = tk.Frame(canvas, bg=CARD)
        canvas_win = canvas.create_window((0, 0), window=inner, anchor="nw")

        def _on_inner_configure(e):
            canvas.configure(scrollregion=canvas.bbox("all"))
        inner.bind("<Configure>", _on_inner_configure)

        def _on_canvas_configure(e):
            canvas.itemconfig(canvas_win, width=e.width)
        canvas.bind("<Configure>", _on_canvas_configure)

        # 마우스 휠 스크롤
        def _on_mousewheel(e):
            canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")
        canvas.bind_all("<MouseWheel>", _on_mousewheel)
        self.win.protocol("WM_DELETE_WINDOW",
                          lambda: (canvas.unbind_all("<MouseWheel>"), self.win.destroy()))

        sorted_months = sorted(self._monthly.keys(), reverse=True)
        for r, mk in enumerate(sorted_months):
            row_bg = ROWS[r % 2]
            row = tk.Frame(inner, bg=row_bg)
            row.pack(fill="x")
            for col in range(4):
                row.columnconfigure(col, weight=1, minsize=col_mins[col])
            fd  = self._monthly[mk]["full_days"]
            ph  = self._monthly[mk]["partial_h"]
            tot_h = fd * 8 + ph
            y, m = mk.split("-")
            vals = [
                f"{y}년 {int(m):02d}월",
                f"{fd}일",
                f"{ph:.0f}h",
                self._fmt_day8(tot_h),
            ]
            anchors = ["w", "center", "center", "center"]
            for col, txt in enumerate(vals):
                tk.Label(row, text=txt,
                         font=("Malgun Gothic", 12),
                         fg=TEXT, bg=row_bg, anchor=anchors[col]).grid(
                             row=0, column=col, padx=6, pady=6, sticky="ew")

        if not sorted_months:
            tk.Label(inner, text="사용 내역이 없습니다.",
                     font=("Malgun Gothic", 12), fg=MUTED, bg=CARD,
                     pady=14).pack()

        # ── 구분선 ────────────────────────────────────────────────────────────
        tk.Frame(self.win, bg=BORDER, height=1).pack(fill="x", padx=10, pady=(6, 0))

        # ── 요약 ──────────────────────────────────────────────────────────────
        self._sum_frame = tk.Frame(self.win, bg=CARD, padx=16, pady=10)
        self._sum_frame.pack(fill="x", padx=10, pady=(6, 12))
        self._render_summary()

    # ── 내부 메서드 ───────────────────────────────────────────────────────────
    def _render_summary(self):
        for w in self._sum_frame.winfo_children():
            w.destroy()

        total_full    = sum(v["full_days"] for v in self._monthly.values())
        total_partial = sum(v["partial_h"] for v in self._monthly.values())
        total_used    = total_full + total_partial / 8.0
        total_used_h  = total_full * 8 + total_partial

        owned_days = self._parse_nonneg_int(self._owned_days_var.get(), 15)
        owned_hours = self._parse_nonneg_int(self._owned_hours_var.get(), 0)
        owned_total_h = owned_days * 8 + owned_hours
        remaining = owned_total_h / 8.0 - total_used
        remaining_h = owned_total_h - total_used_h

        for lbl, val, color in [
            ("총 사용 연차",
             f"{total_full}일  +  {total_partial:.0f}h  =  {self._fmt_day8(total_used_h)}",
             self._ACCENT),
            ("잔여 연차",
             self._fmt_day8(remaining_h),
             self._GREEN if remaining >= 0 else "#E74C3C"),
        ]:
            row = tk.Frame(self._sum_frame, bg=self._CARD)
            row.pack(fill="x", pady=3)
            row.columnconfigure(0, minsize=110)
            row.columnconfigure(1, weight=1)
            tk.Label(row, text=lbl,
                     font=("Malgun Gothic", 12), fg=self._MUTED,
                     bg=self._CARD, anchor="w").grid(row=0, column=0, sticky="w")
            tk.Label(row, text=val,
                     font=("Malgun Gothic", 13, "bold"),
                     fg=color, bg=self._CARD,
                     anchor="w").grid(row=0, column=1, padx=(6, 0), sticky="w")

    def _save_owned_vacation(self):
        days = self._parse_nonneg_int(self._owned_days_var.get(), 15)
        hours = self._parse_nonneg_int(self._owned_hours_var.get(), 0)

        # 입력 시간이 8 이상이면 자동으로 일수로 환산
        days += hours // 8
        hours = hours % 8
        total_h = days * 8 + hours

        self._owned_days_var.set(str(days))
        self._owned_hours_var.set(str(hours))
        cfg = load_cfg()
        cfg["total_vacation_hours"] = total_h
        cfg["total_vacation_days"] = days
        save_cfg(cfg)
        self._render_summary()
