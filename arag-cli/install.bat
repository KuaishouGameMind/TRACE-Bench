@echo off
setlocal enabledelayedexpansion

set BINARY_NAME=arag-cli

:: Get script directory (remove trailing backslash)
set "SCRIPT_DIR=%~dp0"
if "%SCRIPT_DIR:~-1%"=="\" set "SCRIPT_DIR=%SCRIPT_DIR:~0,-1%"

cd /d "%SCRIPT_DIR%"

:: Read version from Cargo.toml
for /f "tokens=2 delims== " %%v in ('findstr /r "^version" Cargo.toml') do (
    set "VERSION=%%~v"
)
:: Remove quotes
set "VERSION=%VERSION:"=%"

echo ==========================================
echo   Arag CLI Installation Script (Windows) v%VERSION%
echo ==========================================
echo.
echo Source directory: %SCRIPT_DIR%

:: Pull latest source
if exist ".git" (
    where git >nul 2>&1
    if !ERRORLEVEL! equ 0 (
        echo.
        echo Pulling latest source...
        git pull || echo   git pull failed, continuing with current source
    )
)

:: Detect/install Rust
where rustc >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo Installing Rust...
    powershell -Command "Invoke-WebRequest -Uri 'https://win.rustup.rs' -OutFile '%TEMP%\rustup-init.exe'"
    "%TEMP%\rustup-init.exe" -y
    call "%USERPROFILE%\.cargo\env"
) else (
    echo Rust is already installed
)

:: Install markitdown (required for build-index --input-dir)
echo.
where pip3 >nul 2>&1
if %ERRORLEVEL% equ 0 (
    echo Installing markitdown (file format conversion dependency)...
    pip3 install "markitdown[all]" -q 2>nul || echo   markitdown installation failed (optional, only needed for build-index --input-dir)
) else (
    where pip >nul 2>&1
    if %ERRORLEVEL% equ 0 (
        echo Installing markitdown (file format conversion dependency)...
        pip install "markitdown[all]" -q 2>nul || echo   markitdown installation failed (optional, only needed for build-index --input-dir)
    ) else (
        echo   pip not detected, skipping markitdown installation (optional, only needed for build-index --input-dir)
    )
)

echo.
echo Pre-fetching dependencies...
cargo fetch >nul 2>&1

echo.
echo Building (may take a few minutes the first time)...
cargo build --release

if not exist "%SCRIPT_DIR%\target\release\%BINARY_NAME%.exe" (
    echo Build failed
    exit /b 1
)

echo.
echo Installing to %USERPROFILE%\.cargo\bin\
if not exist "%USERPROFILE%\.cargo\bin" mkdir "%USERPROFILE%\.cargo\bin"
copy /Y "%SCRIPT_DIR%\target\release\%BINARY_NAME%.exe" "%USERPROFILE%\.cargo\bin\%BINARY_NAME%.exe" >nul

:: Install pre-built knowledge base
set INDEX_SRC=%SCRIPT_DIR%\index
set INDEX_DST=%USERPROFILE%\.arag\kb\default

if exist "%INDEX_SRC%\arag_index.json" (
    if exist "%INDEX_DST%\arag_index.json" (
        echo Existing knowledge base detected, skipping overwrite (delete %USERPROFILE%\.arag\kb\default\ manually to update)
    ) else (
        echo.
        echo Installing pre-built knowledge base to %INDEX_DST% ...
        if not exist "%INDEX_DST%" mkdir "%INDEX_DST%"
        xcopy /E /Y "%INDEX_SRC%\*" "%INDEX_DST%\" >nul
        echo Knowledge base installation complete
    )
)

:: Install Skill
set SKILL_SRC=%SCRIPT_DIR%\skill\arag-cli
set SKILL_DST=%USERPROFILE%\.agents\skills\arag-cli

if exist "%SKILL_SRC%\SKILL.md" (
    echo.
    echo Installing Skill to %SKILL_DST% ...
    if not exist "%SKILL_DST%" mkdir "%SKILL_DST%"
    xcopy /E /Y "%SKILL_SRC%\*" "%SKILL_DST%\" >nul
    echo Skill installation complete
)

echo.
echo ==========================================
echo   Installation complete!
echo ==========================================
echo.
echo Please add the following path to your PATH:
echo   %USERPROFILE%\.cargo\bin
echo.
echo You can then use arag-cli from any directory:
echo   arag-cli health
echo.
endlocal