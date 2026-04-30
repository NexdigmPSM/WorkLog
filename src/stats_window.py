import tkinter as tk
from tkinter import ttk

from constants import THEMES
from status_pipeline import get_status_badge_color
from time_utils import parse_ymd_date


class WeeklyStatsWindow:
    """주간 근태 통계 팝업 창"""

    def __init__(self, parent, history, current_week=None, theme=None):
        self.win = tk.Toplevel(parent)
        self.win.title("주간 근태 통계")
        self.win.geometry("860x600")
        self.win.minsize(820, 560)
        self.win.resizable(True, True)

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
        BOX_BG = _t["ROWS"][0]
        self._C = dict(BG=BG, CARD=CARD, HDR_BG=HDR_BG, HDR_FG=HDR_FG,
                       ACCENT=ACCENT, TEXT=TEXT, MUTED=MUTED, GREEN=GREEN,
                       BORDER=BORDER, ROWS=ROWS)

        self.win.configure(bg=BG)

        # current_week 와 history 중복 주차 제거
        history_map = {}
        for rec in history:
            ws = rec.get("week_start")
            if ws:
                history_map[ws] = rec
        if current_week and current_week.get("week_start"):
            history_map[current_week["week_start"]] = current_week
        self.history = sorted(
            history_map.values(),
            key=lambda r: r.get("week_start", ""),
            reverse=True,
        )

        # ── 헤더 ──────────────────────────────────────────────────────────────
        banner = tk.Frame(self.win, bg=HDR_BG, pady=6)
        banner.pack(fill="x")
        tk.Label(banner, text="주간 근태 통계",
                 font=("Malgun Gothic", 17, "bold"),
                 fg=HDR_FG, bg=HDR_BG).pack()

        # ── 요약 통계 카드 ────────────────────────────────────────────────────
        past         = [r for r in self.history if not r.get("is_current")]
        total_weeks  = len(past)
        avg_min      = (sum(r.get("total_min", 0) for r in past) / total_weeks) if total_weeks > 0 else 0
        avg_h, avg_m = int(avg_min // 60), int(avg_min % 60)
        weeks_over40 = sum(1 for r in past if r.get("total_min", 0) >= 2400)
        achieve_rate = f"{weeks_over40 / total_weeks * 100:.0f}%" if total_weeks > 0 else "-"

        sum_frame = tk.Frame(self.win, bg=CARD, padx=10, pady=8)
        sum_frame.pack(fill="x", padx=10, pady=(8, 4))
        for col, (lbl, val) in enumerate([
            ("총 기록 주수",   f"{total_weeks}주"),
            ("평균 주간 근무", f"{avg_h:02d}:{avg_m:02d}" if total_weeks > 0 else "-"),
            ("40시간 달성",   f"{weeks_over40}주"),
            ("달성률",        achieve_rate),
        ]):
            box = tk.Frame(sum_frame, bg=BOX_BG, padx=12, pady=6)
            box.grid(row=0, column=col, padx=6, sticky="ew")
            sum_frame.columnconfigure(col, weight=1)
            tk.Label(box, text=lbl, font=("Malgun Gothic", 10), fg=MUTED, bg=BOX_BG).pack()
            tk.Label(box, text=val, font=("Malgun Gothic", 17, "bold"), fg=ACCENT, bg=BOX_BG).pack()

        # ── 메인 영역 ─────────────────────────────────────────────────────────
        content = tk.Frame(self.win, bg=BG)
        content.pack(fill="both", expand=True, padx=10, pady=4)

        left = tk.Frame(content, bg=CARD, width=180)
        left.pack(side="left", fill="y", padx=(0, 4))
        left.pack_propagate(False)
        tk.Label(left, text="주간 목록", font=("Malgun Gothic", 12, "bold"),
                 fg=MUTED, bg=CARD, pady=6).pack()

        lb_frame = tk.Frame(left, bg=CARD)
        lb_frame.pack(fill="both", expand=True, padx=4, pady=(0, 8))
        sb = tk.Scrollbar(lb_frame, orient="vertical")
        self.listbox = tk.Listbox(
            lb_frame, font=("Malgun Gothic", 12),
            selectbackground=ACCENT, selectforeground="white",
            bg=CARD, fg=TEXT, relief="flat", bd=0,
            activestyle="none", yscrollcommand=sb.set)
        sb.config(command=self.listbox.yview)
        sb.pack(side="right", fill="y")
        self.listbox.pack(side="left", fill="both", expand=True)

        for rec in self.history:
            ws       = parse_ymd_date(rec["week_start"])
            we       = parse_ymd_date(rec["week_end"])
            entry    = ("▶ 이번 주" if rec.get("is_current")
                        else f"{ws.strftime('%m/%d')}~{we.strftime('%m/%d')}")
            achieved = " ✓" if rec.get("total_min", 0) >= 2400 else ""
            self.listbox.insert("end", f"{entry}{achieved}")

        self.detail_frame = tk.Frame(content, bg=CARD)
        self.detail_frame.pack(side="left", fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._on_week_select)
        if self.history:
            self.listbox.selection_set(0)
            self._show_detail(0)

    # ── 내부 메서드 ───────────────────────────────────────────────────────────
    def _on_week_select(self, event):
        sel = self.listbox.curselection()
        if sel:
            self._show_detail(sel[0])

    def _show_detail(self, idx):
        rec = self.history[idx]
        for w in self.detail_frame.winfo_children():
            w.destroy()

        CARD   = self._C["CARD"]
        ACCENT = self._C["ACCENT"]
        TEXT   = self._C["TEXT"]
        MUTED  = self._C["MUTED"]
        GREEN  = self._C["GREEN"]
        BORDER = self._C["BORDER"]
        ROWS   = self._C["ROWS"]

        is_cur = rec.get("is_current", False)
        ws = parse_ymd_date(rec["week_start"])
        we = parse_ymd_date(rec["week_end"])

        title = ("이번 주" if is_cur
                 else f"{ws.strftime('%Y년 %m월 %d일')} ~ {we.strftime('%m월 %d일')} 주")
        tk.Label(self.detail_frame, text=title,
                 font=("Malgun Gothic", 14, "bold"),
                 fg=ACCENT if is_cur else TEXT, bg=CARD, anchor="w"
                 ).pack(fill="x", padx=12, pady=(10, 4))
        tk.Frame(self.detail_frame, bg=BORDER, height=1).pack(fill="x", padx=12)

        tbl = tk.Frame(self.detail_frame, bg=CARD, padx=12, pady=8)
        tbl.pack(fill="x")
        columns = [
            ("요일", 54, 0),
            ("날짜", 74, 0),
            ("출근", 70, 1),
            ("퇴근", 70, 1),
            ("휴가(h)", 76, 0),
            ("근무시간", 94, 1),
            ("", 30, 0),
        ]
        for col, (_h, _min, _w) in enumerate(columns):
            tbl.grid_columnconfigure(col, minsize=_min, weight=_w)
        for col, (h, _min, _w) in enumerate(columns):
            tk.Label(tbl, text=h, font=("Malgun Gothic", 10, "bold"),
                     fg=MUTED, bg=CARD, anchor="w"
                     ).grid(row=0, column=col, padx=4, pady=(0, 4), sticky="ew")
        tk.Frame(tbl, bg=BORDER, height=1).grid(
            row=1, column=0, columnspan=7, sticky="ew", pady=(0, 2))

        for i, day in enumerate(rec.get("days", [])):
            rbg      = ROWS[i % 2]
            work_min = day.get("work_min", 0)
            has_data = bool(day.get("start"))
            day_off  = day.get("day_off", "")
            adj      = int(day.get("adj", 0) or 0)
            # 휴가(h): 휴가 1일은 8h, 휴일은 0h, 평일은 조정시간(adj)만 반영
            if day_off == "휴가":
                vac_h = 8
            elif day_off == "휴일":
                vac_h = 0
            else:
                vac_h = (adj if adj > 0 else 0)
            vac_h_str = f"{vac_h}h" if vac_h > 0 else ""
            # 탄력근무제: 11:00 이전 출근 + 16:00 이후 퇴근이면 정상 근무
            start_str = day.get("start", "")
            end_str   = day.get("end", "")
            try:
                ok = (has_data and not day_off
                      and start_str <= "11:00"
                      and end_str   >= "16:00")
            except Exception:
                ok = False
            if day_off:
                badge_color = get_status_badge_color(day_off)
                vals  = [day.get("day", ""), day.get("date", "")[5:],
                         day_off, "", vac_h_str or "-", "08:00", "✓"]
                fgs   = [TEXT, MUTED, badge_color, MUTED, ACCENT, badge_color, GREEN]
                bolds = [True, False, True, False, True, True, False]
            else:
                vals  = [day.get("day", ""), day.get("date", "")[5:],
                         day.get("start", "") or "-", day.get("end", "") or "-",
                         vac_h_str or "-",
                         day.get("work", "") or "-",
                         "✓" if ok else ("·" if has_data else "")]
                fgs   = [TEXT, MUTED, TEXT, TEXT,
                         ACCENT if vac_h > 0 else MUTED,
                         GREEN if ok else TEXT, GREEN if ok else MUTED]
                bolds = [True, False, False, False, vac_h > 0, True, False]

            for col, (val, fg, bold) in enumerate(zip(vals, fgs, bolds)):
                font = ("Malgun Gothic", 12, "bold" if bold else "normal")
                tk.Label(tbl, text=val, font=font, fg=fg, bg=rbg,
                         anchor="w"
                         ).grid(row=i + 2, column=col, padx=4, pady=3, sticky="ew")

        tk.Frame(tbl, bg=BORDER, height=1).grid(
            row=7, column=0, columnspan=7, sticky="ew", pady=(2, 0))

        total_min = rec.get("total_min", 0)
        total_str = rec.get("total", "00:00")
        total_vac_h = sum(
            (
                8 if d.get("day_off", "") == "휴가"
                else 0 if d.get("day_off", "") == "휴일"
                else max(0, int(d.get("adj", 0) or 0))
            )
            for d in rec.get("days", [])
        )
        pct       = min(100, total_min / 2400 * 100)
        bar_color = GREEN if pct >= 100 else ACCENT

        footer = tk.Frame(self.detail_frame, bg=CARD, padx=12, pady=6)
        footer.pack(fill="x")
        pb_frame = tk.Frame(footer, bg=CARD)
        pb_frame.pack(fill="x", pady=(0, 6))
        tk.Label(pb_frame, text="달성률  ", font=("Malgun Gothic", 12), fg=MUTED, bg=CARD).pack(side="left")
        style = ttk.Style()
        style.configure("Stat.Horizontal.TProgressbar",
                        troughcolor=BORDER, background=bar_color,
                        thickness=10, borderwidth=0)
        ttk.Progressbar(pb_frame, maximum=100, value=pct, length=260,
                        style="Stat.Horizontal.TProgressbar").pack(side="left", padx=(0, 8))
        tk.Label(pb_frame, text=f"{int(pct)}%",
                 font=("Malgun Gothic", 12, "bold"), fg=bar_color, bg=CARD).pack(side="left")

        tot_frame = tk.Frame(footer, bg=CARD)
        tot_frame.pack()
        tk.Label(tot_frame, text="총 근무시간  ",
                 font=("Malgun Gothic", 13), fg=MUTED, bg=CARD).pack(side="left")
        tk.Label(tot_frame, text=total_str,
                 font=("Malgun Gothic", 23, "bold"), fg=bar_color, bg=CARD).pack(side="left")
        tk.Label(tot_frame, text="  / 40:00",
                 font=("Malgun Gothic", 13), fg=MUTED, bg=CARD).pack(side="left")

        vac_frame = tk.Frame(footer, bg=CARD)
        vac_frame.pack(pady=(4, 0))
        tk.Label(vac_frame, text="총 휴가시간  ",
             font=("Malgun Gothic", 12), fg=MUTED, bg=CARD).pack(side="left")
        tk.Label(vac_frame, text=f"{total_vac_h}h",
             font=("Malgun Gothic", 13, "bold"), fg=ACCENT, bg=CARD).pack(side="left")
