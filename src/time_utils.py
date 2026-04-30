import datetime


def format_hhmm(minutes):
    return f"{int(minutes // 60):02d}:{int(minutes % 60):02d}"


def parse_hhmm(value):
    return datetime.datetime.strptime(value, "%H:%M")


def parse_ymd_date(value):
    return datetime.datetime.strptime(value, "%Y-%m-%d").date()


def calc_work_minutes(start, end, break_minutes=60):
    if not (start and end):
        return 0
    try:
        s_dt = parse_hhmm(start)
        e_dt = parse_hhmm(end)
        return max(0, int((e_dt - s_dt).total_seconds() / 60 - break_minutes))
    except Exception:
        return 0
