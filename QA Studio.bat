@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONDONTWRITEBYTECODE=1"
set "PY=.venv\Scripts\python.exe"
if exist ".updates\active" goto recover
if exist ".updates\pending.json" goto recover
goto ready
:recover
"%PY%" -I -B ".updates\worker.py" recover
if errorlevel 1 (
    echo Đang cập nhật hoặc cần khôi phục. Hãy thử mở lại sau.
    goto error
)
:ready
if exist ".updates\python.txt" set /p PY=<".updates\python.txt"
for %%F in (
    app.py requirements.txt web\updates.js launcher\worker.py launcher\updates.py launcher\release.pub
    launcher\__init__.py launcher\launcher.py launcher\desktop.ps1
    core\__init__.py core\backup.py core\environments.py core\evidence.py core\projects.py core\reports.py
    core\steps.py core\telegram.py core\variables.py core\wait.py
    web\index.html web\studio.css web\studio.js web\telegram.js web\demo.html
    web\qa-studio.ico web\qa-studio.svg web\inter-latin-600.woff2 web\Inter-LICENSE.txt
    web\locator-risk.js web\picker.js web\record.js
) do if not exist "%%F" (
    echo Thiếu tệp %%F
    goto missing
)
if /i "%~1"=="stop" goto stop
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
"%PY%" -c "import openpyxl, requests, playwright.sync_api, core.evidence" >nul 2>&1
if not errorlevel 1 goto run

:install
echo Đang cài thư viện từ requirements.txt...
"%PY%" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
"%PY%" -c "import openpyxl, requests, playwright.sync_api, core.evidence"
if errorlevel 1 goto broken

:run
echo Đang mở QA Studio...
powershell.exe -NoProfile -NonInteractive -File "%~dp0launcher\desktop.ps1"
if errorlevel 1 echo Không tạo được shortcut. Bạn vẫn có thể mở QA Studio bằng tệp này.
"%PY%" -X utf8 -B -m launcher.launcher
if errorlevel 1 goto appfailed
exit /b 0

:stop
if not exist "%PY%" goto broken
"%PY%" -X utf8 -B -m launcher.launcher stop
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
echo Nếu .venv bị lỗi, đổi tên thư mục đó rồi mở lại QA Studio.bat.
goto error
:failed
echo Không cài được thư viện. Kiểm tra mạng và thông báo pip phía trên.
goto error
:appfailed
echo QA Studio không khởi động được hoặc đã dừng do lỗi. Xem thông báo phía trên.
:error
pause
exit /b 1
