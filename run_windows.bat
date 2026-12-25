@echo off
setlocal
cd /d "%~dp0"
title Recipe Aggregator - Build and Run

echo Building Recipe Aggregator...
call "%~dp0build_windows.bat"
if errorlevel 1 goto :error

set "APP_DIR=%~dp0dist\RecipeAggregator"
set "APP_EXE=%APP_DIR%\RecipeAggregator.exe"
if not exist "%APP_EXE%" goto :error

echo.
echo Starting RecipeAggregator.exe...
start "" /D "%APP_DIR%" "%APP_EXE%"
if errorlevel 1 goto :error
exit /b 0

:error
echo.
echo Build or launch failed. Check the messages above.
pause
exit /b 1
