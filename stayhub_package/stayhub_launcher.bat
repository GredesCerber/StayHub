@echo off
setlocal ENABLEEXTENSIONS
chcp 65001 > nul
cd /d "%~dp0"

set "ROOT_DIR=%~dp0"
set "VENV_DIR=%ROOT_DIR%venv"
set "VENV_PYTHON=%VENV_DIR%\Scripts\python.exe"
set "DB_FILE=stayhub.db"
set "REQUIREMENTS=%ROOT_DIR%requirements.txt"
set "PYTHON_CMD=%VENV_PYTHON%"

if /I "%~1"=="db" (
    call :open_db
    goto end
)
if /I "%~1"=="seed" (
    set "SEED_LANG=%~2"
    call :seed_db
    goto end
)
if /I "%~1"=="reset" (
    call :reset_db
    goto end
)
if /I "%~1"=="server" (
    call :start_server
    goto end
)

:menu
cls
echo ===============================
echo         StayHub Launcher
echo ===============================
echo [1] Запустить сервер (откроется браузер)
echo [2] Заполнить базу демонстрационными данными
echo [3] Открыть базу в консоли SQLite
echo [4] Очистить базу (удалить stayhub.db)
echo [5] Выход
echo.
set "CHOICE="
set /p "CHOICE=Выберите пункт и нажмите Enter: "
if "%CHOICE%"=="1" (
    call :start_server
    goto menu
)
if "%CHOICE%"=="2" (
    call :menu_seed
    goto menu
)
if "%CHOICE%"=="3" (
    call :open_db
    goto menu
)
if "%CHOICE%"=="4" (
    call :reset_db
    goto menu
)
if "%CHOICE%"=="5" goto end
goto menu

:start_server
call :ensure_env
if errorlevel 1 exit /b 1
if not exist "%DB_FILE%" (
    echo Файл базы "%DB_FILE%" не найден. Он будет создан автоматически при запуске сервера.
    echo Если нужны демонстрационные данные, воспользуйтесь пунктом 2 меню перед запуском.
)
echo Запуск сервера StayHub...
start "StayHub Server" "%PYTHON_CMD%" -m uvicorn app.main:app --reload
echo Ожидание запуска сервера...
set "WAIT_TRIES=0"
:wait_server
"%PYTHON_CMD%" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=1)" > nul 2>&1
if not errorlevel 1 goto server_ready
set /a WAIT_TRIES+=1
if %WAIT_TRIES% GEQ 20 goto server_failed
timeout /t 1 > nul
goto wait_server
:server_ready
start "" http://localhost:8000
echo Сервер запущен в отдельном окне. Закрыть его можно крестиком или CTRL+C.
pause
exit /b 0
:server_failed
echo Сервер не ответил за 20 попыток. Причина - в отдельном окне StayHub Server.
echo Если окно уже закрылось, порт 8000 может быть занят другой программой.
echo Если он ещё запускается, откройте http://localhost:8000 позже.
pause
exit /b 1

:menu_seed
rem Пункт 2 меню: спросить язык демо-записей и заполнить базу
set "SEED_LANG="
set /p "SEED_LANG=Язык демо-данных / demo data language [ru/en] (Enter = ru): "
call :seed_db
exit /b 0

:seed_db
call :ensure_env
if errorlevel 1 exit /b 1
if /I "%SEED_LANG%"=="en" (set "SEED_LANG=en") else (set "SEED_LANG=ru")
echo Заполнение базы демонстрационными данными (%SEED_LANG%)...
"%PYTHON_CMD%" seed_data.py --lang %SEED_LANG%
if errorlevel 1 (
    echo Произошла ошибка при заполнении базы.
) else (
    echo Данные загружены успешно.
)
pause
exit /b 0

:open_db
call :ensure_env
if errorlevel 1 exit /b 1
if not exist "%DB_FILE%" (
    echo Файл базы "%DB_FILE%" не найден. Сначала заполните её пунктом 2.
    pause
    exit /b 1
)
echo Открываем SQLite-консоль в новом окне. Для выхода используйте .quit.
start "StayHub SQLite" "%PYTHON_CMD%" -m sqlite3 "%DB_FILE%"
pause
exit /b 0

:reset_db
if not exist "%DB_FILE%" (
    echo Файл базы "%DB_FILE%" уже отсутствует — ничего удалять не нужно.
    pause
    exit /b 0
)
set "CONFIRM="
set /p "CONFIRM=Удалить файл %DB_FILE%? Это действие нельзя отменить (y/n): "
if /I not "%CONFIRM%"=="Y" (
    echo Очистка отменена.
    pause
    exit /b 0
)
del /f /q "%DB_FILE%" > nul 2>&1
if exist "%DB_FILE%" (
    echo Не удалось удалить базу. Проверьте, не используется ли файл другим процессом.
    pause
    exit /b 1
)
echo База успешно удалена. Теперь можно заново заполнить демонстрационными данными.
pause
exit /b 0

:ensure_env
:: Создаём venv при отсутствии и ставим зависимости из requirements.txt
if not exist "%VENV_PYTHON%" (
    echo Виртуальное окружение не найдено. Создаю venv...
    py -3 -m venv "%VENV_DIR%" 2>nul || python -m venv "%VENV_DIR%"
)

if not exist "%VENV_PYTHON%" (
    echo Не удалось создать виртуальное окружение. Проверьте установку Python.
    pause
    exit /b 1
)

set "PYTHON_CMD=%VENV_PYTHON%"

if exist "%REQUIREMENTS%" (
    echo Проверяю и устанавливаю зависимости...
    "%PYTHON_CMD%" -m pip install --upgrade pip >nul
    "%PYTHON_CMD%" -m pip install -r "%REQUIREMENTS%"
    if errorlevel 1 (
        echo Не удалось установить зависимости. Проверьте интернет и сообщения pip выше.
        pause
        exit /b 1
    )
)
exit /b 0

:end
endlocal
exit /b 0
