@echo off
setlocal
python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 exit /b 1
pyinstaller --clean --noconfirm ooxmeta.spec
echo.
echo Build finished: dist\ooxmeta.exe
pause
