[CmdletBinding()]
param(
    [ValidatePattern('^\d{1,3}(\.\d{1,3}){3}$')]
    [string]$ServerAddress,
    [ValidatePattern('^COM[1-9]\d*$')]
    [string]$SerialPort = 'COM3',
    [switch]$OpenDashboard
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$local = Join-Path $env:LOCALAPPDATA 'KantoorCO2Demo'
$https = Join-Path $local 'LocalHttps'
$python = Join-Path $root '.venv/Scripts/python.exe'

if (-not $ServerAddress) {
    $addresses = @(Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred | Where-Object {
        (Test-Path -LiteralPath (Join-Path $https "server-$($_.IPAddress).crt")) -and
        (Test-Path -LiteralPath (Join-Path $https "server-$($_.IPAddress).key"))
    } | Select-Object -ExpandProperty IPAddress -Unique)

    if ($addresses.Count -ne 1) {
        throw 'Kies een lokaal wifi-adres met een geldig projectcertificaat. Zie infra/README.md.'
    }
    $ServerAddress = $addresses[0]
}

$certificate = Join-Path $https "server-$ServerAddress.crt"
$key = Join-Path $https "server-$ServerAddress.key"
$origin = "https://$($ServerAddress):8443"

foreach ($path in @($python, $certificate, $key)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw 'De lokale Python- en HTTPS-instellingen ontbreken. Zie infra/README.md.'
    }
}
if (-not (Get-NetIPAddress -IPAddress $ServerAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue)) {
    throw 'Dit wifi-adres is niet beschikbaar. Controleer het netwerk en het certificaat.'
}

$listeners = @(Get-NetTCPConnection -LocalPort 8443 -State Listen -ErrorAction SilentlyContinue)
if (-not $listeners) {
    $oldPythonPath = $env:PYTHONPATH
    $oldOrigin = $env:APP_ORIGIN
    $oldDatabase = $env:DATABASE_PATH
    try {
        $env:DATABASE_PATH = Join-Path $local "data/app.sqlite"
        $env:PYTHONPATH = Join-Path $root 'backend'
        $env:APP_ORIGIN = $origin
        $arguments = '-m uvicorn app.main:app --app-dir backend --host {0} --port 8443 --ssl-keyfile "{1}" --ssl-certfile "{2}"' -f $ServerAddress, $key, $certificate
        Start-Process -FilePath $python -ArgumentList $arguments -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $https 'api.out.log') -RedirectStandardError (Join-Path $https 'api.err.log')
    } finally {
        $env:PYTHONPATH = $oldPythonPath
        $env:APP_ORIGIN = $oldOrigin
        $env:DATABASE_PATH = $oldDatabase
    }
} elseif (-not ($listeners.LocalAddress -contains $ServerAddress)) {
    throw 'Poort 8443 is al in gebruik op een ander adres.'
}

$rootCertificate = Join-Path $https 'root.crt'
$online = $false
foreach ($attempt in 1..8) {
    $status = & curl.exe --noproxy '*' --cacert $rootCertificate --ssl-revoke-best-effort --max-time 2 --silent --output NUL --write-out '%{http_code}' "$origin/login"
    if ($LASTEXITCODE -eq 0 -and $status -eq '200') {
        $online = $true
        break
    }
    Start-Sleep -Seconds 1
}
if (-not $online) { throw 'De HTTPS-inlogpagina is niet bereikbaar. Controleer api.err.log.' }
Write-Host "Dashboard beschikbaar op $origin/dashboard"

if ([IO.Ports.SerialPort]::GetPortNames() -contains $SerialPort) {
    $uart = [IO.Ports.SerialPort]::new($SerialPort, 115200)
    $uart.ReadTimeout = 800
    $clockSet = $false
    try {
        $uart.Open()
        $uart.WriteLine('TIME ' + [DateTimeOffset]::UtcNow.ToUnixTimeSeconds())
        $timer = [Diagnostics.Stopwatch]::StartNew()
        while ($timer.Elapsed.TotalSeconds -lt 4) {
            try {
                if ($uart.ReadLine().Trim() -eq 'UTC ingesteld') {
                    $clockSet = $true
                    break
                }
            } catch [TimeoutException] {}
        }
    } finally {
        $uart.Dispose()
    }
    if ($clockSet) { Write-Host "Klok ingesteld via $SerialPort." }
    else { Write-Warning "Geen klokbevestiging op $SerialPort." }
} else {
    Write-Warning "Sluit de ESP32 aan of controleer de COM-poort. Het dashboard is al beschikbaar."
}

if ($OpenDashboard) { Start-Process "$origin/dashboard" }
