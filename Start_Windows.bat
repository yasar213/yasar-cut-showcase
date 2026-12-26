@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
 echo Install Python 3.11 or 3.12 from python.org and select Add Python to PATH.
 pause
 exit /b 1
)
where ffmpeg >nul 2>nul
if errorlevel 1 goto needffmpeg
where ffprobe >nul 2>nul
if errorlevel 1 goto needffmpeg
python updater.py --apply
if not exist .venv\Scripts\python.exe python -m venv .venv
if not exist .venv\Scripts\python.exe goto failed
.venv\Scripts\python.exe bootstrap.py
if errorlevel 1 goto failed
echo Opening Yasar Cut at http://127.0.0.1:8765
start "" cmd /c "timeout /t 3 /nobreak >nul & start http://127.0.0.1:8765"
.venv\Scripts\python.exe app.py
pause
exit /b
:needffmpeg
echo FFmpeg is required. Open Terminal and run:
echo winget install --id Gyan.FFmpeg --exact
echo Then close this window and double-click Start_Windows.bat again.
pause
exit /b 1
:failed
echo Setup failed. Read the message above. Check your internet and Python installation.
pause
exit /b 1
