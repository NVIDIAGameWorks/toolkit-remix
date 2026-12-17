@echo off
rem Create a Python virtual environment using packman's Python

set "VENV_DIR=%~dp0.venv"

rem Run the venv Python instead of looking for the file: its base Python can be gone, for example after a Windows
rem reinstall that kept the repository
"%VENV_DIR%\Scripts\python.exe" -c "" >nul 2>&1
if %errorlevel% equ 0 (
    echo Virtual environment already exists at %VENV_DIR%
    exit /b 0
)

echo Creating virtual environment...
call "%~dp0tools\packman\python.bat" -m venv --clear "%VENV_DIR%"
if errorlevel 1 (
    echo ERROR: Failed to create virtual environment
    exit /b 1
)

echo.
echo Virtual environment created at %VENV_DIR%
echo Activate with: .venv\Scripts\activate
