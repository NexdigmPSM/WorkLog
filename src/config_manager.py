from db_manager import get_db


DEFAULT_CFG = {
    "manual_mode": False,
    "theme": "라이트",
    "window_x": None,
    "window_y": None,
    # 휴가 시간(total_vacation_hours)은 기존 데이터 호환을 위해 강제 기본값을 두지 않음
    "total_vacation_days": 15,
}


def load_cfg() -> dict:
    """설정을 DB에서 읽고 기본값을 병합한 dict 로 반환."""
    cfg = get_db().load_cfg()
    merged = DEFAULT_CFG.copy()
    merged.update(cfg)
    return merged


def save_cfg(data: dict) -> None:
    """dict 를 DB에 저장."""
    get_db().save_cfg(data)
