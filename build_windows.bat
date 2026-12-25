@echo off
setlocal
cd /d "%~dp0"

py -3 -m pip install --upgrade pip
if errorlevel 1 goto :error
py -3 -m pip install -r requirements.txt pywebview pyinstaller
if errorlevel 1 goto :error

py -3 -m PyInstaller --noconfirm --clean --windowed --onedir ^
  --name RecipeAggregator ^
  --add-data "frontend;frontend" ^
  --add-data "database/recipes.sqlite3;database" ^
  --collect-all uvicorn ^
  --collect-all webview ^
  desktop_launcher.py
if errorlevel 1 goto :error
if not exist "dist\RecipeAggregator\RecipeAggregator.exe" goto :error

echo.
echo Build complete: dist\RecipeAggregator\RecipeAggregator.exe
echo Copy the entire dist\RecipeAggregator folder to the target PC.
exit /b 0

:error
echo.
echo Build failed. Check the error messages above.
pause
exit /b 1
