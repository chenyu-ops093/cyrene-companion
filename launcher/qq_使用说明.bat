@echo off
chcp 65001 >nul
title 昔涟 QQ 桥接 · 启动说明

echo ============================================
echo   昔涟 QQ 桥（NapCat）
echo ============================================
echo.
echo 1) 先把电脑上的 QQ 完全退出（右下角托盘 - 退出）
echo 2) 然后运行 NapCat 的 launcher.bat（需要管理员）
echo 3) 用手机 QQ 扫码登录
echo 4) 登录后，在手机 QQ 里给她发消息就行
echo.
echo 桥接服务（必须开着）: http://127.0.0.1:8790/health
echo.
echo 现在按任意键打开 NapCat 目录…
pause >nul
start "" "D:\XilianQQ\NapCat"
echo.
echo 在那个目录里右键 launcher.bat → 以管理员身份运行
pause
