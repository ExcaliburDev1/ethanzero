@echo off
setlocal
title EthanZero: update the handheld
echo.
echo  Copies this EthanZero version to the handheld over Wi-Fi and installs it.
echo  Your games, name, color and Wi-Fi are kept. VNC is turned on too.
echo  You will be asked for the Pi's password (twice).
echo.
set "HOST=192.168.7.115"
set /p "HOST= Pi address [192.168.7.115]: "
set "PIUSER=pi"
set /p "PIUSER= Pi username [pi]: "
set "DIR=ethanzero-update-%RANDOM%"
echo.
echo  Copying files to the Pi...
scp -r "%~dp0." %PIUSER%@%HOST%:%DIR%
if errorlevel 1 goto :fail
echo  Installing. This can take a few minutes...
ssh -t %PIUSER%@%HOST% "sudo bash %DIR%/setup.sh; rm -rf %DIR%; sudo reboot"
echo.
echo  Done. The handheld restarts into EthanZero in about a minute.
echo  VNC: connect RealVNC Viewer to %HOST% and log in as %PIUSER%.
pause
exit /b 0
:fail
echo  Could not reach the Pi. Is it on and on the same Wi-Fi?
pause
exit /b 1
