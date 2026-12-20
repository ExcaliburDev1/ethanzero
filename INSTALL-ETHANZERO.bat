@echo off
setlocal EnableExtensions
title EthanZero SD card setup
echo.
echo  ==============================================
echo   EthanZero SD card setup
echo  ==============================================
echo.
echo  Put the Pi's SD card in this PC first.
echo  Your Wi-Fi and login settings on the card are kept.
echo.

set "SRC=%~dp0"
if not exist "%SRC%setup.sh" (
  echo  ERROR: Run this file from inside the unzipped ethanzero folder.
  goto :fail
)

set "CARD="
for %%L in (D E F G H I J K L M N O P Q R S T U V W X Y Z) do (
  if exist "%%L:\cmdline.txt" if exist "%%L:\config.txt" if exist "%%L:\start.elf" set "CARD=%%L:"
)
if not defined CARD (
  echo  ERROR: Could not find the Pi's SD card. Plug it in and run this again.
  echo  It shows up in Windows as a drive called "bootfs".
  goto :fail
)
echo  Found the SD card at %CARD%
echo.
choice /C YN /M " Set up EthanZero on %CARD%"
if errorlevel 2 goto :cancel

echo  Copying EthanZero to the card...
robocopy "%SRC%." "%CARD%\ethanzero" /E /NFL /NDL /NJH /NJS /NP /XD release >nul
if errorlevel 8 (
  echo  ERROR: Copying failed. Is the card full or write-protected?
  goto :fail
)

if not exist "%CARD%\cmdline.txt.before-ethanzero" copy /Y "%CARD%\cmdline.txt" "%CARD%\cmdline.txt.before-ethanzero" >nul
echo  Adding the one-time installer to the boot settings...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p='%CARD%\cmdline.txt'; $c=([IO.File]::ReadAllText($p)).Trim(); if ($c -notmatch 'ethanzero') { $c += ' systemd.run=/boot/firmware/ethanzero/autoinstall/firstboot.sh systemd.run_success_action=reboot systemd.unit=kernel-command-line.target' }; [IO.File]::WriteAllText($p, $c + [char]10)"
if errorlevel 1 (
  echo  ERROR: Could not update cmdline.txt.
  goto :fail
)

echo.
echo  ==============================================
echo   Done! Now:
echo    1. Eject the SD card safely and put it in the Pi.
echo    2. Power the Pi on. It restarts once by itself,
echo       then installs EthanZero over Wi-Fi.
echo    3. Wait 20-40 minutes. It restarts into EthanZero.
echo.
echo   Progress is saved on the card as
echo   ethanzero-install.log if you want to check it.
echo  ==============================================
pause
exit /b 0

:cancel
echo  Cancelled. Nothing was changed.
pause
exit /b 1

:fail
echo.
pause
exit /b 1
