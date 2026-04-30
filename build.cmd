@echo off
chcp 65001 > nul
cd /d "%~dp0"

echo ================================================
echo           근태 관리자 - 빌드 스크립트
echo ================================================
echo.

:: app.spec 이 있으면 spec으로, 없으면 최초 빌드
if exist "app.spec" (
    echo [INFO] app.spec 을 사용해 빌드합니다.
    pyinstaller app.spec --clean > build\build.log 2>&1
) else (
    echo [INFO] app.spec 없음. 최초 빌드를 진행합니다.
    pyinstaller -w -F src/app.py --clean > build\build.log 2>&1
)

:: 결과 확인
findstr /i "completed successfully" build\build.log > nul
if %errorlevel% == 0 (
    echo.
    echo [OK] 빌드 성공!
    echo      실행 파일 위치: dist\app.exe
) else (
    echo.
    echo [ERROR] 빌드 중 오류가 발생했습니다.
    echo         build\build.log 파일을 확인하세요.
    findstr /i "ERROR" build\build.log
)

echo.
pause