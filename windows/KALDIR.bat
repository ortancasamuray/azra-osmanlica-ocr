@echo off
REM SPDX-License-Identifier: GPL-3.0-only
chcp 65001 >nul
title Azra OCR - Kaldir
echo Azra uygulamasi, modelleri ve qwen3:14b ceviri modeli silinecek.
echo (WSL ve Ubuntu'nun kendisi kaldirilmaz.)
set /p ONAY=Devam etmek icin E yazip Enter'a basin: 
if /i not "%ONAY%"=="E" exit /b
wsl -d Ubuntu -u root -- bash -c "ollama rm qwen3:14b 2>/dev/null; rm -rf /opt/azra"
echo Kaldirildi.
pause
