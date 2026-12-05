@echo off
rem One-click launcher. Creates .venv on first run, installs deps, then starts.
rem Keep this file pure ASCII: cmd.exe mis-splits multi-byte characters when
rem the code page is 65001, so every Chinese message lives in Python instead.
rem
rem This project must run on Python 3.12: the .code files under _ref\ are
rem 3.12 bytecode and marshal refuses anything else.
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title ZZZ Auction Runner

set "ROOT=%~dp0"
set "VENV=%ROOT%.venv"
set "VPY=%VENV%\Scripts\python.exe"
set "STAMP=%VENV%\.deps-ok"
set "PY312="

rem ---------- reuse an existing venv, but only if it is 3.12 ----------
if exist "%VPY%" (
    "%VPY%" -c "import sys;sys.exit(0 if sys.version_info[:2]==(3,12) else 1)" >nul 2>&1
    if errorlevel 1 (
        echo [env] .venv exists but is not Python 3.12, rebuilding...
        rmdir /s /q "%VENV%"
    )
)
if exist "%VPY%" goto :checkdeps

rem ---------- locate a Python 3.12 interpreter ----------
call :probe "python"
call :probe "python3.12"
call :probe "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
call :probe "%ProgramFiles%\Python312\python.exe"
call :probe "C:\Python312\python.exe"
rem uv keeps its own builds here; the py launcher tags them
rem "Astral/CPython3.12.x" so "py -3.12" does NOT match them.
for /d %%d in ("%APPDATA%\uv\python\cpython-3.12-*") do call :probe "%%~fd\python.exe"
for /d %%d in ("%LOCALAPPDATA%\uv\python\cpython-3.12-*") do call :probe "%%~fd\python.exe"
if not defined PY312 (
    py -3.12 -c "import sys;sys.exit(0 if sys.version_info[:2]==(3,12) else 1)" >nul 2>&1
    if not errorlevel 1 (
        for /f "delims=" %%i in ('py -3.12 -c "import sys;print(sys.executable)"') do set "PY312=%%i"
    )
)
if not defined PY312 goto :nopython

echo [env] using Python 3.12: %PY312%
"%PY312%" -m venv "%VENV%"
if errorlevel 1 (
    echo [env] failed to create virtualenv.
    pause
    exit /b 1
)

:checkdeps
if exist "%STAMP%" goto :run

echo [env] installing dependencies, a few minutes on first run...
"%VPY%" -m pip install --disable-pip-version-check -q -r "%ROOT%requirements.txt"
if errorlevel 1 (
    echo.
    echo [env] dependency install failed. Retry manually with:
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
:probe
if defined PY312 exit /b 0
"%~1" -c "import sys;sys.exit(0 if sys.version_info[:2]==(3,12) else 1)" >nul 2>&1
if errorlevel 1 exit /b 0
for /f "delims=" %%i in ('"%~1" -c "import sys;print(sys.executable)"') do set "PY312=%%i"
exit /b 0

:nopython
echo ============================================================
echo   Python 3.12 not found.
echo.
echo   _ref\*.code were compiled by 3.12 and marshal refuses other
echo   versions, so 3.13 / 3.14 will not work here.
echo.
echo   Install one of these, then run this file again:
echo     winget install Python.Python.3.12
echo     https://www.python.org/downloads/release/python-3129/
echo     uv python install 3.12
echo ============================================================
pause
exit /b 1
