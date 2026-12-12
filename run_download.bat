@echo off
chcp 65001 > nul
cd /d "%~dp0"

set "PYTHON_EXE=C:\Users\miche\miniconda3\python.exe"
if not exist "%PYTHON_EXE%" (
    set "PYTHON_EXE=python"
)

"%PYTHON_EXE%" main.py %*
