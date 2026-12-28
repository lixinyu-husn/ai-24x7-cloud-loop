@echo off
chcp 65001 >nul
cd /d "D:\SA-Apps\SA-Core"
"C:\Python315\python.exe" sa_hub_collect.py >nul 2>&1
start "" "C:\Users\mzy\.workbuddy\SA统一指挥中心.html"
exit /b 0
