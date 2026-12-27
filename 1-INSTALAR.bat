@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title DataShow - Instalar
set "URL_OPERADOR=http://127.0.0.1:8080"
set "URL_DATASHOW=http://127.0.0.1:8080/projecao"

echo ============================================================
echo  Plataforma Multimidia para Igreja - Instalacao no Windows
echo ============================================================
echo.
echo Requisitos: Windows 10 64 bits versao 22H2 (build 19045 ou
echo mais nova), 8 GB de RAM, virtualizacao ativada na BIOS/UEFI
echo e Docker Desktop com WSL 2.
echo.
echo Conferindo este computador...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$os=Get-CimInstance Win32_OperatingSystem; $ram=[math]::Round($os.TotalVisibleMemorySize/1MB,1); $cpu=Get-CimInstance Win32_Processor | Select-Object -First 1; Write-Host ('Sistema: ' + $os.Caption); Write-Host ('Versao/build: ' + $os.Version + ' (build ' + $os.BuildNumber + ')'); Write-Host ('Arquitetura: ' + $os.OSArchitecture); Write-Host ('Memoria RAM: ' + $ram + ' GB'); if ([int]$os.BuildNumber -lt 19045) { Write-Host 'AVISO: build abaixo de 19045. Atualize o Windows 10 para a versao 22H2.' -ForegroundColor Yellow }; if ($ram -lt 7.5) { Write-Host 'AVISO: menos de 8 GB de RAM. O Docker pode ficar lento ou nao iniciar.' -ForegroundColor Yellow }; if ($cpu.VirtualizationFirmwareEnabled -eq $false) { Write-Host 'AVISO: virtualizacao parece DESATIVADA. Ative na BIOS/UEFI.' -ForegroundColor Yellow } elseif ($cpu.VirtualizationFirmwareEnabled -eq $true) { Write-Host 'Virtualizacao: ativada.' } else { Write-Host 'Virtualizacao: confira em Gerenciador de Tarefas, Desempenho, CPU.' }"
echo.

if not exist "%~dp0docker-compose.yml" goto :sem_compose

where docker >nul 2>&1
if errorlevel 1 goto :sem_docker

call :aguardar_docker 180
if errorlevel 1 goto :docker_nao_iniciou

echo.
echo Construindo e iniciando a plataforma...
echo Na primeira vez isso baixa imagens e pode demorar alguns minutos.
echo Mantenha a internet conectada e nao feche esta janela.
echo.
docker compose up -d --build
if errorlevel 1 goto :erro_compose

call :aguardar_http 180
if errorlevel 1 goto :http_nao_respondeu

echo.
echo Criando atalhos na Area de Trabalho...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p='%~dp0'; $d=[Environment]::GetFolderPath('Desktop'); $w=New-Object -ComObject WScript.Shell; foreach ($i in @(@('Iniciar DataShow.lnk','2-INICIAR.bat'),@('Parar DataShow.lnk','3-PARAR.bat'))) { $s=$w.CreateShortcut((Join-Path $d $i[0])); $s.TargetPath=(Join-Path $p $i[1]); $s.WorkingDirectory=$p; $s.Save() }; Set-Content -Path (Join-Path $d 'DataShow Operador.url') -Value @('[InternetShortcut]','URL=http://127.0.0.1:8080') -Encoding ASCII; Set-Content -Path (Join-Path $d 'DataShow Datashow.url') -Value @('[InternetShortcut]','URL=http://127.0.0.1:8080/projecao') -Encoding ASCII; Write-Host 'Atalhos criados: Iniciar DataShow, Parar DataShow, DataShow Operador e DataShow Datashow.'"
if errorlevel 1 echo AVISO: nao foi possivel criar todos os atalhos. Use os arquivos .bat desta pasta.

echo.
echo ============================================================
echo  Instalacao concluida. A plataforma esta no ar.
echo  Operador: %URL_OPERADOR%
echo  Datashow: %URL_DATASHOW%
echo.
echo  Use Chrome ou Edge, principalmente para o player
echo  DataShow do Spotify. Se abrir em outro navegador,
echo  copie o endereco do operador para o Chrome ou Edge.
echo ============================================================
start "" "%URL_OPERADOR%"
echo.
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
if not errorlevel 1 (
  echo Plataforma respondendo em %URL_OPERADOR%
  exit /b 0
)
if %ESPERADO% GEQ %LIMITE% exit /b 1
timeout /t 3 /nobreak >nul
set /a ESPERADO+=3
echo Aguardando a plataforma responder... %ESPERADO% de %LIMITE% segundos.
goto :aguardar_http_loop

:sem_compose
echo ERRO: docker-compose.yml nao encontrado nesta pasta.
echo Extraia o ZIP inteiro e rode 1-INSTALAR.bat de dentro da
echo pasta plataforma-multimidia-igreja.
pause
exit /b 1

:sem_docker
echo O Docker Desktop ainda nao esta instalado neste computador.
echo Abrindo a pagina oficial de download...
start "" "https://www.docker.com/products/docker-desktop/"
echo.
echo 1. Baixe e instale o Docker Desktop para Windows.
echo 2. Mantenha a opcao WSL 2 durante a instalacao.
echo 3. Reinicie o notebook se o instalador pedir.
echo 4. Abra o Docker Desktop e espere ele ficar pronto.
echo 5. Rode este 1-INSTALAR.bat novamente.
echo.
pause
exit /b 1

:docker_nao_iniciou
echo ERRO: o Docker nao iniciou dentro do tempo esperado.
echo Abra o Docker Desktop manualmente, veja a mensagem dele e
echo confira WSL 2 e virtualizacao. Depois rode 1-INSTALAR.bat
echo novamente. Veja o GUIA-WINDOWS.txt, secao Problemas comuns.
pause
exit /b 1

:erro_compose
echo ERRO ao construir/iniciar os conteineres.
echo Confira a internet na primeira instalacao, se o Docker esta
echo aberto e se a porta 8080 nao esta ocupada por outro programa.
echo Veja o GUIA-WINDOWS.txt, secao Problemas comuns.
pause
exit /b 1

:http_nao_respondeu
echo Os conteineres foram iniciados, mas a plataforma nao
echo respondeu em %URL_OPERADOR% dentro do tempo esperado.
echo Aguarde um pouco e abra esse endereco no Chrome ou Edge.
echo Se nao abrir, rode 3-PARAR.bat e depois 2-INICIAR.bat.
echo Veja o GUIA-WINDOWS.txt, secao Problemas comuns.
pause
exit /b 1
