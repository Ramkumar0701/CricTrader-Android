@echo off
cd /d "%~dp0"
python setup_auth.py
if errorlevel 1 pause
