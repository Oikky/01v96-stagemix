# 01V96 StageMix - usar SEM Wi-Fi: liga o "Hotspot movel" do Windows, inicia o servidor
# (so se ele ainda nao estiver rodando) e mostra a rede e o endereco pra abrir no celular.
# Chamado pelo "INICIAR SEM WIFI.bat". Argumentos extras (ex.: --simular, --midi 2) vao pro INICIAR.bat.
# A senha do hotspot fica so no Windows: este script le na hora e mostra na tela, nunca grava em arquivo.
# Nao mexe no firewall: so confere e avisa.

$pasta = $PSScriptRoot
$extra = @($args)
$porta = 8096
for ($i = 0; $i -lt $extra.Count - 1; $i++) { if ($extra[$i] -eq '--porta') { $porta = [int]$extra[$i + 1] } }

function Linha { Write-Host ('=' * 62) -ForegroundColor DarkGray }
function Ok($t)    { Write-Host "  OK   $t" -ForegroundColor Green }
function Info($t)  { Write-Host "       $t" }
function Aviso($t) { Write-Host "  !!   $t" -ForegroundColor Yellow }
function Erro($t)  { Write-Host "  XX   $t" -ForegroundColor Red }

# --- acesso as APIs do Windows (as mesmas que a tela de Configuracoes usa) ---
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Esperar($op, [Type]$tipo) {
    $task = $asTask.MakeGenericMethod($tipo).Invoke($null, @($op))
    $null = $task.Wait(30000)
    $task.Result
}
$null = [Windows.Devices.Radios.Radio, Windows.System.Devices, ContentType = WindowsRuntime]
$null = [Windows.Networking.Connectivity.NetworkInformation, Windows.Networking.Connectivity, ContentType = WindowsRuntime]
$null = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager, Windows.Networking.NetworkOperators, ContentType = WindowsRuntime]

Linha
Write-Host '  01V96 StageMix - SEM Wi-Fi (hotspot do notebook)'
Linha

function ServidorRodando {
    @(Get-CimInstance Win32_Process -Filter "name='python.exe'" -ErrorAction SilentlyContinue |
      Where-Object { $_.CommandLine -like '*servidor.py*' -and $_.CommandLine -notlike '*--listar*' }).Count -gt 0
}
function ServidorResponde {
    try { $null = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "http://127.0.0.1:$porta/versao"; $true } catch { $false }
}

# --- 0. versao nova do GitHub (so se tiver internet agora; antes do hotspot e do servidor) ---
# So anda pra frente (merge --ff-only): nunca apaga nada que alguem mexeu nesta pasta. O ATUALIZAR.bat continua valendo.
function Atualizar {
    $git = (Get-Command git -ErrorAction SilentlyContinue).Source
    if (-not $git) { $git = 'C:\Program Files\Git\cmd\git.exe' }
    if (-not (Test-Path $git)) { Aviso 'Git nao encontrado: nao da pra atualizar.'; return }
    $g = @('-C', $pasta)
    $versao = { & $git @g log -1 --format='%h  %s' }
    $net = New-Object System.Net.Sockets.TcpClient
    try { $temNet = $net.ConnectAsync('github.com', 443).Wait(4000) } catch { $temNet = $false } finally { $net.Close() }
    if (-not $temNet) { Aviso 'Sem internet: vou abrir com a versao que ja esta neste PC.'; Info (& $versao); return }
    $env:GIT_TERMINAL_PROMPT = '0'
    & $git @g -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=15 fetch -q origin 2>$null
    if ($LASTEXITCODE) { Aviso 'Nao consegui falar com o GitHub: vou abrir com a versao que ja esta neste PC.'; Info (& $versao); return }
    if ((& $git @g rev-parse HEAD) -eq (& $git @g rev-parse origin/main)) { Ok 'Ja esta na versao mais nova.'; Info (& $versao); return }
    $rodando = ServidorRodando
    if ($rodando) {   # celular usando agora: nao derruba no meio
        $uso = @(Get-NetTCPConnection -LocalPort $porta -State Established -ErrorAction SilentlyContinue)
        if ($uso.Count) { Aviso 'Tem versao nova, mas a pagina esta aberta em algum aparelho. Feche a pagina e abra de novo, ou use o ATUALIZAR.bat.'; return }
    }
    & $git @g merge --ff-only -q origin/main 2>$null | Out-Null
    if ($LASTEXITCODE) { Aviso 'Tem versao nova, mas nao consegui instalar daqui. Abra o ATUALIZAR.bat.'; Info (& $versao); return }
    Ok 'Versao nova instalada:'
    Info (& $versao)
    if ($rodando) {   # o servidor aberto ainda e o velho: fecha; o INICIAR AUTOMATICO liga de novo sozinho em 15 s
        Get-CimInstance Win32_Process -Filter "name='python.exe'" | Where-Object { $_.CommandLine -like '*servidor.py*' } |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -Confirm:$false }
        Info 'Reiniciando o servidor com a versao nova (ate 25 s)...'
        $t = 0
        while ($t -lt 25 -and -not (ServidorRodando)) { Start-Sleep -Seconds 1; $t++ }
    }
}
Write-Host ''
Write-Host '0) Atualizacao'
try { Atualizar } catch { Aviso "Nao consegui atualizar: $($_.Exception.Message)" }

