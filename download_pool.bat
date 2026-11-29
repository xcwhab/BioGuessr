@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"

REM Add the Class I protected species to the question pool and download
REM several normal-size images per species (CC0 / CC BY / CC BY-SA only).
set "PY=C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" set "PY=python"

echo.
echo BioGuessr - Class I protected species -> question pool
echo Downloading 3 normal-size images per species...
echo.
"%PY%" "tools\fetch_pool.py" --count 3 --size large

if errorlevel 1 (
  echo.
  echo [FAILED] See the messages above.
) else (
  echo.
  echo Rebuilding taxonomy tree...
  "%PY%" "tools\build_tree.py"
  echo.
  echo [DONE] Pool and tree updated. Refresh guess.html.
)
echo.
pause
