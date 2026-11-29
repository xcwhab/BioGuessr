@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"

REM Merge data\tree_ext.json (exported from export.html) into the permanent tree.
set "PY=C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" set "PY=python"

echo.
echo Merging data\tree_ext.json into data\tree.js ...
echo.
"%PY%" "tools\merge_tree_ext.py"

if errorlevel 1 (
  echo.
  echo [FAILED] See the messages above.
) else (
  echo.
  echo [DONE] Refresh the game.
)
echo.
pause
