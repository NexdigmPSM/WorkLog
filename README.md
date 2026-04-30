# 근태 관리자

Windows 환경에서 동작하는 출퇴근 시간 기록 및 주간 통계 앱입니다.
시스템 잠금/해제 상태를 감지해 자동으로 시간을 기록하고, 트레이 아이콘으로 상주합니다.

---

## 현재 구조 요약

- 저장소의 단일 소스는 SQLite DB(`attendance.db`)입니다.
- 과거 파일 기반(`unlock-check.log`, `weekly_history.json`, `settings.json`)은 마이그레이션/레거시 호환 경로입니다.
- 설정 테이블(`settings`)에는 앱 전역 설정만 저장합니다.
  - `manual_mode`, `theme`, `total_vacation_days`, `total_vacation_hours`, `window_x`, `window_y`
- 날짜별 데이터(`start/end/day_off/adj/work_min`)는 전부 `attendance` 테이블에 저장합니다.
- 설정 로딩(`load_cfg`)은 기본값 병합 후 반환하므로, 화면 코드에서는 키 직접 접근을 사용합니다.
- 계산/갱신/상태 전환/시간 유틸 로직은 별도 모듈로 분리되어 `app.py`의 책임을 줄였습니다.

---

## 프로젝트 파일 구조

```
출근/
├── src/
│   ├── app.py               # 메인 UI, 트레이, 모니터 루프, 예외 핸들링
│   ├── db_manager.py        # SQLite 접근, 마이그레이션, 기록/통계 데이터 처리
│   ├── config_manager.py    # settings 래퍼(load_cfg/save_cfg)
│   ├── constants.py         # 경로/테마/Windows API 상수
│   ├── ui_builder.py         # 메인 화면 UI 빌드(메뉴/테이블/푸터)
│   ├── refresh_pipeline.py   # 화면 갱신용 데이터 결정 파이프라인
│   ├── status_pipeline.py    # 휴가/휴일 상태 전환/표시 규칙
│   ├── worktime_calculator.py # 근무시간/목표퇴근/현재주 통계 계산
│   ├── time_utils.py         # 공통 시간/날짜 파싱 및 HH:MM 포맷
│   ├── stats_window.py      # 주간 근태 통계 팝업
│   ├── vacation_window.py   # 휴가 관리 팝업
│   └── log_manager.py       # 구 버전 파일 기반 매니저(레거시 데이터 이관 경로)
│
├── bk/                      # 백업 파일
├── build/                   # 빌드 중간 산출물
├── app.spec                 # PyInstaller 설정
├── build.cmd                # 빌드 스크립트
└── README.md
```

---

## 런타임 데이터 파일

