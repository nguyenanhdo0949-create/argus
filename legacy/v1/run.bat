@echo off
chcp 65001 > nul
title AI Exam Proctoring System (v1 - legacy)
echo ========================================================
echo   [LEGACY v1] Dang khoi dong AI Exam Proctoring System...
echo   Ban nay chi de doi chieu. He thong moi: ARGUS (xem README.md o thu muc goc)
echo ========================================================
cd /d "%~dp0backend"
"..\..\..\.venv312\Scripts\python.exe" app.py
pause
