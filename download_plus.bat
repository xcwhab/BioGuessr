@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"

REM Batch question-bank builder: 3 random genera, up to 2 species each.
REM Edit the arguments below to change genera / counts.
set "PY=C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" set "PY=python"

echo.
echo Building the question bank by genus...
echo.
"%PY%" "tools\download_plus.py" --random-genera 3 --per-genus 2 --count 2 --size medium

echo.
echo Next: data\tree.js is rebuilt automatically by the script.
echo (Run build.bat only if you edited data by hand.)
echo.
pause
