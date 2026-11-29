@echo off
rem 打开一个能打中文的终端（Windows Terminal + 代码页 936）
rem 旧的 cmd 黑窗口在 chcp 65001 下经常打不出中文；这个窗口不会。
cd /d "%~dp0.."
where wt.exe >nul 2>nul
if errorlevel 1 (
    echo 这台机器没有 Windows Terminal，用普通窗口 + 936 代码页打开。
    cmd /k chcp 936
) else (
    start "" wt.exe -d "%~dp0.." cmd /k chcp 936
)
