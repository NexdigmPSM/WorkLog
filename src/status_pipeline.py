DISPLAY_TO_INTERNAL = {
    "평일": "",
    "휴가": "휴가",
    "휴일": "휴일",
}

INTERNAL_TO_DISPLAY = {
    "": "평일",
    "휴가": "휴가",
    "휴일": "휴일",
}


def display_to_internal(display):
    return DISPLAY_TO_INTERNAL.get(display, "")


def internal_to_display(value):
    return INTERNAL_TO_DISPLAY.get(value, "평일")


def next_day_off(current):
    return {"": "휴가", "휴가": "휴일", "휴일": ""}.get(current, "")


def get_status_fg(value):
    return {"휴가": "#E67E22", "휴일": "#8E44AD"}.get(value, "#27AE60")


def get_status_badge_color(value):
    return "#E67E22" if value == "휴가" else "#8E44AD"
