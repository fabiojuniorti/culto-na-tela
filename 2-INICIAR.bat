@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title DataShow - Iniciar
set "URL_OPERADOR=http://127.0.0.1:8080"

echo Iniciando a Plataforma Multimidia para Igreja...
if not exist "%~dp0docker-compose.yml" goto :sem_compose
where docker >nul 2>&1
if errorlevel 1 goto :sem_docker

call :aguardar_docker 120
if errorlevel 1 goto :docker_nao_iniciou

docker compose up -d
if errorlevel 1 goto :erro_compose

call :aguardar_http 120
if errorlevel 1 goto :http_nao_respondeu

echo Plataforma no ar: %URL_OPERADOR%
echo Use Chrome ou Edge, principalmente para o player DataShow do Spotify.
start "" "%URL_OPERADOR%"
timeout /t 3 /nobreak >nul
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
echo Abra o Docker Desktop manualmente e veja a mensagem dele.
echo Depois rode 2-INICIAR.bat novamente.
pause
exit /b 1

:erro_compose
echo ERRO ao iniciar os conteineres.
echo Confira se o Docker esta aberto e se a porta 8080 esta livre.
echo Veja o GUIA-WINDOWS.txt, secao Problemas comuns.
pause
exit /b 1

:http_nao_respondeu
echo A plataforma nao respondeu em %URL_OPERADOR% a tempo.
echo Aguarde um pouco e abra esse endereco no Chrome ou Edge.
echo Se nao abrir, rode 3-PARAR.bat e depois 2-INICIAR.bat.
pause
exit /b 1
