@echo off
chcp 65001 >nul
title 安全作业通 - 手机访问
cd /d "%~dp0"
echo ============================================
echo   安全作业通 手机访问助手
echo ============================================
echo.
echo 本机局域网地址：
ipconfig | findstr /i "IPv4"
echo.
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /i "IPv4"') do (
  for /f "tokens=* delims= " %%b in ("%%a") do echo   手机浏览器打开:  http://%%b:8080
)
echo.
echo 注意：
echo   1. 手机必须连同一个 Wi-Fi，不要用移动数据
echo   2. 地址是 http:// 不是 https://
echo   3. 打不开先按 Ctrl+C 结束，再双击 启动.bat 重启服务
echo   4. http 下离线缓存和拍照会被浏览器禁用，长期使用请看 README 的“局域网 HTTPS”
echo.
pause
