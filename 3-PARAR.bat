@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title DataShow - Parar

echo Parando a Plataforma Multimidia para Igreja...
echo Os dados da pasta data serao preservados.
if not exist "%~dp0docker-compose.yml" goto :sem_compose
where docker >nul 2>&1
if errorlevel 1 goto :sem_docker

docker info >nul 2>&1
if errorlevel 1 goto :docker_parado

docker compose down
if errorlevel 1 goto :erro

echo.
echo Plataforma parada. Playlist, slides, Biblias baixadas e
echo configuracoes continuam guardados na pasta data.
echo Para ligar de novo, use o atalho Iniciar DataShow.
pause
exit /b 0

:sem_compose
echo ERRO: docker-compose.yml nao encontrado nesta pasta.
echo Rode este arquivo de dentro da pasta plataforma-multimidia-igreja.
pause
exit /b 1

:sem_docker
echo O Docker Desktop nao foi encontrado. Nada foi alterado.
pause
exit /b 1

:docker_parado
echo O Docker nao esta respondendo; provavelmente a plataforma
echo ja esta parada. Nenhum dado foi apagado.
pause
exit /b 0

:erro
echo ERRO ao parar os conteineres. Nenhum dado foi apagado.
echo Feche e abra o Docker Desktop e tente novamente.
pause
exit /b 1
