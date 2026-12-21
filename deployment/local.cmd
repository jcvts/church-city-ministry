@echo off
setlocal
rem Internal staging launcher: demonstration only.
if not defined LOCALAPPDATA exit /b 2
set "DATA_DIR=%LOCALAPPDATA%\ChurchCityKids\Demo"
if "%~1"=="prepare" goto run
if "%~1"=="bootstrap-admin" goto run
if "%~1"=="check" goto run
if "%~1"=="serve" goto run
echo Usage: local.cmd prepare^|bootstrap-admin^|check^|serve
exit /b 2
:run
pushd "%~dp0..\app" || exit /b 1
"%~dp0..\runtime\python.exe" -B -m church_city_kids.production "%~1" --data-dir "%DATA_DIR%" --alembic-config "%~dp0..\app\alembic.ini" --frontend-dir "%~dp0..\frontend"
set "RC=%ERRORLEVEL%"
popd
exit /b %RC%
