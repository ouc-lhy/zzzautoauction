@echo off
rem One-click launcher. Creates .venv on first run, installs deps, then starts.
rem Keep this file pure ASCII: cmd.exe mis-splits multi-byte characters when
rem the code page is 65001, so every Chinese message lives in Python instead.
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title ZZZ Auction Runner

set "ROOT=%~dp0"
set "VENV=%ROOT%.venv"
set "VPY=%VENV%\Scripts\python.exe"
set "STAMP=%VENV%\.deps-ok"
set "PY312="

rem ---------- existing venv: must be Python 3.12 ----------
if exist "%VPY%" (
    "%VPY%" -c "import sys;sys.exit(0 if sys.version_info[:2]==(3,12) else 1)" >nul 2>&1
    if errorlevel 1 (
        echo [env] .venv exists but is not Python 3.12, rebuilding...
        rmdir /s /q "%VENV%"
    )
)

if exist "%VPY%" goto :checkdeps

rem ---------- find a Python 3.12 interpreter ----------
call :try_py py -3.12
call :try_py python
call :try_py python3.12
if defined PY312 goto :mkvenv

for /f "usebackq delims=" %%i in (`uv python find 3.12 2^>nul`) do set "PY312=%%i"
if defined PY312 goto :mkvenv

echo ============================================================
echo   Python 3.12 not found.
echo.
echo   This project must run on 3.12: the reference code objects in
echo   _ref\ were compiled by 3.12 and marshal refuses other versions.
echo.
echo   Install one of these, then run this file again:
echo     winget install Python.Python.3.12
echo     or  https://www.python.org/downloads/release/python-3129/
echo     or  uv python install 3.12
echo ============================================================
pause
exit /b 1

:mkvenv
echo [env] creating .venv with: %PY312%
%PY312% -m venv "%VENV%"
if errorlevel 1 (
    echo [env] failed to create virtualenv.
    pause
    exit /b 1
)

:checkdeps
if exist "%STAMP%" goto :run

echo [env] installing dependencies, this takes a few minutes on first run...
"%VPY%" -m pip install --disable-pip-version-check -q -r "%ROOT%requirements.txt"
if errorlevel 1 (
    echo.
    echo [env] dependency install failed. Retry with:
    echo   "%VPY%" -m pip install -r requirements.txt
    pause
    exit /b 1
)
echo ok> "%STAMP%"

:run
echo ============================================================
echo   ZZZ Auction Runner
echo ------------------------------------------------------------
echo   F9  = pause / resume
echo   F12 = stop
echo   closing this window also stops it
echo ============================================================
echo.

set PYTHONIOENCODING=utf-8
"%VPY%" -u "%ROOT%main.py" --live %*

echo.
echo [exit] logs: %ROOT%logs
pause
exit /b 0

rem ---------- helpers ----------
:try_py
if defined PY312 exit /b 0
%~1 -c "import sys;sys.exit(0 if sys.version_info[:2]==(3,12) else 1)" >nul 2>&1
if not errorlevel 1 set "PY312=%~1"
exit /b 0
