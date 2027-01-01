@echo off
setlocal
cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>nul
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 goto :venv_error
)

".venv\Scripts\python.exe" -c "import sys; sys.exit(sys.version_info < (3, 10))"
if errorlevel 1 goto :python_error

".venv\Scripts\python.exe" -c "import tkinter" >nul 2>nul
if errorlevel 1 goto :tk_error

".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :install_error

".venv\Scripts\python.exe" partlist.py
set "APP_EXIT_CODE=%ERRORLEVEL%"
if not "%APP_EXIT_CODE%"=="0" (
    echo The application exited with an error.
    pause
)
exit /b %APP_EXIT_CODE%

:venv_error
echo Could not create the virtual environment. Install Python 3.10 or newer first.
pause
exit /b 1

:python_error
echo Python 3.10 or newer is required. Recreate .venv with a supported Python version.
pause
exit /b 1

:tk_error
echo Tkinter is missing. Reinstall Python with Tcl/Tk support enabled.
pause
exit /b 1

:install_error
echo Could not install dependencies from requirements.txt.
pause
exit /b 1
