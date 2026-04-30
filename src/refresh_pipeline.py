def resolve_day_time_entry(
    off_val,
    manual_on,
    manual_has_data,
    manual_start_h,
    manual_start_m,
    manual_end_h,
    manual_end_m,
    times,
):
    if off_val:
        return {"start": "", "end": "", "is_off": True}

    if manual_on:
        if manual_has_data:
            return {
                "start": f"{manual_start_h}:{manual_start_m}",
                "end": f"{manual_end_h}:{manual_end_m}",
                "is_off": False,
            }
        return {"start": "", "end": "", "is_off": False}

    if times:
        return {"start": times[0], "end": times[-1], "is_off": False}

    return {"start": "", "end": "", "is_off": False}


def build_week_refresh_entries(
    week_dates,
    log_data,
    day_off_values,
    manual_on,
    manual_has_data,
    manual_start_h,
    manual_start_m,
    manual_end_h,
    manual_end_m,
):
    entries = []
    for i, date_str in enumerate(week_dates):
        times = sorted(log_data.get(date_str, []))
        entry = resolve_day_time_entry(
            off_val=day_off_values[i],
            manual_on=manual_on,
            manual_has_data=manual_has_data[i],
            manual_start_h=manual_start_h[i],
            manual_start_m=manual_start_m[i],
            manual_end_h=manual_end_h[i],
            manual_end_m=manual_end_m[i],
            times=times,
        )
        entry["date"] = date_str
        entries.append(entry)
    return entries


def get_time_fg(day_idx, today_idx, today_color):
    if day_idx < today_idx:
        return "#2980B9"
    if day_idx > today_idx:
        return "#E74C3C"
    return today_color
