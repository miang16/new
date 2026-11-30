@echo off
cd /d "%~dp0"
echo Field Pro LAN testing - sample data only. Do not expose this server to the internet.
ipconfig
set FIELDPRO_HOST=0.0.0.0
py -3 server.py
pause
