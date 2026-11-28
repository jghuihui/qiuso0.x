@echo off
rem ===========================================================================
rem  QIU++ 编译器构建脚本 (Windows)
rem  使用的 gcc 默认在 D:\MinGW\mingw64\bin\gcc.exe（无需加入 PATH）
rem ===========================================================================
chcp 65001 >nul 2>nul
setlocal

set "ROOT=%~dp0"
cd /d "%ROOT%"

rem ---- 1. 定位 gcc ----
set "GCC=D:\MinGW\mingw64\bin\gcc.exe"
if not exist "%GCC%" (
    if defined QIU_GCC (
        set "GCC=%QIU_GCC%"
    ) else (
        where gcc >nul 2>nul
        if errorlevel 1 (
            echo.
            echo   [x] 找不到 gcc
            echo       请用记事本打开 build.bat，把 GCC 变量改成你的 gcc.exe 完整路径
            echo       或者设置环境变量 QIU_GCC 指向 gcc.exe
            echo.
            exit /b 1
        )
        set "GCC=gcc"
    )
)

echo.
echo   QIU++ 编译器构建
echo   gcc: %GCC%
echo.

if not exist build mkdir build

echo   [1/4] 构建 runtime 嵌入工具 ...
"%GCC%" -std=gnu11 -O1 -o build\embed.exe tools\embed.c
if errorlevel 1 goto :fail

echo   [2/4] 嵌入运行时库 ...
build\embed.exe runtime\qiu_runtime.h src\runtime_embed.c
if errorlevel 1 goto :fail

echo   [3/4] 编译 qiuc.exe ...
"%GCC%" -std=gnu11 -O2 -w -o build\qiuc.exe src\main.c src\lexer.c src\parser.c src\codegen.c src\opt.c src\native.c src\asm.c src\pe.c src\runtime_embed.c
if errorlevel 1 goto :fail

echo   [4/4] 编译 IDE (qiuide.exe) ...
"%GCC%" -std=gnu11 -O2 -w -o build\qiuide.exe ide\server.c -lws2_32
if errorlevel 1 goto :fail

echo.
echo   完成 -^> build\qiuc.exe  build\qiuide.exe
echo.
echo   两种后端:
echo     build\qiuc.exe run examples\hello.qiu                 (C 后端，经 gcc)
echo     build\qiuc.exe run examples\hello.qiu --arch x64      (原生 x86-64 机器码)
echo     build\qiuc.exe run examples\hello.qiu --arch x86      (原生 x86 机器码)
echo.
echo   打开 IDE:
echo     build\qiuide.exe
echo.
exit /b 0

:fail
echo.
echo   [x] 构建失败
echo.
exit /b 1
