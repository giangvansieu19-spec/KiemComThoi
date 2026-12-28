@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
set "PYTHONHOME="
set "PYTHONPATH="
set "PY=.venv\Scripts\python.exe"
for %%F in (app.py qa_steps.py qa_wait.py qa_variables.py qa_backup.py qa_evidence.py web\index.html web\demo.html web\locator-risk.js web\picker.js web\record.js) do if not exist "%%F" goto missing
if not exist "requirements.txt" goto missing
if exist "%PY%" goto check

echo Đang tạo môi trường Python cho QA Studio...
py -3 -c "import sys; sys.exit(sys.version_info[:2] < (3,11))" >nul 2>&1
if not errorlevel 1 goto launcher
python -c "import sys; sys.exit(sys.version_info[:2] < (3,11))" >nul 2>&1
if errorlevel 1 goto nopython
python -m venv .venv
if errorlevel 1 goto broken
goto check

:launcher
py -3 -m venv .venv
if errorlevel 1 goto broken

:check
"%PY%" -c "import sys; sys.exit(sys.version_info[:2] < (3,11) or sys.prefix == sys.base_prefix)"
if errorlevel 1 goto broken
"%PY%" -m pip install --disable-pip-version-check --no-index --dry-run -r requirements.txt >nul 2>&1
if errorlevel 1 goto install
"%PY%" -c "import openpyxl, requests, playwright.sync_api, qa_evidence" >nul 2>&1
if not errorlevel 1 goto run

:install
echo Đang cài thư viện từ requirements.txt...
"%PY%" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
"%PY%" -c "import openpyxl, requests, playwright.sync_api, qa_evidence"
if errorlevel 1 goto broken

:run
echo Đang mở QA Studio tại http://127.0.0.1:8765
"%PY%" -B app.py
if errorlevel 1 goto appfailed
exit /b 0

:missing
echo Thiếu mã nguồn, thư mục web hoặc requirements.txt. Hãy tải đầy đủ dự án.
goto error
:nopython
echo Cần cài Python 3.11 trở lên cho Windows và bật Add Python to PATH.
goto error
:broken
echo Không thể dùng .venv. Kiểm tra Python và quyền ghi thư mục.
echo Nếu .venv bị lỗi, đổi tên thư mục đó rồi mở lại Start.bat.
goto error
:failed
echo Không cài được thư viện. Kiểm tra mạng và thông báo pip phía trên.
goto error
:appfailed
echo QA Studio không khởi động được hoặc đã dừng do lỗi. Xem thông báo phía trên.
:error
pause
exit /b 1
