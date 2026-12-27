@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title DataShow - Atualizar
set "URL_OPERADOR=http://127.0.0.1:8080"

echo ============================================================
echo  Atualizar a Plataforma Multimidia para Igreja
echo ============================================================
echo Este arquivo reconstroi a plataforma com os arquivos atuais
echo desta pasta. A pasta data NAO e apagada: playlist, slides,
echo Biblias baixadas e configuracoes sao preservados.
echo.
echo Antes de atualizar, o ideal e fazer backup da pasta data.
echo Veja o GUIA-WINDOWS.txt.
echo.
pause

if not exist "%~dp0docker-compose.yml" goto :sem_compose
where docker >nul 2>&1
if errorlevel 1 goto :sem_docker

call :aguardar_docker 120
if errorlevel 1 goto :docker_nao_iniciou

echo Reconstruindo e reiniciando...
docker compose up -d --build
if errorlevel 1 goto :erro_compose

call :aguardar_http 180
if errorlevel 1 goto :http_nao_respondeu

echo Atualizacao concluida. Plataforma no ar: %URL_OPERADOR%
echo Se o navegador mostrar a versao antiga, aperte Ctrl+F5.
start "" "%URL_OPERADOR%"
pause
exit /b 0

:aguardar_docker
set /a LIMITE=%~1
set /a ESPERADO=0
docker info >nul 2>&1
if not errorlevel 1 exit /b 0
echo O Docker nao esta respondendo. Tentando abrir o Docker Desktop...
if exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" start "" "%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
if exist "%LocalAppData%\Programs\DockerDesktop\Docker Desktop.exe" start "" "%LocalAppData%\Programs\DockerDesktop\Docker Desktop.exe"
:aguardar_docker_loop
timeout /t 3 /nobreak >nul
set /a ESPERADO+=3
docker info >nul 2>&1
if not errorlevel 1 (
  echo Docker pronto.
  exit /b 0
)
if %ESPERADO% GEQ %LIMITE% exit /b 1
echo Aguardando o Docker iniciar... %ESPERADO% de %LIMITE% segundos.
goto :aguardar_docker_loop

:aguardar_http
set /a LIMITE=%~1
set /a ESPERADO=0
:aguardar_http_loop
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 'http://127.0.0.1:8080'; if ($r.StatusCode -ge 200 -and $r.StatusCode -lt 500) { exit 0 } else { exit 1 } } catch { exit 1 }"
if not errorlevel 1 exit /b 0
if %ESPERADO% GEQ %LIMITE% exit /b 1
timeout /t 3 /nobreak >nul
set /a ESPERADO+=3
echo Aguardando a plataforma responder... %ESPERADO% de %LIMITE% segundos.
goto :aguardar_http_loop

:sem_compose
echo ERRO: docker-compose.yml nao encontrado nesta pasta.
echo Rode este arquivo de dentro da pasta plataforma-multimidia-igreja.
pause
exit /b 1

:sem_docker
echo O Docker Desktop nao foi encontrado.
echo Rode 1-INSTALAR.bat para ver as orientacoes de instalacao.
pause
exit /b 1

:docker_nao_iniciou
echo ERRO: o Docker nao iniciou dentro do tempo esperado.
echo Abra o Docker Desktop manualmente e tente novamente.
pause
exit /b 1

:erro_compose
echo ERRO ao reconstruir/iniciar os conteineres.
echo A pasta data nao foi apagada. Confira internet e Docker.
echo Veja o GUIA-WINDOWS.txt, secao Problemas comuns.
pause
exit /b 1

:http_nao_respondeu
echo A plataforma nao respondeu em %URL_OPERADOR% a tempo.
echo A pasta data nao foi apagada. Aguarde e tente abrir o
echo endereco no Chrome ou Edge, ou rode 2-INICIAR.bat.
pause
exit /b 1
