@echo off
setlocal
cd /d "%~dp0"
set "PYEXE="
set "RT=%~dp0..\.relay-runtime"
if not defined RELAY_MODEL if exist "%RT%\qwen2.5-1.5b-instruct-q4_k_m.gguf" set "RELAY_MODEL=%RT%\qwen2.5-1.5b-instruct-q4_k_m.gguf"
if not defined RELAY_BGE if exist "%RT%\bge\model_quantized.onnx" set "RELAY_BGE=%RT%\bge"
set "RTBASE="
set "CONFIG=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\selected-framework"
if exist "%CONFIG%" set /p "RTBASE="<"%CONFIG%"
if defined RTBASE if exist "%RTBASE%\dependencies\python\python.exe" set "PYEXE=%RTBASE%\dependencies\python\python.exe"
if exist "%RT%\venv15\Scripts\python.exe" set "PYEXE=%RT%\venv15\Scripts\python.exe"
if exist ".venv\Scripts\python.exe" set "PYEXE=%CD%\.venv\Scripts\python.exe"
if not defined PYEXE for %%N in (python.exe) do if not "%%~$PATH:N"=="" if /I not "%%~$PATH:N"=="%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe" set "PYEXE=%%~$PATH:N"
if not defined PYEXE for %%N in (py.exe) do if not "%%~$PATH:N"=="" set "PYEXE=%%~$PATH:N"
if not defined PYEXE (
 echo Python 3.12 recommended. See README.md
 pause
 exit /b 1
)
"%PYEXE%" -B -c "import fastapi,onnxruntime,mcp" 2>nul
if errorlevel 1 (
 echo Missing packages. Install requirements.txt first. See README.md.
 if /i not "%~1"=="--mcp" pause
 exit /b 1
)
if /i "%~1"=="--mcp" (
 "%PYEXE%" -X utf8 -B -m relaytrace.tools
 exit /b
)
if /i "%~1"=="--test" (
 "%PYEXE%" -X utf8 -B -m unittest discover -s tests -v
 exit /b
)
"%PYEXE%" -X utf8 -B -m relaytrace serve --port 0 --open
if errorlevel 1 pause
