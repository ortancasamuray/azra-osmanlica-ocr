@echo off
REM SPDX-License-Identifier: GPL-3.0-only
chcp 65001 >nul
title Azra OCR - Kurulum
REM Yonetici olarak yeniden baslat (WSL kurulumu icin gerekli)
net session >nul 2>&1
if %errorlevel% neq 0 (
  echo Yonetici izni isteniyor...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
cd /d "%~dp0"
echo ============================================================
echo   Azra Osmanlica OCR - Windows kurulumu
echo   Bu islem internetten yaklasik 20 GB indirir ve uzun surer.
echo ============================================================
echo.

wsl -d Ubuntu -u root -- true >nul 2>&1
if %errorlevel% neq 0 (
  echo [1] WSL ve Ubuntu kuruluyor...
  wsl --install -d Ubuntu --no-launch
  wsl -d Ubuntu -u root -- true >nul 2>&1
  if errorlevel 1 (
    echo.
    echo ------------------------------------------------------------
    echo  WSL kuruldu. Bilgisayari YENIDEN BASLATIN, sonra KUR.bat
    echo  dosyasini tekrar calistirin. Ubuntu kullanici adi/parola
    echo  sorarsa bir tane olusturun, pencereyi kapatin ve KUR.bat'i
    echo  yeniden calistirin.
    echo ------------------------------------------------------------
    pause
    exit /b
  )
)

echo [2] Uygulama ve tum paketler Ubuntu icine kuruluyor...
wsl -d Ubuntu -u root --cd "%~dp0" -- bash ./kur.sh
if %errorlevel% neq 0 (
  echo.
  echo KURULUM HATA VERDI. Yukaridaki mesajlari kontrol edin; KUR.bat'i tekrar
  echo calistirmak kaldigi yerden devam eder.
  pause
  exit /b 1
)
echo.
echo Kurulum bitti. BASLAT.bat ile acabilirsiniz.
pause
