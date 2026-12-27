@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title DataShow - Datashow
set "URL_DATASHOW=http://127.0.0.1:8080/projecao"

echo Abrindo a tela do datashow: %URL_DATASHOW%
echo.
echo Dicas:
echo 1. Conecte o projetor/TV e aperte Win+P, escolhendo Estender.
echo 2. Arraste esta janela do navegador para a segunda tela.
echo 3. Aperte F11 para tela cheia. Aperte F11 ou Esc para sair.
echo 4. O operador fica na tela do notebook em http://127.0.0.1:8080
echo.
echo Se a pagina nao abrir, inicie a plataforma pelo atalho
echo Iniciar DataShow ou pelo arquivo 2-INICIAR.bat.
start "" "%URL_DATASHOW%"
timeout /t 5 /nobreak >nul
exit /b 0
