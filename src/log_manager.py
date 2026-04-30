import os
import json
import datetime
import ctypes

from constants import (
    LOG_FILE, HISTORY_FILE, CONFIG_FILE,
    DAYS_OF_WEEK, user32, psapi, kernel32,
)
from time_utils import calc_work_minutes, format_hhmm, parse_ymd_date


class LogManager:
    """로그 파일 / 히스토리 / 시스템 잠금 감지 담당"""

    # ── 날짜 헬퍼 ────────────────────────────────────────────────────────────
    @staticmethod
    def get_current_week_dates() -> list:
        today  = datetime.date.today()
        monday = today - datetime.timedelta(days=today.weekday())
        return [(monday + datetime.timedelta(days=i)).strftime("%Y-%m-%d") for i in range(5)]

    # ── 로그 읽기 ─────────────────────────────────────────────────────────────
    def parse_log_file(self) -> dict:
        if not os.path.exists(LOG_FILE):
            return {}
        data       = {}
        week_dates = self.get_current_week_dates()
        try:
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    parts = line.strip().split(" ")
                    if len(parts) >= 2 and parts[0] in week_dates:
                        data.setdefault(parts[0], []).append(parts[1])
        except Exception:
            pass
        return data

    # ── 로그 기록 ─────────────────────────────────────────────────────────────
    def record_now(self) -> None:
        now = datetime.datetime.now()
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(now.strftime("%Y-%m-%d %H:%M") + "\n")
        except Exception:
            pass

    # ── 수동 편집 저장 ────────────────────────────────────────────────────────
    def flush_manual_edits(self, edited_dates: dict) -> None:
        """edited_dates: {date_str: (start_str, end_str)}"""
        if not edited_dates:
            return
        existing = []
        try:
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    parts = line.strip().split(" ")
                    if len(parts) >= 2 and parts[0] not in edited_dates:
                        existing.append(line)
        except Exception:
            pass
        for date_str, (start, end) in sorted(edited_dates.items()):
            existing.append(f"{date_str} {start}\n")
            if end and end != start:
                existing.append(f"{date_str} {end}\n")
        existing.sort()
        try:
            with open(LOG_FILE, "w", encoding="utf-8") as f:
                f.writelines(existing)
        except Exception as e:
            print(f"수동 편집 저장 오류: {e}")

    # ── 날짜 기록 삭제 ────────────────────────────────────────────────────────
    def clear_date(self, date_str: str) -> None:
        existing = []
        try:
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    parts = line.strip().split(" ")
                    if len(parts) >= 2 and parts[0] != date_str:
                        existing.append(line)
        except Exception:
            pass
        try:
            with open(LOG_FILE, "w", encoding="utf-8") as f:
                f.writelines(existing)
        except Exception as e:
            print(f"날짜 삭제 오류: {e}")

    # ── 이전 주 로그 정리 ─────────────────────────────────────────────────────
    def cleanup_old_logs(self) -> bool:
        """이번 주 이전 로그를 히스토리로 이동. 주 전환이 있었으면 True 반환."""
        if not os.path.exists(LOG_FILE):
            return False
        today  = datetime.date.today()
        monday = today - datetime.timedelta(days=today.weekday())
        old_lines, new_lines = [], []
        try:
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    parts = line.strip().split(" ")
                    if not parts:
                        continue
                    try:
                        log_date = parse_ymd_date(parts[0])
                        (new_lines if log_date >= monday else old_lines).append(line)
                    except ValueError:
                        continue
            if old_lines:
                # 주 전환 전 config의 day_off / adj 값을 읽어 히스토리에 보존
                try:
                    with open(CONFIG_FILE, "r", encoding="utf-8") as _f:
                        _cfg = json.load(_f)
                    _day_off = _cfg.get("day_off", [""] * 5)
                    _adj     = _cfg.get("adj",     [0]   * 5)
                except Exception:
                    _day_off, _adj = [""] * 5, [0] * 5
                # 직전 주 날짜 계산
                prev_monday = monday - datetime.timedelta(days=7)
                prev_dates  = [
                    (prev_monday + datetime.timedelta(days=k)).strftime("%Y-%m-%d")
                    for k in range(5)
                ]
                day_off_map = {prev_dates[k]: _day_off[k] for k in range(5)}
                adj_map     = {prev_dates[k]: _adj[k]     for k in range(5)}
                self.save_old_logs_to_history(old_lines, day_off_map, adj_map)
                self._reset_day_off_in_config()
            with open(LOG_FILE, "w", encoding="utf-8") as f:
                f.writelines(new_lines)
        except Exception as e:
            print(f"로그 정리 중 오류: {e}")
            return False
        return bool(old_lines)

    def _reset_day_off_in_config(self) -> None:
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            cfg["day_off"] = ["", "", "", "", ""]
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    # ── 히스토리 ──────────────────────────────────────────────────────────────
    def load_history(self) -> list:
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []

    def save_old_logs_to_history(
        self,
        old_lines: list,
        day_off_map: dict = None,
        adj_map: dict = None,
    ) -> None:
        date_times: dict = {}
        for line in old_lines:
            parts = line.strip().split(" ")
            if len(parts) >= 2:
                date_times.setdefault(parts[0], []).append(parts[1])
        if not date_times:
            return

        week_groups: dict = {}
        for date_str in date_times:
            d  = parse_ymd_date(date_str)
            ws = (d - datetime.timedelta(days=d.weekday())).strftime("%Y-%m-%d")
            week_groups.setdefault(ws, {})[date_str] = date_times[date_str]

        history = self.load_history()
        for week_start, day_data in week_groups.items():
            monday   = parse_ymd_date(week_start)
            week_end = (monday + datetime.timedelta(days=4)).strftime("%Y-%m-%d")
            days_list, total_minutes = [], 0
            for i in range(5):
                date    = (monday + datetime.timedelta(days=i)).strftime("%Y-%m-%d")
                times   = sorted(day_data.get(date, []))
                start   = times[0]  if times          else ""
                end     = times[-1] if len(times) > 1 else (times[0] if times else "")
                day_off = (day_off_map or {}).get(date, "")
                adj_val = int((adj_map or {}).get(date, 0))

                if day_off == "휴가":
                    work_min = 480
                    work_str = "휴가"
                elif day_off == "휴일":
                    work_min = 0
                    work_str = "휴일"
                else:
                    work_min = 0
                    if start and end and start != end:
                        work_min = calc_work_minutes(start, end)
                    work_min += adj_val * 60
                    work_str = (format_hhmm(work_min)
                                if work_min > 0 else "")

                total_minutes += work_min
                days_list.append({
                    "date": date, "day": DAYS_OF_WEEK[i],
                    "start": start, "end": end,
                    "work": work_str, "work_min": int(work_min),
                    "day_off": day_off,
                    "adj": adj_val if not day_off else 0,
                })

            week_record = {
                "week_start": week_start,
                "week_end":   week_end,
                "days":       days_list,
                "total":      format_hhmm(total_minutes),
                "total_min":  int(total_minutes),
            }
            updated = False
            for j, rec in enumerate(history):
                if rec.get("week_start") == week_start:
                    history[j] = week_record
                    updated     = True
                    break
            if not updated:
                history.append(week_record)

        history.sort(key=lambda x: x["week_start"], reverse=True)
        try:
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump(history, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"히스토리 저장 오류: {e}")

    # ── 시스템 잠금 감지 ──────────────────────────────────────────────────────
    def is_system_locked(self) -> bool:
        try:
            hwnd = user32.GetForegroundWindow()
            if hwnd == 0:
                return True
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            handle = kernel32.OpenProcess(0x0400 | 0x0010, False, pid)
            if handle:
                buf = ctypes.create_unicode_buffer(512)
                psapi.GetModuleBaseNameW(handle, 0, buf, 512)
                kernel32.CloseHandle(handle)
                return buf.value.lower() in ["lockapp.exe", "logonui.exe"]
            return False
        except Exception:
            return False
