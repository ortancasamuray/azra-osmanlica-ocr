@echo off
REM SPDX-License-Identifier: GPL-3.0-only
chcp 65001 >nul
title Azra OCR
echo Azra baslatiliyor, tarayici birazdan acilacak...
echo (Kapatmak icin "Azra sunucu" penceresini kapatin.)
start "Azra sunucu" /min wsl -d Ubuntu -u root -- bash /opt/azra/baslat.sh
powershell -NoProfile -Command "for($i=0;$i -lt 120;$i++){try{Invoke-WebRequest -UseBasicParsing http://127.0.0.1:7860 -TimeoutSec 2 | Out-Null; exit 0}catch{Start-Sleep 1}}; exit 1"
if %errorlevel% neq 0 (
  echo Arabirim 2 dakika icinde acilmadi. "Azra sunucu" penceresindeki hatalara bakin.
  pause
  exit /b 1
)
start "" http://127.0.0.1:7860