기본 경로는 `E:\출근\` 입니다.

| 파일 | 설명 |
|------|------|
| `attendance.db` | 근태/설정 데이터(SQLite) |
| `crash.log` | 예외/크래시 로그(에러 레벨만 기록) |
| `unlock-check.log` | 구 버전 원시 로그(마이그레이션 또는 백업 용도) |

SQLite 주요 테이블:

- `attendance(date PK, start, end, work_min, day_off, adj)`
- `settings(key PK, value)`
- `meta(key PK, value)`

---

## 주요 기능

- 자동 출퇴근 기록
  - 잠금 상태가 아닐 때 주기적으로 현재 시각을 기록
  - 같은 분 중복 기록은 방지

- 수동 수정 / 휴가·휴일 처리
  - 요일별 수동 시간 입력
  - `day_off`(휴가/휴일), `adj`(시간 조정) 반영
  - 상태 전환 규칙은 공통 모듈(`status_pipeline.py`)로 관리

- 주간 통계
  - 일별 출근/퇴근/근무시간/휴가시간 표시
  - 휴가/휴일은 근무시간 8시간 기준으로 표시
  - 휴가시간 합계 규칙: 휴가 1일=8h, 휴일=0h, 평일은 `adj(+)`만 반영
  - 현재 주 통계 계산은 공통 계산 모듈(`worktime_calculator.py`) 사용

- 휴가 관리
  - 보유 연차 입력(일 + 시간)
  - 월별 사용 연차 집계
  - 8시간=1일 기준의 `일.시간` 포맷 표시(예: `1.5일`)

- CSV 입출력
  - 메뉴: 설정 > CSV 내보내기 / CSV 가져오기
  - `attendance` 전체를 CSV로 export/import(upsert)
  - CSV 컬럼: `date,start,end,work_min,day_off,adj`

- 윈도우 위치 저장
  - 메인 창 이동 위치(`window_x`, `window_y`) 자동 저장
  - 다음 실행 시 저장된 위치에서 복원

- 안정성
  - 전역 예외 핸들러: `sys.excepthook`, `threading.excepthook`, `tkinter` 콜백
  - DB 단일 연결 + 락 기반 접근
  - 앱 시작 시 `work_min` 재계산으로 데이터 보정

- 아키텍처(리팩토링)
  - `app.py`: 이벤트 조율 + 화면 상태 반영
  - `ui_builder.py`: Tk 위젯 생성 책임
  - `refresh_pipeline.py`: 화면 갱신용 데이터 결정
  - `worktime_calculator.py`: 근무/통계 계산
  - `status_pipeline.py`: 휴가/휴일 상태 규칙
  - `time_utils.py`: 시간/날짜 공통 유틸

---

## 실행 방법

### 1) 개발 실행

프로젝트 루트에서:

```cmd
python src\app.py
```

### 2) 빌드

```cmd
build.cmd
```

- `app.spec`이 있으면 `pyinstaller app.spec --clean`
- 없으면 `pyinstaller -w -F src/app.py --clean`
- 빌드 로그: `build\build.log`

---

## 요구사항

- Windows
- Python 3.9+
- 패키지: `pyinstaller`, `pillow`, `pystray`

```cmd
pip install pyinstaller pillow pystray
```

`tkinter`는 표준 라이브러리 포함입니다.

---

## 개발자 가이드

### 모듈별 수정 포인트

- 화면 레이아웃/위젯 추가·배치 변경
  - `src/ui_builder.py` 우선 수정
  - `src/app.py`는 호출/상태 반영 로직만 유지

- 근무시간/목표 퇴근/현재주 통계 계산 규칙 변경
  - `src/worktime_calculator.py` 수정
  - UI 표시 포맷은 가능한 `format_hhmm`(time_utils 경유) 재사용

- 화면 갱신 시점의 데이터 결정 규칙 변경(수동 모드, 로그 반영, 시간 색상)
  - `src/refresh_pipeline.py` 수정

- 휴가/휴일 상태 전환, 표시명/색상 규칙 변경
  - `src/status_pipeline.py` 수정
  - 통계창 색상도 동일 모듈 함수 사용

- 시간/날짜 파싱/포맷 공통 규칙 변경
  - `src/time_utils.py` 수정
  - 개별 파일에서 `datetime.strptime` 중복 구현 추가 금지 권장

- DB 스키마/조회/마이그레이션/CSV 입출력 변경
  - `src/db_manager.py` 수정

- 레거시 로그 이관 경로 변경
  - `src/log_manager.py` 수정

### 설정값 처리 원칙

- 설정 조회는 `load_cfg()`를 통해 수행
- `load_cfg()`는 기본값 병합 후 반환하므로 호출부는 키 직접 접근(`cfg["key"]`) 우선
- 설정값을 DB에서 직접 수정하면 다음 `load_cfg()` 호출 시 반영

### 변경 후 최소 점검

```cmd
python -m py_compile src\app.py src\ui_builder.py src\refresh_pipeline.py src\status_pipeline.py src\worktime_calculator.py src\time_utils.py src\db_manager.py src\stats_window.py src\vacation_window.py
```

- UI 변경 시 수동 모드 ON/OFF, 휴가/휴일 토글, 목표 퇴근시간 표시 위치를 함께 확인
- 계산 변경 시 현재 주 합계(`40:00` 기준), 통계창 합계, 휴가창 월별 집계 일치 여부 확인