# --- 1. botao do Wi-Fi ---
Write-Host ''
Write-Host '1) Botao do Wi-Fi'
$wifi = $null
try {
    $radios = Esperar ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
    $wifi = $radios | Where-Object { $_.Kind -eq 'WiFi' } | Select-Object -First 1
} catch { }
if (-not $wifi) {
    Aviso 'Nao achei a placa de Wi-Fi do notebook. Sem ela nao tem hotspot.'
} elseif ($wifi.State -ne 'On') {
    Erro  'O WI-FI ESTA DESLIGADO.'
    Erro  'LIGUE O WI-FI (o botao/icone do Wi-Fi), mesmo sem rede nenhuma.'
    Erro  'Sem ele o hotspot nao liga. Depois feche esta janela e abra de novo.'
} else {
    Ok 'Wi-Fi ligado.'
}

# --- 2. hotspot ---
Write-Host ''
Write-Host '2) Hotspot'
$tm = $null; $motivo = ''
$perfis = @()
$inet = [Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
if ($inet) { $perfis += $inet }
# sem internet: o Windows precisa de "alguma" conexao pra montar o hotspot; tenta as que conhece
$perfis += @([Windows.Networking.Connectivity.NetworkInformation]::GetConnectionProfiles())
foreach ($p in $perfis) {
    try { $tm = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($p); break }
    catch { $motivo = $_.Exception.InnerException.Message; if (-not $motivo) { $motivo = $_.Exception.Message } }
}
$hotspotOk = $false
if (-not $tm) {
    Erro 'NAO CONSEGUI LIGAR O HOTSPOT (o Windows nao deixou preparar o hotspot).'
    if ($motivo) { Info "Motivo do Windows: $motivo" }
} elseif ($tm.TetheringOperationalState -eq 'On') {
    Ok 'Hotspot ja estava ligado.'
    $hotspotOk = $true
} else {
    Info 'Ligando o hotspot...'
    try {
        $r = Esperar ($tm.StartTetheringAsync()) ([Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult])
        if ($r -and $r.Status -eq 'Success') {
            Ok 'Hotspot ligado.'
            $hotspotOk = $true
        } else {
            Erro 'NAO CONSEGUI LIGAR O HOTSPOT.'
            if ($r) { Info "Motivo do Windows: $($r.Status) $($r.AdditionalErrorMessage)" } else { Info 'O Windows nao respondeu em 30 s.' }
        }
    } catch {
        Erro 'NAO CONSEGUI LIGAR O HOTSPOT.'
        Info "Motivo do Windows: $($_.Exception.Message)"
    }
}
if (-not $hotspotOk) {
    Aviso 'Ligue na mao: Configuracoes > Rede e Internet > Hotspot movel > Ativado.'
    Aviso 'O servidor vai abrir mesmo assim, e o endereco abaixo vale depois que o hotspot ligar.'
}

# --- 3. servidor ---
Write-Host ''
Write-Host '3) Servidor'
if (ServidorRodando) {
    Ok 'O servidor ja esta rodando (nao abri outro).'
    if ($extra.Count) { Aviso "Ele continua do jeito que foi aberto; as opcoes '$($extra -join ' ')' nao valem pra ele." }
} else {
    $bat = Join-Path $pasta 'INICIAR.bat'
    $cmdArgs = '/c ""' + $bat + '" ' + ($extra -join ' ') + '"'
    Start-Process -FilePath $env:ComSpec -ArgumentList $cmdArgs -WorkingDirectory $pasta
    Info 'Abrindo o servidor numa janela propria (INICIAR.bat). Deixe aquela janela aberta.'
    $t = 0
    while ($t -lt 25 -and -not (ServidorResponde)) { Start-Sleep -Seconds 1; $t++ }
    if (ServidorResponde) { Ok 'Servidor respondendo.' }
    else { Aviso 'O servidor ainda nao respondeu. Olhe a janela dele (mesa ligada? cabo USB?).' }
}

# --- 4. firewall (so confere) ---
Write-Host ''
Write-Host '4) Firewall'
$py = Join-Path $pasta 'python\python.exe'
$regras = @(Get-NetFirewallApplicationFilter -Program $py -ErrorAction SilentlyContinue |
            Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object { $_.Direction -eq 'Inbound' -and $_.Enabled -eq 'True' })
$libera = @($regras | Where-Object { $_.Action -eq 'Allow' })
$bloqueia = @($regras | Where-Object { $_.Action -eq 'Block' })
if ($bloqueia.Count) {
    Aviso "Tem regra do firewall BLOQUEANDO o python desta pasta (redes: $(($bloqueia | ForEach-Object { $_.Profile }) -join ', '))."
}
if ($libera.Count) {
    Ok "Firewall libera o python desta pasta (redes: $(($libera | ForEach-Object { $_.Profile }) -join ', '))."
} else {
    Aviso 'Nao achei regra do firewall liberando o python desta pasta. Se o celular nao abrir a pagina:'
    Aviso 'Painel de Controle > Firewall do Windows > Permitir um aplicativo > marque o python'
    Aviso "desta pasta ($py) em Particular e Publica."
}

# --- 5. o que mostrar pro celular ---
$cfg = $null
if ($tm) { try { $cfg = $tm.GetCurrentAccessPointConfiguration() } catch { } }
$ip = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
       Where-Object { $_.IPAddress -like '192.168.137.*' } | Select-Object -First 1).IPAddress
if (-not $ip) { $ip = '192.168.137.1' }

Write-Host ''
Linha
Write-Host '  NO CELULAR / TABLET:' -ForegroundColor Cyan
if ($cfg) {
    Write-Host "  1. Conecte no Wi-Fi:  $($cfg.Ssid)" -ForegroundColor Cyan
    Write-Host "     Senha:             $($cfg.Passphrase)" -ForegroundColor Cyan
} else {
    Write-Host '  1. Conecte no Wi-Fi do hotspot (nome e senha em Configuracoes > Hotspot movel)' -ForegroundColor Cyan
}
Write-Host "  2. Abra:  http://$($ip):$porta" -ForegroundColor Cyan
Linha
Info 'O celular fica sem internet enquanto estiver neste hotspot (normal).'
Info 'Se o Windows desligar o hotspot sozinho quando ninguem esta conectado:'
Info 'Configuracoes > Hotspot movel > desligue a "Economia de energia".'
