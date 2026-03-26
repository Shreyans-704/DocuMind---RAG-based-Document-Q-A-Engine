@echo off
REM DocuMind Setup Script for Windows

echo.
echo ========================================
echo  DocuMind - Backend Setup
echo ========================================
echo.

REM Check if Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ Python is not installed or not in PATH
    echo Please install Python 3.8+ from python.org
    exit /b 1
)

echo ✅ Python detected

REM Create virtual environment if it doesn't exist
if not exist venv (
    echo 📦 Creating virtual environment...
    python -m venv venv
    echo ✅ Virtual environment created
) else (
    echo ✅ Virtual environment already exists
)

REM Activate virtual environment
echo 🔧 Activating virtual environment...
call venv\Scripts\activate.bat

REM Install dependencies
echo 📥 Installing dependencies...
pip install -r requirements.txt -q
echo ✅ Dependencies installed

echo.
echo ========================================
echo  Setup Complete! 🚀
echo ========================================
echo.
echo To start the development server, run:
echo   uvicorn app.main:app --reload
echo.
echo API Documentation:
echo   http://localhost:8000/docs
echo.
echo To deactivate the virtual environment:
echo   deactivate
echo.
