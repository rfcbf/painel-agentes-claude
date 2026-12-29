# Instala o programa nesta máquina, confere se o painel responde, reabre e desinstala. Só para a máquina de montagem.
$ErrorActionPreference = 'Stop'
$exe = $args[0]; $casa = "$env:LOCALAPPDATA\Programs\Agentes do Claude\Agentes do Claude.exe"; $run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
function Confere($nome, $ok) { if (-not $ok) { Get-Content "$env:LOCALAPPDATA\PainelAgentes\painel.log" -ErrorAction SilentlyContinue | Select-Object -Last 30; throw "falhou: $nome" }; "ok: $nome" }
function Espera($bloco, $s = 40) { for ($i = 0; $i -lt $s * 2; $i++) { try { if (& $bloco) { return $true } } catch {}; Start-Sleep -Milliseconds 500 }; $false }
$responde = { (Invoke-RestMethod 'http://localhost:4777/api/agora' -TimeoutSec 3).indice.pronto }
Start-Process $exe
Confere 'painel responde' (Espera $responde)
Confere 'instalado na pasta do usuário' (Test-Path $casa)
Confere 'abre com o Windows' ((Get-ItemProperty $run).'Agentes do Claude' -like '*--quieto*')
Confere 'atalho no menu Iniciar' (Test-Path "$([Environment]::GetFolderPath('Programs'))\Agentes do Claude.lnk")
Confere 'sistema certo' ((Invoke-RestMethod 'http://localhost:4777/api/agora').sis -eq 'win')
$n = @(Get-Process 'Agentes do Claude').Count
Start-Process $casa; Start-Sleep 3
Confere 'só uma cópia aberta' ($n -eq 1 -and @(Get-Process 'Agentes do Claude').Count -eq 1)
Get-Process python | Where-Object Path -like '*PainelAgentes*' | Stop-Process -Force; Start-Sleep 1
Confere 'religa o painel que caiu' (Espera $responde)
Get-Process 'Agentes do Claude' | Stop-Process -Force
Confere 'painel sai com o app' (Espera { -not (Get-Process python -ErrorAction SilentlyContinue | Where-Object Path -like '*PainelAgentes*') } 20)
Start-Process $casa -ArgumentList '--quieto'; Confere 'abre de novo' (Espera $responde)
# Atualização sozinha: primeiro um arquivo que não confere, depois o certo
$nova = $args[1]
if ($nova) {
  $loja = "$env:TEMP\loja"; New-Item -ItemType Directory -Force $loja | Out-Null; Copy-Item $nova "$loja\windows.exe"
  function Anuncia($soma) { @{ tag_name = 'v99.0.0'; assets = @(@{ name = 'windows.exe'; browser_download_url = 'http://localhost:4799/windows.exe'; digest = "sha256:$soma" }) } | ConvertTo-Json -Depth 4 | Set-Content "$loja\versao.json" -Encoding utf8NoBOM }
  function Versao { (Get-Item $casa).VersionInfo.FileVersion }
  $era = Versao; $log = "$env:LOCALAPPDATA\PainelAgentes\painel.log"
  $web = Start-Process python -ArgumentList '-m', 'http.server', '4799', '--bind', '127.0.0.1', '--directory', $loja -PassThru
  $env:PAINEL_VERSOES = 'http://127.0.0.1:4799/versao.json'
  Get-Process 'Agentes do Claude' | Stop-Process -Force; Start-Sleep 2
  Anuncia ('0' * 64); Start-Process $casa -ArgumentList '--quieto'
  Confere 'recusa arquivo que não confere' ((Espera { Select-String -Quiet 'atualização: O arquivo baixado não confere' $log -Encoding utf8 } 70) -and (Versao) -eq $era)
  Get-Process 'Agentes do Claude' | Stop-Process -Force; Start-Sleep 2
  Anuncia (Get-FileHash $nova).Hash.ToLower(); Start-Process $casa -ArgumentList '--quieto'
  Confere 'troca pela versão nova' (Espera { (Versao) -like '99.0.0*' } 70)
  Confere 'a versão nova abre o painel' (Espera { (Get-Content "$env:LOCALAPPDATA\PainelAgentes\app\versao.txt") -like '99.0.0 *' -and (& $responde) })
  Confere 'só a versão nova aberta' (Espera { $p = @(Get-Process 'Agentes do Claude'); $p.Count -eq 1 -and $p[0].Path -eq $casa })
  Stop-Process $web.Id
}
Start-Process $casa -ArgumentList '--desinstalar' -Wait
Confere 'programa removido' (Espera { -not (Test-Path $casa) } 20)
Confere 'não abre mais com o Windows' (-not (Get-ItemProperty $run).'Agentes do Claude')
Confere 'histórico guardado' (Test-Path "$env:LOCALAPPDATA\PainelAgentes")
