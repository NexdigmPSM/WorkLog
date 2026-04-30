from time_utils import calc_work_minutes, format_hhmm, parse_hhmm


WEEKLY_TARGET_MINUTES = 40 * 60


def parse_work_minutes(start, end):
    return calc_work_minutes(start, end)


def calc_day_minutes(day_row):
    off_val = day_row.get("day_off", "")
    if off_val:
        return {
            "daily_m": 480,
            "work_text": "휴가" if off_val == "휴가" else "휴일",
        }

    start = day_row.get("start", "")
    end = day_row.get("end", "")
    adj_h = int(day_row.get("adj", 0))
    daily_m = parse_work_minutes(start, end) + adj_h * 60
    work_text = format_hhmm(daily_m) if (daily_m > 0 or (start and end)) else ""
    return {
        "daily_m": daily_m,
        "work_text": work_text,
    }


def is_required_days_complete(day_rows, target_day_idx):
    if target_day_idx is None:
        return False

    for i in range(target_day_idx):
        row = day_rows[i]
        if row.get("day_off", ""):
            continue

        start = row.get("start", "")
        end = row.get("end", "")
        adj_h = int(row.get("adj", 0))
        if not (start and end) and adj_h == 0:
            return False
    return True


def calculate_target_exit(day_rows, target_day_idx, total_worked_minutes, daily_minutes):
    if target_day_idx is None:
        return ""
    if not is_required_days_complete(day_rows, target_day_idx):
        return ""

    row = day_rows[target_day_idx]
    fs = row.get("start", "")
    fe = row.get("end", "")
    if not fs:
        return ""

    try:
        credited_minutes = total_worked_minutes - daily_minutes[target_day_idx]
        needed = WEEKLY_TARGET_MINUTES - credited_minutes
        fs_dt = parse_hhmm(fs)
        target_mins = (
            fs_dt.hour * 60
            + fs_dt.minute
            + needed
            + 60
            - int(row.get("adj", 0)) * 60
        )
        target_str = format_hhmm(target_mins)
        if fe:
            fe_dt = parse_hhmm(fe)
            fe_mins = fe_dt.hour * 60 + fe_dt.minute
            return fe if fe_mins > target_mins else target_str
        return target_str
    except Exception:
        return ""


def calculate_weekly_summary(day_rows, target_day_idx):
    daily_minutes = []
    work_texts = []
    total_worked_minutes = 0

    for row in day_rows:
        day_data = calc_day_minutes(row)
        daily_m = day_data["daily_m"]
        daily_minutes.append(daily_m)
        work_texts.append(day_data["work_text"])
        total_worked_minutes += daily_m

    target_exit = calculate_target_exit(
        day_rows, target_day_idx, total_worked_minutes, daily_minutes
    )
    pct = min(100.0, total_worked_minutes / WEEKLY_TARGET_MINUTES * 100)

    return {
        "work_texts": work_texts,
        "daily_minutes": daily_minutes,
        "total_minutes": total_worked_minutes,
        "total_text": format_hhmm(total_worked_minutes),
        "target_exit": target_exit,
        "progress_pct": pct,
    }


def build_current_week_stats(week_dates, day_rows, days_of_week):
    days_list = []
    total_minutes = 0

    for i, row in enumerate(day_rows):
        off_val = row.get("day_off", "")
        adj_h = int(row.get("adj", 0) or 0)
        if off_val:
            work_min = 480
            total_minutes += work_min
            days_list.append({
                "date": week_dates[i],
                "day": days_of_week[i],
                "start": off_val,
                "end": off_val,
                "work": off_val,
                "work_min": work_min,
                "day_off": off_val,
                "adj": adj_h,
            })
            continue

        start = row.get("start", "")
        end = row.get("end", "")
        work_min = max(0, parse_work_minutes(start, end) + adj_h * 60)
        total_minutes += work_min

        days_list.append({
            "date": week_dates[i],
            "day": days_of_week[i],
            "start": start,
            "end": end,
            "work": format_hhmm(work_min) if work_min > 0 else "",
            "work_min": int(work_min),
            "day_off": "",
            "adj": adj_h,
        })

    return {
        "week_start": week_dates[0],
        "week_end": week_dates[4],
        "days": days_list,
        "total": format_hhmm(total_minutes),
        "total_min": int(total_minutes),
        "is_current": True,
    }
