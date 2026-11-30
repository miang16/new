@echo off
cd /d "%~dp0android"
where gradle >nul 2>&1 || (echo Install Gradle 8.9, JDK 17 and Android SDK 35, or use Android Studio. & pause & exit /b 1)
call gradle --no-daemon :app:assembleDebug
if errorlevel 1 (pause & exit /b 1)
copy /Y app\build\outputs\apk\debug\app-debug.apk ..\Field-Pro-debug.apk
pause
