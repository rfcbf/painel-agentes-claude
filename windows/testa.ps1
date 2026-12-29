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
Start-Process $casa -ArgumentList '--desinstalar' -Wait
Confere 'programa removido' (Espera { -not (Test-Path $casa) } 20)
Confere 'não abre mais com o Windows' (-not (Get-ItemProperty $run).'Agentes do Claude')
Confere 'histórico guardado' (Test-Path "$env:LOCALAPPDATA\PainelAgentes")
