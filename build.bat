@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"

REM Rebuild data/tree.js from data/species.json + data/taxonomy.json.
set "PY=C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" set "PY=python"

echo.
echo BioGuessr - rebuilding taxonomy tree...
echo.
"%PY%" "tools\build_tree.py"

if errorlevel 1 (
  echo.
  echo [FAILED] Tree rebuild failed. See the messages above.
) else (
  echo.
  echo [DONE] data\tree.js updated. Refresh guess.html.
)
echo.
pause
