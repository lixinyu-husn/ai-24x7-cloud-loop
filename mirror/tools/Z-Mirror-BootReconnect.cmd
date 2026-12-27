@echo off
rem Cloud 1:1 Mirror Boot Reconnect - silent, delayed 45s for Z: mount and network
setlocal
set PYW=C:\Python315\pythonw.exe
set ENTRY=C:\Users\mzy\AI-Hub\cloud-fleet\boot_reconnect_entry.py
if not exist "%PYW%" set PYW=C:\Python315\python.exe
if not exist "%PYW%" exit /b 0
if not exist "%ENTRY%" exit /b 0
ping -n 46 127.0.0.1 >nul 2>&1
start "" /B "%PYW%" "%ENTRY%" >nul 2>&1
exit /b 0
