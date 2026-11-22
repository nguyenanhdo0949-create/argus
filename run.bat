@echo off
chcp 65001 > nul
title AI Exam Proctoring System
echo ========================================================
echo   Đang khởi động AI Exam Proctoring System...
echo ========================================================
cd /d "%~dp0backend"
"..\.venv312\Scripts\python.exe" app.py
pause
