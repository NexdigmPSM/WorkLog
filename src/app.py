import tkinter as tk
from tkinter import ttk
from tkinter import filedialog, messagebox
import threading
import os
import sys
import traceback
import datetime
import logging
import ctypes
import socket
from PIL import Image, ImageDraw
import pystray

from constants import THEMES, DAYS_OF_WEEK, SIGNAL_PORT, LOG_DIR, kernel32

# ── 파일 로거 설정 (모듈 레벨 – PyInstaller windowed 포함 모든 환경에서 동작) ───────
class _OnDemandFileHandler(logging.Handler):
    """에러 발생 시에만 파일을 열고 쓴 뒤 즉시 닫는 핸들러."""
    def __init__(self, filepath: str):
        super().__init__()
        self._filepath = filepath

    def emit(self, record: logging.LogRecord) -> None:
        try:
            os.makedirs(os.path.dirname(self._filepath), exist_ok=True)
            msg = self.format(record)
            with open(self._filepath, "a", encoding="utf-8") as f:
                f.write(msg + "\n")
        except Exception:
            self.handleError(record)

_crash_handler = _OnDemandFileHandler(os.path.join(LOG_DIR, "crash.log"))
_crash_handler.setFormatter(
    logging.Formatter("%(asctime)s [%(levelname)s] %(message)s",
                      datefmt="%Y-%m-%d %H:%M:%S")
)
logger = logging.getLogger("worktimer")
logger.setLevel(logging.ERROR)
logger.addHandler(_crash_handler)
from config_manager import load_cfg, save_cfg
from db_manager import DBManager, get_db
from stats_window import WeeklyStatsWindow
from vacation_window import VacationWindow
from worktime_calculator import calculate_weekly_summary, build_current_week_stats
from ui_builder import build_menubar, configure_style, build_banner, build_table, build_footer
from refresh_pipeline import build_week_refresh_entries, get_time_fg
from status_pipeline import (
    display_to_internal,
    get_status_badge_color,
    get_status_fg,
    internal_to_display,
    next_day_off,
)


class WorkTimerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("근태 관리 시스템")
        self.root.geometry("620x420")
        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)

        # tkinter 콜백에서 발생한 예외도 crash.log 에 기록
        self.root.report_callback_exception = self._on_tk_exception

        self.log = get_db()

        self.data_vars       = {}
        self.total_work_var  = tk.StringVar(value="00:00")
        self.target_exit_var = tk.StringVar(value="")
        self.target_exit_day_idx = 4
        self.banner_title_var = tk.StringVar(value="")
        self.progress_var = None
        self.progress_pct_lbl = None

        # 휴가/휴일 타입: "" = 정상, "휴가" = 연차, "휴일" = 휴일
        self.day_off_vars = {i: tk.StringVar(value="") for i in range(5)}
        # 드롭박스 표시용 ("평일"/"휴가"/"휴일")
        self.day_off_display_vars = {i: tk.StringVar(value="평일") for i in range(5)}

        # 수동 모드 전역 토글
        self.manual_mode_var = tk.BooleanVar(value=False)
        # 수동 수정용 변수
        self.manual_start_h_vars = {}
        self.manual_start_m_vars = {}
        self.manual_end_h_vars   = {}
        self.manual_end_m_vars   = {}
        for i in range(5):
            self.manual_start_h_vars[i] = tk.StringVar(value="09")
            self.manual_start_m_vars[i] = tk.StringVar(value="00")
            self.manual_end_h_vars[i]   = tk.StringVar(value="18")
            self.manual_end_m_vars[i]   = tk.StringVar(value="00")
        self.manual_has_data = {i: False for i in range(5)}

        self.ui_containers = {}

        # 테마 초기값
        self.current_theme = load_cfg()["theme"]
        self.theme_var = tk.StringVar(value=self.current_theme)
        self._window_pos_after_id = None
        self._window_pos_initializing = False

        # 로그 폴더 생성 및 이전 로그 정리
        if not os.path.exists(LOG_DIR):
            try:
                os.makedirs(LOG_DIR)
            except Exception:
                pass
        self.log.cleanup_old_logs()
        self.log.recalculate_work_minutes()

        self.setup_ui()
        self.load_config()
        self._apply_saved_window_position()
        self.root.bind("<Configure>", self._on_root_configure)

        # 모니터링 시작 (주기 60초)
        self.stop_event     = threading.Event()
        self.monitor_thread = threading.Thread(target=self.monitor_loop, daemon=True)
        self.monitor_thread.start()

        self.setup_tray_icon()
        self._start_signal_listener()
        self.refresh_data()

    # ── 단일 인스턴스 신호 ────────────────────────────────────────────────────
    def _start_signal_listener(self):
        self._signal_server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._signal_server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._signal_server.bind(("127.0.0.1", SIGNAL_PORT))
        self._signal_server.listen(1)
        threading.Thread(target=self._signal_listen_loop, daemon=True).start()

    def _signal_listen_loop(self):
        while True:
            try:
                conn, _ = self._signal_server.accept()
                data = conn.recv(16)
                conn.close()
                if data == b"show":
                    self.root.after(0, self._show_window)
            except Exception:
                break

    def _show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    # ── 설정 읽기 / 쓰기 ─────────────────────────────────────────────────────
    def load_config(self):
        # adj, day_off, start/end는 attendance에서 직접 로드
        week_dates = DBManager.get_current_week_dates()
        week_data  = self.log.load_week_attendance()
        for i, date_str in enumerate(week_dates):
            day = week_data.get(date_str, {})
            self.data_vars[i]["adj"].set(str(day.get("adj", 0)))
            start   = day.get("start", "")
            end     = day.get("end",   "")
            day_off = day.get("day_off", "")
            if start and ":" in start:
                h, m = start.split(":")
                self.manual_start_h_vars[i].set(h.zfill(2))
                self.manual_start_m_vars[i].set(f"{int(m):02d}")
                self.manual_has_data[i] = True
            else:
                self.manual_has_data[i] = False
            if end and ":" in end:
                h, m = end.split(":")
                self.manual_end_h_vars[i].set(h.zfill(2))
                self.manual_end_m_vars[i].set(f"{int(m):02d}")
            self.day_off_vars[i].set(day_off)
            self.day_off_display_vars[i].set(internal_to_display(day_off))
        # manual_mode / theme 만 settings에서 로드
        cfg = load_cfg()
        self.manual_mode_var.set(cfg["manual_mode"])
        for i in range(5):
            if i in self.ui_containers:
                self._update_off_btn(i)

    def save_config(self):
        # 앱 수준 값만 settings에 저장
        cfg = load_cfg()
        cfg.update({
            "manual_mode": self.manual_mode_var.get(),
            "theme":       self.current_theme,
        })
        save_cfg(cfg)
        # adj, day_off 는 attendance에 직접 저장
        week_dates = DBManager.get_current_week_dates()
        for i, date_str in enumerate(week_dates):
            self.log.update_day_attrs(
                date_str,
                adj     = self._get_adj_hours(i),
                day_off = self.day_off_vars[i].get(),
            )

    def _apply_saved_window_position(self):
        cfg = load_cfg()
        x = cfg["window_x"]
        y = cfg["window_y"]
        if x is None or y is None:
            return
        try:
            x = int(x)
            y = int(y)
        except Exception:
            return
        self._window_pos_initializing = True
        try:
            self.root.geometry(f"+{x}+{y}")
        finally:
            self.root.after(200, lambda: setattr(self, "_window_pos_initializing", False))

    def _save_window_position(self):
        if self.root.state() != "normal":
            return
        x = int(self.root.winfo_x())
        y = int(self.root.winfo_y())
        cfg = load_cfg()
        if cfg["window_x"] == x and cfg["window_y"] == y:
            return
        cfg["window_x"] = x
        cfg["window_y"] = y
        save_cfg(cfg)

    def _on_root_configure(self, event):
        if event.widget is not self.root:
            return
        if self._window_pos_initializing:
            return
        if self._window_pos_after_id is not None:
            try:
                self.root.after_cancel(self._window_pos_after_id)
            except Exception:
                pass
        self._window_pos_after_id = self.root.after(500, self._save_window_position)

    # ── UI 구성 ───────────────────────────────────────────────────────────────
    def _update_banner_title(self):
        today         = datetime.date.today()
        week_of_month = (today.day - 1) // 7 + 1
        self.banner_title_var.set(f"{today.month}월 {week_of_month}주 근태 현황")

    def setup_ui(self):
        t      = THEMES.get(self.current_theme, THEMES["라이트"])
        BG     = t["BG"];    CARD   = t["CARD"];   HDR_BG = t["HDR_BG"]
        HDR_FG = t["HDR_FG"]; ACCENT = t["ACCENT"]; TEXT   = t["TEXT"]
        MUTED  = t["MUTED"];  GREEN  = t["GREEN"];  BORDER = t["BORDER"]
        ROWS   = t["ROWS"];   TODAY  = t["TODAY"]
        # refresh_data / render_dropdown 에서 사용할 수 있도록 인스턴스에 보존
        self._theme_text   = TEXT;   self._theme_muted  = MUTED
        self._theme_accent = ACCENT; self._theme_green  = GREEN
        self._theme_card   = CARD;   self._theme_bg     = BG
        self._theme_hdr_fg = HDR_FG; self._theme_border = BORDER
        today_idx = datetime.date.today().weekday()

        self.root.configure(bg=BG)
        self.root.resizable(False, False)

        build_menubar(self, THEMES)
        configure_style(BG, CARD, BORDER, ACCENT, TEXT, HDR_FG, MUTED)
        build_banner(self, HDR_BG, HDR_FG)

        card = tk.Frame(self.root, bg=CARD, pady=2)
        card.pack(fill="both", expand=True, padx=10, pady=6)
        self.main_frame = card

        build_table(self, card, CARD, BORDER, TODAY, ROWS, today_idx, ACCENT, TEXT, GREEN)
        build_footer(self, card, CARD, MUTED, ACCENT)



    # ── 데이터 갱신 ───────────────────────────────────────────────────────────
    def refresh_data(self):
        if getattr(self, '_in_refresh', False):
            return
        self._in_refresh = True
        try:
            self._do_refresh_data()
        finally:
            self._in_refresh = False

    def _do_refresh_data(self):
        log_data   = self.log.parse_log_file()
        week_dates = DBManager.get_current_week_dates()
        manual_on  = self.manual_mode_var.get()
        today_idx  = datetime.date.today().weekday()
        self.target_exit_day_idx = self._get_target_exit_day_idx()

        entries = build_week_refresh_entries(
            week_dates=week_dates,
            log_data=log_data,
            day_off_values=[self.day_off_vars[i].get() for i in range(5)],
            manual_on=manual_on,
            manual_has_data=[self.manual_has_data[i] for i in range(5)],
            manual_start_h=[self.manual_start_h_vars[i].get() for i in range(5)],
            manual_start_m=[self.manual_start_m_vars[i].get() for i in range(5)],
            manual_end_h=[self.manual_end_h_vars[i].get() for i in range(5)],
            manual_end_m=[self.manual_end_m_vars[i].get() for i in range(5)],
        )

        for i, _date_str in enumerate(week_dates):
            entry = entries[i]
            for w in self.ui_containers[i]["start"].winfo_children(): w.destroy()
            for w in self.ui_containers[i]["end"].winfo_children():   w.destroy()
            for w in self.ui_containers[i]["x_btn"].winfo_children(): w.destroy()

            off_val = self.day_off_vars[i].get()
            self._update_off_btn(i)
            self.data_vars[i]["start"].set(entry["start"])
            self.data_vars[i]["end"].set(entry["end"])

            if entry["is_off"]:
                continue

            _bg = self.ui_containers[i]["bg"]
            if manual_on:
                if self.manual_has_data[i]:
                    self.render_dropdown(self.ui_containers[i]["start"],
                                         self.manual_start_h_vars[i], self.manual_start_m_vars[i])
                else:
                    tk.Label(self.ui_containers[i]["start"], text="",
                             font=("Malgun Gothic", 13), fg=self._theme_muted,
                             bg=_bg).pack(side="left", padx=8, pady=5)
            else:
                _time_fg = get_time_fg(i, today_idx, self._theme_text)
                tk.Label(self.ui_containers[i]["start"],
                         textvariable=self.data_vars[i]["start"],
                         font=("Malgun Gothic", 13), fg=_time_fg, bg=_bg,
                         anchor="w").pack(side="left", padx=8, pady=5)

            if manual_on:
                if self.manual_has_data[i]:
                    self.render_dropdown(self.ui_containers[i]["end"],
                                         self.manual_end_h_vars[i], self.manual_end_m_vars[i])
                    tk.Button(
                        self.ui_containers[i]["x_btn"],
                        text="×", font=("Malgun Gothic", 12, "bold"),
                        fg="#E74C3C", bg=_bg,
                        relief="flat", bd=0, cursor="hand2", padx=2,
                        command=lambda idx=i: self.clear_day(idx)
                    ).pack(side="left", padx=(0, 4), pady=5)
                else:
                    tk.Label(self.ui_containers[i]["end"], text="",
                             font=("Malgun Gothic", 13), fg=self._theme_muted,
                             bg=_bg).pack(side="left", padx=8, pady=5)
            elif i == self.target_exit_day_idx:
                tk.Label(self.ui_containers[i]["end"],
                         textvariable=self.target_exit_var,
                         font=("Malgun Gothic", 13, "bold"), fg="#E74C3C", bg=_bg,
                         anchor="w").pack(side="left", padx=8, pady=5)
            else:
                _time_fg = get_time_fg(i, today_idx, self._theme_text)
                tk.Label(self.ui_containers[i]["end"],
                         textvariable=self.data_vars[i]["end"],
                         font=("Malgun Gothic", 13), fg=_time_fg, bg=_bg,
                         anchor="w").pack(side="left", padx=8, pady=5)

        self.calculate_all()
        for i in range(5):
            if "work_lbl" in self.ui_containers.get(i, {}):
                _wfg = get_time_fg(i, today_idx, self._theme_green)
                self.ui_containers[i]["work_lbl"].config(fg=_wfg)
        self.root.geometry("620x420")

    # ── 휴가/휴일 ─────────────────────────────────────────────────────────────
    def _get_target_exit_day_idx(self):
        return next((i for i in range(4, -1, -1) if not self.day_off_vars[i].get()), None)

    def _on_status_change(self, idx):
        display = self.day_off_display_vars[idx].get()
        internal = display_to_internal(display)
        self.day_off_vars[idx].set(internal)
        self._update_off_btn(idx)
        self.refresh_data()
        self.save_config()

    def _cycle_day_off(self, idx):
        cur = self.day_off_vars[idx].get()
        nxt = next_day_off(cur)
        self.day_off_vars[idx].set(nxt)
        self.day_off_display_vars[idx].set(internal_to_display(nxt))
        self._update_off_btn(idx)
        self.refresh_data()
        self.save_config()

    def _update_off_btn(self, idx):
        om = self.ui_containers[idx].get("status_om")
        if not om:
            return
        val = self.day_off_vars[idx].get()
        self.day_off_display_vars[idx].set(internal_to_display(val))
        om.config(fg=get_status_fg(val))
        self._refresh_off_display(idx)

    def _refresh_off_display(self, idx):
        val = self.day_off_vars[idx].get()
        sc  = self.ui_containers[idx]["start"]
        ec  = self.ui_containers[idx]["end"]
        _bg = self.ui_containers[idx]["bg"]
        if val:
            for w in sc.winfo_children(): w.destroy()
            for w in ec.winfo_children(): w.destroy()
            badge_color = get_status_badge_color(val)
            tk.Label(sc, text=val, font=("Malgun Gothic", 12, "bold"),
                     fg=badge_color, bg=_bg, anchor="w").pack(side="left", padx=8, pady=5)
        else:
            # 평일로 되돌릴 때 남아있는 배지 제거 후 실제 데이터로 재렌더
            for w in sc.winfo_children(): w.destroy()
            for w in ec.winfo_children(): w.destroy()
            if not getattr(self, '_in_refresh', False):
                self.root.after(0, self.refresh_data)

    # ── 테마 ─────────────────────────────────────────────────────────────────
    def apply_theme(self, name):
        self.current_theme = name
        self.theme_var.set(name)
        self.save_config()
        for w in self.root.winfo_children():
            w.destroy()
        self.setup_ui()
        self.refresh_data()

    # ── 수동 모드 ─────────────────────────────────────────────────────────────
    def render_dropdown(self, parent, h_var, m_var):
        hm = ttk.Spinbox(parent, textvariable=h_var, width=3,
                         values=[f"{h:02d}" for h in range(7, 24)],
                         wrap=True, font=("Malgun Gothic", 12),
                         command=self.refresh_data)
        hm.bind("<FocusOut>", lambda e: self._on_spinbox_focusout(h_var, 7, 23))
        hm.pack(side="left", padx=(8, 2), pady=5)
        tk.Label(parent, text=":", bg=parent.cget("bg"), fg=self._theme_text,
                 font=("Malgun Gothic", 13)).pack(side="left", pady=5)
        mm = ttk.Spinbox(parent, textvariable=m_var, width=3,
                         values=[f"{m:02d}" for m in range(0, 60)],
                         wrap=True, font=("Malgun Gothic", 12),
                         command=self.refresh_data)
        mm.bind("<FocusOut>", lambda e: self._on_spinbox_focusout(m_var, 0, 59))
        mm.pack(side="left", padx=(2, 8), pady=5)

    def _on_spinbox_focusout(self, var, min_val, max_val):
        try:
            v = int(var.get())
            var.set(f"{max(min_val, min(max_val, v)):02d}")
        except ValueError:
            var.set(f"{min_val:02d}")
        self.refresh_data()

    def _flush_manual_edits_to_log(self):
        week_dates   = DBManager.get_current_week_dates()
        edited_dates = {}
        for i in range(5):
            if self.manual_has_data[i]:
                sh = self.manual_start_h_vars[i].get()
                sm = self.manual_start_m_vars[i].get()
                eh = self.manual_end_h_vars[i].get()
                em = self.manual_end_m_vars[i].get()
                if sh and sm:
                    edited_dates[week_dates[i]] = (f"{sh}:{sm}", f"{eh}:{em}")
        self.log.flush_manual_edits(edited_dates)

    def clear_day(self, day_idx):
        date_str = DBManager.get_current_week_dates()[day_idx]
        self.log.clear_date(date_str)
        self.manual_has_data[day_idx] = False
        self.data_vars[day_idx]["start"].set("")
        self.data_vars[day_idx]["end"].set("")
        self.refresh_data()

    def toggle_manual_mode(self):
        is_on = self.manual_mode_var.get()
        if is_on:
            for i in range(5):
                start = self.data_vars[i]["start"].get()
                end   = self.data_vars[i]["end"].get()
                if start and ":" in start:
                    h, m = start.split(":")
                    self.manual_start_h_vars[i].set(h.zfill(2))
                    self.manual_start_m_vars[i].set(f"{int(m):02d}")
                    self.manual_has_data[i] = True
                else:
                    self.manual_has_data[i] = False
                if end and ":" in end:
                    h, m = end.split(":")
                    self.manual_end_h_vars[i].set(h.zfill(2))
                    self.manual_end_m_vars[i].set(f"{int(m):02d}")
        else:
            self._flush_manual_edits_to_log()
        self.refresh_data()
        self.save_config()

    def _get_adj_hours(self, idx):
        try:
            return int(self.data_vars[idx]["adj"].get())
        except Exception:
            return 0

    # ── 근무시간 계산 ─────────────────────────────────────────────────────────
    def calculate_all(self):
        target_day_idx = self._get_target_exit_day_idx()
        self.target_exit_day_idx = target_day_idx

        day_rows = []
        for i in range(5):
            day_rows.append({
                "day_off": self.day_off_vars[i].get(),
                "start": self.data_vars[i]["start"].get(),
                "end": self.data_vars[i]["end"].get(),
                "adj": self._get_adj_hours(i),
            })

        summary = calculate_weekly_summary(day_rows, target_day_idx)

        for i, work_text in enumerate(summary["work_texts"]):
            self.data_vars[i]["work"].set(work_text)

        self.total_work_var.set(summary["total_text"])
        self.target_exit_var.set(summary["target_exit"])

        if self.progress_var is not None and self.progress_pct_lbl is not None:
            self.progress_var.set(summary["progress_pct"])
            self.progress_pct_lbl.config(text=f"{int(summary['progress_pct'])} %")
        self.save_config()

    # ── 모니터링 ──────────────────────────────────────────────────────────────
    def monitor_loop(self):
        while not self.stop_event.is_set():
            if not self.log.is_system_locked():
                changed = self.log.record_now()
                if changed:
                    self.root.after(0, self.refresh_data)
            if self.stop_event.wait(60):
                break

    # ── 히스토리 / 통계 ───────────────────────────────────────────────────────
    def get_current_week_stats(self):
        week_dates = DBManager.get_current_week_dates()
        day_rows = []
        for i in range(5):
            day_rows.append({
                "day_off": self.day_off_vars[i].get(),
                "start": self.data_vars[i]["start"].get(),
                "end": self.data_vars[i]["end"].get(),
                "adj": self._get_adj_hours(i),
            })

        return build_current_week_stats(week_dates, day_rows, DAYS_OF_WEEK)

    def open_vacation_window(self):
        if hasattr(self, "_vacation_window"):
            try:
                if self._vacation_window.win.winfo_exists():
                    self._vacation_window.win.lift()
                    return
            except Exception:
                pass
        self._vacation_window = VacationWindow(
            self.root,
            self.log.load_history(),
            self.get_current_week_stats(),
            theme=THEMES[self.current_theme],
        )

    def open_stats_window(self):
        if hasattr(self, "_stats_window"):
            try:
                if self._stats_window.win.winfo_exists():
                    self._stats_window.win.lift()
                    return
            except Exception:
                pass
        self._stats_window = WeeklyStatsWindow(
            self.root, self.log.load_history(), self.get_current_week_stats(),
            theme=THEMES[self.current_theme])

    def export_csv(self):
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="CSV 내보내기",
            defaultextension=".csv",
            initialfile="attendance_export.csv",
            filetypes=[("CSV 파일", "*.csv"), ("모든 파일", "*.*")],
        )
        if not path:
            return
        try:
            cnt = self.log.export_attendance_csv(path)
            messagebox.showinfo("CSV 내보내기", f"{cnt}건을 저장했습니다.\n{path}", parent=self.root)
        except Exception as e:
            logger.error("CSV 내보내기 오류: %s", e, exc_info=True)
            messagebox.showerror("CSV 내보내기", f"내보내기에 실패했습니다.\n{e}", parent=self.root)

    def import_csv(self):
        path = filedialog.askopenfilename(
            parent=self.root,
            title="CSV 가져오기",
            filetypes=[("CSV 파일", "*.csv"), ("모든 파일", "*.*")],
        )
        if not path:
            return

        ok = messagebox.askyesno(
            "CSV 가져오기",
            "CSV 데이터를 attendance에 반영합니다.\n"
            "같은 날짜가 있으면 CSV 값으로 업데이트됩니다.\n"
            "계속하시겠습니까?",
            parent=self.root,
        )
        if not ok:
            return

        try:
            success, failed = self.log.import_attendance_csv(path)
            self.load_config()
            self.refresh_data()
            messagebox.showinfo(
                "CSV 가져오기",
                f"가져오기 완료\n성공: {success}건\n실패: {failed}건",
                parent=self.root,
            )
        except Exception as e:
            logger.error("CSV 가져오기 오류: %s", e, exc_info=True)
            messagebox.showerror("CSV 가져오기", f"가져오기에 실패했습니다.\n{e}", parent=self.root)

    # ── 트레이 / 창 관리 ──────────────────────────────────────────────────────
    def setup_tray_icon(self):
        img = Image.new("RGB", (64, 64), "#0078d7")
        d   = ImageDraw.Draw(img)
        d.rectangle((16, 16, 48, 48), fill="white")
        menu = pystray.Menu(
            pystray.MenuItem("열기",     lambda icon, item: self.root.after(0, self._show_window), default=True),
            pystray.MenuItem("주간 통계", lambda icon, item: self.root.after(0, self.open_stats_window)),
            pystray.MenuItem("종료",     self.quit_app))
        self.icon = pystray.Icon("WorkTimer", img, "근태 관리", menu)
        self._icon_thread = threading.Thread(target=self.icon.run, daemon=True)
        self._icon_thread.start()

    def hide_window(self, _retry=0):
        if hasattr(self, "icon") and self.icon._running:
            self.root.withdraw()
        elif _retry < 10:
            self.root.after(300, lambda: self.hide_window(_retry + 1))
        else:
            self.root.withdraw()

    def quit_app(self, icon, item):
        self.root.after(0, self._do_quit)

    def _do_quit(self):
        self.stop_event.set()
        try:
            self._save_window_position()
        except Exception:
            pass
        try:   self.icon.stop()
        except Exception: pass
        try:   self._signal_server.close()
        except Exception: pass
        try:   get_db().close()
        except Exception: pass
        try:   self.root.destroy()
        except Exception: pass
        try:
            kernel32.ReleaseMutex(_mutex)
            kernel32.CloseHandle(_mutex)
        except Exception: pass
        os._exit(0)

    def _on_tk_exception(self, exc_type, exc_value, exc_tb):
        logger.error(
            "[TK EXCEPTION]\n%s",
            "".join(traceback.format_exception(exc_type, exc_value, exc_tb)),
        )


if __name__ == "__main__":
    # ── 크래시 핸들러 설치 ────────────────────────────────────────────────────
    def _handle_exception(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        logger.error(
            "[CRASH]\n%s",
            "".join(traceback.format_exception(exc_type, exc_value, exc_tb)),
        )

    def _handle_thread_exception(args) -> None:
        thread_name = args.thread.name if args.thread else "unknown"
        logger.error(
            "[THREAD CRASH] Thread: %s\n%s",
            thread_name,
            "".join(traceback.format_exception(
                args.exc_type, args.exc_value, args.exc_traceback)),
        )

    sys.excepthook = _handle_exception
    threading.excepthook = _handle_thread_exception

    # ── 단일 인스턴스 ─────────────────────────────────────────────────────────
    _mutex = kernel32.CreateMutexW(None, True, "WorkTimerApp_SingleInstance")
    if ctypes.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(_mutex)
        try:
            s = socket.create_connection(("127.0.0.1", SIGNAL_PORT), timeout=1)
            s.send(b"show")
            s.close()
        except Exception:
            pass
        os._exit(0)

    root = tk.Tk()
    app  = WorkTimerApp(root)
    try:
        root.mainloop()
    except Exception:
        logger.exception("[MAINLOOP CRASH]")
        raise
