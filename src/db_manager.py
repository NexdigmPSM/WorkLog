import os
import json
import csv
import sqlite3
import datetime
import ctypes
import logging
import threading
from contextlib import contextmanager

from constants import (
    LOG_DIR, LOG_FILE, HISTORY_FILE, CONFIG_FILE, DB_FILE,
    DAYS_OF_WEEK, user32, psapi, kernel32,
)
from time_utils import calc_work_minutes, format_hhmm, parse_ymd_date

logger = logging.getLogger("worktimer")
_LEGACY_SETTING_KEYS = {
    "day_off",
    "adj",
    "manual_start_h",
    "manual_start_m",
    "manual_end_h",
    "manual_end_m",
}

# ── 모듈 레벨 싱글턴 ─────────────────────────────────────────────────────────
_instance: 'DBManager | None' = None


def get_db() -> 'DBManager':
    """앱 전체에서 공유하는 DBManager 싱글턴을 반환."""
    global _instance
    if _instance is None:
        _instance = DBManager()
    return _instance


class DBManager:
    """SQLite 기반 출퇴근/설정 데이터 관리.
    punches 테이블 없이 attendance 에 직접 start/end 기록.
    """

    # ── 초기화 ────────────────────────────────────────────────────────────────
    def __init__(self):
        os.makedirs(LOG_DIR, exist_ok=True)
        self._lock = threading.Lock()
        self._con = sqlite3.connect(DB_FILE, timeout=30, check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self._con.execute("PRAGMA journal_mode=DELETE")
        self._con.execute("PRAGMA synchronous=NORMAL")
        self._con.commit()
        self._init_db()
        self._migrate_if_needed()
        self._cleanup_unused_settings()

    def close(self) -> None:
        try:
            with self._lock:
                self._con.close()
        except Exception:
            pass

    @contextmanager
    def _conn(self):
        with self._lock:
            try:
                yield self._con
                self._con.commit()
            except Exception:
                try:
                    self._con.rollback()
                except Exception:
                    pass
                raise

    def _init_db(self):
        with self._conn() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS attendance (
                    date     TEXT PRIMARY KEY,
                    start    TEXT    DEFAULT '',
                    end      TEXT    DEFAULT '',
                    work_min INTEGER DEFAULT 0,
                    day_off  TEXT    DEFAULT '',
                    adj      INTEGER DEFAULT 0
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    key   TEXT PRIMARY KEY,
                    value TEXT
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS meta (
                    key   TEXT PRIMARY KEY,
                    value TEXT
                )
            """)

    def _migrate_if_needed(self):
        """최초 실행 시 기존 파일 데이터를 DB로 이전."""
        with self._conn() as con:
            row = con.execute(
                "SELECT value FROM meta WHERE key='migrated'"
            ).fetchone()
            if row:
                return

        # 1. unlock-check.log → attendance (start/end 집계)
        punch_by_date: dict = {}
        if os.path.exists(LOG_FILE):
            try:
                with open(LOG_FILE, "r", encoding="utf-8") as f:
                    for line in f:
                        parts = line.strip().split(" ")
                        if len(parts) >= 2:
                            d, t = parts[0], parts[1]
                            punch_by_date.setdefault(d, []).append(t)
            except Exception as e:
                logger.error("로그 파일 읽기 오류: %s", e, exc_info=True)

        # log → attendance (start/end만, work_min=0)
        log_rows = []
        for date_str, times in punch_by_date.items():
            ts = sorted(times)
            log_rows.append((date_str, ts[0], ts[-1]))

        # 2. weekly_history.json → attendance (work_min/day_off/adj 포함)
        hist_rows = []
        if os.path.exists(HISTORY_FILE):
            try:
                with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                    history = json.load(f)
                for week in history:
                    for day in week.get("days", []):
                        if day.get("date"):
                            hist_rows.append((
                                day["date"],
                                day.get("start", ""),
                                day.get("end", ""),
                                day.get("work_min", 0),
                                day.get("day_off", ""),
                                day.get("adj", 0),
                            ))
            except Exception as e:
                logger.error("히스토리 파일 읽기 오류: %s", e, exc_info=True)

        # 3. settings.json → settings
        cfg_rows = []
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                cfg_rows = [
                    (k, json.dumps(v, ensure_ascii=False))
                    for k, v in cfg.items()
                    if k not in _LEGACY_SETTING_KEYS
                ]
            except Exception as e:
                logger.error("설정 파일 읽기 오류: %s", e, exc_info=True)

        try:
            with self._conn() as con:
                # 로그 데이터 먼저 삽입 (start/end만)
                if log_rows:
                    con.executemany(
                        """INSERT OR IGNORE INTO attendance(date, start, end)
                           VALUES(?,?,?)""",
                        log_rows)
                # 히스토리 데이터로 work_min/day_off/adj 업데이트
                # start/end는 히스토리에 있을 때만 덮어씀
                if hist_rows:
                    for row in hist_rows:
                        date_str, start, end, work_min, day_off, adj = row
                        if start:   # start가 있으면 전체 교체
                            con.execute(
                                """INSERT OR REPLACE INTO attendance
                                   (date, start, end, work_min, day_off, adj)
                                   VALUES(?,?,?,?,?,?)""",
                                row)
                        else:       # start가 없으면 work_min/day_off/adj만 업데이트
                            con.execute(
                                """INSERT INTO attendance(date, work_min, day_off, adj)
                                   VALUES(?,?,?,?)
                                   ON CONFLICT(date) DO UPDATE
                                     SET work_min=excluded.work_min,
                                         day_off=excluded.day_off,
                                         adj=excluded.adj""",
                                (date_str, work_min, day_off, adj))
                if cfg_rows:
                    con.executemany(
                        "INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)",
                        cfg_rows)
                con.execute(
                    "INSERT OR REPLACE INTO meta(key, value) VALUES('migrated','1')")
        except Exception as e:
            logger.error("마이그레이션 저장 오류: %s", e, exc_info=True)

    # ── 날짜 헬퍼 ────────────────────────────────────────────────────────────
    @staticmethod
    def get_current_week_dates() -> list:
        today  = datetime.date.today()
        monday = today - datetime.timedelta(days=today.weekday())
        return [
            (monday + datetime.timedelta(days=i)).strftime("%Y-%m-%d")
            for i in range(5)
        ]

    # ── 이번 주 출퇴근 읽기 ──────────────────────────────────────────────────
    def parse_log_file(self) -> dict:
        """{date: [start, end]} 형식으로 반환."""
        week_dates   = self.get_current_week_dates()
        placeholders = ",".join("?" * len(week_dates))
        data = {}
        try:
            with self._conn() as con:
                rows = con.execute(
                    f"SELECT date, start, end FROM attendance"
                    f" WHERE date IN ({placeholders}) AND start != ''",
                    week_dates,
                ).fetchall()
            for row in rows:
                times = [row["start"]]
                if row["end"] and row["end"] != row["start"]:
                    times.append(row["end"])
                data[row["date"]] = times
        except Exception:
            pass
        return data

    def load_week_attendance(self) -> dict:
        """{date: {start, end, adj, day_off}} 이번 주 전체 반환."""
        week_dates   = self.get_current_week_dates()
        placeholders = ",".join("?" * len(week_dates))
        data = {}
        try:
            with self._conn() as con:
                rows = con.execute(
                    f"SELECT date, start, end, adj, day_off FROM attendance"
                    f" WHERE date IN ({placeholders})",
                    week_dates,
                ).fetchall()
            for row in rows:
                data[row["date"]] = {
                    "start":   row["start"]   or "",
                    "end":     row["end"]     or "",
                    "adj":     row["adj"]     or 0,
                    "day_off": row["day_off"] or "",
                }
        except Exception:
            pass
        return data

    def update_day_attrs(self, date_str: str, **kwargs) -> None:
        """attendance의 특정 날짜 컬럼(adj, day_off 등)만 업데이트."""
        if not kwargs:
            return
        cols         = ", ".join(kwargs.keys())
        placeholders = ", ".join("?" * len(kwargs))
        set_clause   = ", ".join(f"{k}=excluded.{k}" for k in kwargs)
        vals         = [date_str] + list(kwargs.values())
        try:
            with self._conn() as con:
                con.execute(
                    f"INSERT INTO attendance(date, {cols}) VALUES(?, {placeholders})"
                    f" ON CONFLICT(date) DO UPDATE SET {set_clause}",
                    vals,
                )
        except Exception as e:
            logger.error("day attrs 저장 오류: %s", e, exc_info=True)

    # ── 출퇴근 기록 ───────────────────────────────────────────────────────────
    def record_now(self) -> bool:
        """오늘 첫 기록이거나 end가 갱신되면 True, 변경 없으면 False."""
        now      = datetime.datetime.now()
        date_str = now.strftime("%Y-%m-%d")
        time_str = now.strftime("%H:%M")
        try:
            with self._conn() as con:
                row = con.execute(
                    "SELECT start, end FROM attendance WHERE date=?", (date_str,)
                ).fetchone()
                if row is None:
                    con.execute(
                        "INSERT INTO attendance(date, start, end) VALUES(?,?,?)",
                        (date_str, time_str, time_str),
                    )
                    return True
                elif not (row["start"] or "").strip():
                    con.execute(
                        "UPDATE attendance SET start=?, end=? WHERE date=?",
                        (time_str, time_str, date_str),
                    )
                    return True
                elif row["end"] != time_str:
                    con.execute(
                        "UPDATE attendance SET end=? WHERE date=?",
                        (time_str, date_str),
                    )
                    return True
                return False
        except Exception:
            return False

    # ── 수동 편집 저장 ────────────────────────────────────────────────────────
    def flush_manual_edits(self, edited_dates: dict) -> None:
        """edited_dates: {date_str: (start_str, end_str)}"""
        if not edited_dates:
            return
        try:
            with self._conn() as con:
                for date_str, (start, end) in edited_dates.items():
                    con.execute(
                        """INSERT INTO attendance(date, start, end)
                           VALUES(?,?,?)
                           ON CONFLICT(date) DO UPDATE
                             SET start=excluded.start, end=excluded.end""",
                        (date_str, start, end),
                    )
        except Exception as e:
            logger.error("수동 편집 저장 오류: %s", e, exc_info=True)

    # ── 날짜 기록 삭제 ────────────────────────────────────────────────────────
    def clear_date(self, date_str: str) -> None:
        try:
            with self._conn() as con:
                con.execute(
                    "UPDATE attendance SET start='', end='' WHERE date=?", (date_str,)
                )
        except Exception as e:
            logger.error("날짜 삭제 오류: %s", e, exc_info=True)

    # ── 주 전환 처리 ─────────────────────────────────────────────────────────
    def cleanup_old_logs(self) -> bool:
        """주 전환 시 이전 주 day_off/adj를 attendance에 확정 저장하고 설정 초기화."""
        today       = datetime.date.today()
        monday      = today - datetime.timedelta(days=today.weekday())
        prev_monday = monday - datetime.timedelta(days=7)
        prev_dates  = [
            (prev_monday + datetime.timedelta(days=k)).strftime("%Y-%m-%d")
            for k in range(5)
        ]

        placeholders = ",".join("?" * len(prev_dates))
        try:
            with self._conn() as con:
                rows = con.execute(
                    f"SELECT date FROM attendance WHERE date IN ({placeholders})",
                    prev_dates,
                ).fetchall()
        except Exception:
            return False

        if not rows:
            return False

        # day_off, adj는 attendance에서 직접 읽음
        try:
            with self._conn() as con:
                att_rows = {
                    r["date"]: r for r in con.execute(
                        f"SELECT date, day_off, adj, start, end FROM attendance"
                        f" WHERE date IN ({placeholders})",
                        prev_dates,
                    ).fetchall()
                }
        except Exception:
            att_rows = {}

        try:
            with self._conn() as con:
                for k, date_str in enumerate(prev_dates):
                    att = att_rows.get(date_str)
                    day_off = att["day_off"] if att else ""
                    adj_val = int(att["adj"]) if att else 0
                    if day_off == "휴가":
                        work_min = 480
                    elif day_off == "휴일":
                        work_min = 480
                    else:
                        row = att
                        work_min = 0
                        if row and row["start"] and row["end"] and row["start"] != row["end"]:
                            work_min = calc_work_minutes(row["start"], row["end"])
                        work_min += adj_val * 60

                    con.execute(
                        """INSERT INTO attendance(date, day_off, adj, work_min)
                           VALUES(?,?,?,?)
                           ON CONFLICT(date) DO UPDATE
                             SET day_off=excluded.day_off,
                                 adj=excluded.adj,
                                 work_min=excluded.work_min""",
                        (date_str, day_off, adj_val, int(work_min)),
                    )
        except Exception as e:
            logger.error("이전 주 확정 저장 오류: %s", e, exc_info=True)
            return False

        return True

    def recalculate_work_minutes(self) -> int:
        """attendance 전체 행의 work_min을 현재 규칙으로 재계산 후 저장."""
        updated = 0
        try:
            with self._conn() as con:
                rows = con.execute(
                    "SELECT date, start, end, day_off, adj, work_min FROM attendance"
                ).fetchall()

                for row in rows:
                    day_off = row["day_off"] or ""
                    adj_val = int(row["adj"] or 0)

                    if day_off == "휴가":
                        new_work_min = 480
                    elif day_off == "휴일":
                        new_work_min = 480
                    else:
                        new_work_min = 0
                        start = row["start"] or ""
                        end = row["end"] or ""
                        if start and end and start != end:
                            new_work_min = calc_work_minutes(start, end)
                        new_work_min += adj_val * 60

                    if int(row["work_min"] or 0) != int(new_work_min):
                        con.execute(
                            "UPDATE attendance SET work_min=? WHERE date=?",
                            (int(new_work_min), row["date"]),
                        )
                        updated += 1
        except Exception as e:
            logger.error("work_min 재계산 오류: %s", e, exc_info=True)
            return 0

        return updated

    # ── 히스토리 (주별) ──────────────────────────────────────────────────────
    def load_history(self) -> list:
        """attendance 테이블을 주별로 묶어 반환. 최신 주 순서."""
        try:
            with self._conn() as con:
                rows = con.execute(
                    "SELECT * FROM attendance ORDER BY date ASC"
                ).fetchall()
        except Exception:
            return []

        if not rows:
            return []

        # 주 단위로 그룹핑
        week_groups: dict = {}
        for row in rows:
            d  = parse_ymd_date(row["date"])
            ws = (d - datetime.timedelta(days=d.weekday())).strftime("%Y-%m-%d")
            week_groups.setdefault(ws, []).append(dict(row))

        history = []
        for week_start in sorted(week_groups.keys(), reverse=True):
            monday    = parse_ymd_date(week_start)
            week_end  = (monday + datetime.timedelta(days=4)).strftime("%Y-%m-%d")
            day_rows  = {r["date"]: r for r in week_groups[week_start]}

            days_list     = []
            total_minutes = 0
            for i in range(5):
                date = (monday + datetime.timedelta(days=i)).strftime("%Y-%m-%d")
                dr   = day_rows.get(date)
                if dr:
                    wm      = dr["work_min"]
                    doff    = dr["day_off"]
                    wstr    = (doff if doff
                             else (format_hhmm(wm)
                                     if wm > 0 else ""))
                    days_list.append({
                        "date": date, "day": DAYS_OF_WEEK[i],
                        "start": dr["start"], "end": dr["end"],
                        "work": wstr, "work_min": wm,
                        "day_off": doff, "adj": dr["adj"],
                    })
                    total_minutes += wm
                else:
                    days_list.append({
                        "date": date, "day": DAYS_OF_WEEK[i],
                        "start": "", "end": "", "work": "", "work_min": 0,
                        "day_off": "", "adj": 0,
                    })

            history.append({
                "week_start": week_start,
                "week_end":   week_end,
                "days":       days_list,
                "total":      format_hhmm(total_minutes),
                "total_min":  int(total_minutes),
            })

        return history

    # ── 설정 ─────────────────────────────────────────────────────────────────
    def load_cfg(self) -> dict:
        try:
            with self._conn() as con:
                rows = con.execute(
                    "SELECT key, value FROM settings"
                ).fetchall()
            result = {}
            for row in rows:
                try:
                    result[row["key"]] = json.loads(row["value"])
                except Exception:
                    result[row["key"]] = row["value"]
            return result
        except Exception:
            return {}

    def save_cfg(self, data: dict) -> None:
        try:
            rows = [
                (k, json.dumps(v, ensure_ascii=False)) for k, v in data.items()
            ]
            with self._conn() as con:
                con.executemany(
                    "INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)", rows)
        except Exception as e:
            logger.error("설정 저장 오류: %s", e, exc_info=True)

    def _cleanup_unused_settings(self) -> None:
        """더 이상 사용하지 않는 settings 키를 삭제."""
        placeholders = ",".join("?" * len(_LEGACY_SETTING_KEYS))
        try:
            with self._conn() as con:
                con.execute(
                    f"DELETE FROM settings WHERE key IN ({placeholders})",
                    tuple(_LEGACY_SETTING_KEYS),
                )
        except Exception as e:
            logger.error("불필요 settings 정리 오류: %s", e, exc_info=True)

    # ── CSV import/export ───────────────────────────────────────────────────
    def export_attendance_csv(self, file_path: str) -> int:
        """attendance 전체 데이터를 CSV로 내보내고 행 수를 반환."""
        with self._conn() as con:
            rows = con.execute(
                """SELECT date, start, end, work_min, day_off, adj
                   FROM attendance
                   ORDER BY date ASC"""
            ).fetchall()

        with open(file_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(["date", "start", "end", "work_min", "day_off", "adj"])
            for r in rows:
                writer.writerow([
                    r["date"],
                    r["start"] or "",
                    r["end"] or "",
                    int(r["work_min"] or 0),
                    r["day_off"] or "",
                    int(r["adj"] or 0),
                ])
        return len(rows)

    def import_attendance_csv(self, file_path: str) -> tuple[int, int]:
        """CSV를 attendance에 upsert. 반환값: (성공 행 수, 실패 행 수)."""
        success = 0
        failed = 0

        def _norm_time(v: str) -> str:
            v = (v or "").strip()
            if not v:
                return ""
            try:
                h, m = v.split(":", 1)
                return f"{int(h):02d}:{int(m):02d}"
            except Exception:
                return ""

        with open(file_path, "r", newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames or "date" not in reader.fieldnames:
                raise ValueError("CSV 헤더에 date 컬럼이 필요합니다.")

            with self._conn() as con:
                for row in reader:
                    date_str = (row.get("date") or "").strip()
                    if not date_str:
                        failed += 1
                        continue
                    try:
                        parse_ymd_date(date_str)
                    except Exception:
                        failed += 1
                        continue

                    start = _norm_time(row.get("start", ""))
                    end = _norm_time(row.get("end", ""))
                    day_off = (row.get("day_off", "") or "").strip()
                    if day_off not in ("", "휴가", "휴일"):
                        day_off = ""

                    try:
                        work_min = int((row.get("work_min", "") or "0").strip() or "0")
                    except Exception:
                        work_min = 0
                    try:
                        adj = int((row.get("adj", "") or "0").strip() or "0")
                    except Exception:
                        adj = 0

                    try:
                        con.execute(
                            """INSERT INTO attendance(date, start, end, work_min, day_off, adj)
                               VALUES(?,?,?,?,?,?)
                               ON CONFLICT(date) DO UPDATE SET
                                   start=excluded.start,
                                   end=excluded.end,
                                   work_min=excluded.work_min,
                                   day_off=excluded.day_off,
                                   adj=excluded.adj""",
                            (date_str, start, end, work_min, day_off, adj),
                        )
                        success += 1
                    except Exception:
                        failed += 1

        return success, failed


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

