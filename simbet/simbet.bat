@echo off
chcp 65001 >nul
cd /d "%~dp0"
py "video_player_app.py"
if errorlevel 1 pause
