
@echo off
rem Activate the existing Data Engineering environment.

set "PROJECT_DIR=%~dp0"
set "VENV_DIR=%PROJECT_DIR%venv"
set "VENV_PYTHON=%VENV_DIR%\Scripts\python.exe"
set "VENV_ACTIVATE=%VENV_DIR%\Scripts\activate.bat"

rem Validate the project-local mise configuration.
if not exist "%PROJECT_DIR%mise.toml" if not exist "%PROJECT_DIR%.mise.toml" (
    echo ERROR: Project mise.toml not found.
    exit /b 1
)

rem Validate the existing virtual environment.
if not exist "%VENV_PYTHON%" (
    echo ERROR: Virtual environment Python not found:
    echo "%VENV_PYTHON%"
    exit /b 1
)

if not exist "%VENV_ACTIVATE%" (
    echo ERROR: Virtual environment activation script not found:
    echo "%VENV_ACTIVATE%"
    exit /b 1
)

rem Resolve Python through the project-local mise configuration.
pushd "%PROJECT_DIR%"
mise exec -- python --version
if errorlevel 1 (
    popd
    echo ERROR: Could not resolve Python through mise.
    exit /b 1
)
popd

rem Activate the existing environment in this CMD session.
call "%VENV_ACTIVATE%"
if errorlevel 1 (
    echo ERROR: Virtual environment activation failed.
    exit /b 1
)

rem Verify the active interpreter.
python -c "import sys; print('Python:', sys.version); print('Executable:', sys.executable)"
if errorlevel 1 (
    echo ERROR: Python verification failed.
    exit /b 1
)

echo.
echo Data Engineering environment activated.
echo VIRTUAL_ENV: %VIRTUAL_ENV%
echo Working directory: %CD%
echo.
