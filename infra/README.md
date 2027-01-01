# Installatie van de CO₂-demo

## Installeren op een andere laptop

Voer dit uit vanuit de hoofdmap van deze repo met Python 3.12 of hoger. Gebruik de lokale Caddy-instructies voor browser- en apparaat-HTTPS.

```powershell
$demo = Join-Path $env:LOCALAPPDATA 'KantoorCO2Demo'
New-Item -ItemType Directory -Force -Path (Join-Path $demo 'data') | Out-Null
$env:DATABASE_PATH = Join-Path $demo 'data/app.sqlite'
$env:APP_ORIGIN = 'https://localhost'
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m app.bootstrap admin admin@example.test
.\.venv\Scripts\python.exe -m app.bootstrap device Werkplek admin@example.test --generate-key-file "$env:LOCALAPPDATA/KantoorCO2Demo/werkplek.key"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

De bootstrap vraagt je wachtwoord zonder het weer te geven. Bewaar de apparaatsleutel buiten de repo en geef ieder toestel een aparte sleutel. De database staat standaard in een lokale datamap. De app leest de omgeving van het proces. Het voorbeeldbestand bevat alleen instellingen.

## Lokaal opstarten met Caddy

Start FastAPI volgens de [installatie hierboven](#installeren-op-een-andere-laptop) met `APP_ORIGIN=https://localhost`. Voer daarna in een tweede PowerShell-terminal vanuit de hoofdmap van het project uit, zodra Caddy beschikbaar is.

```powershell
$env:XDG_DATA_HOME = Join-Path $env:LOCALAPPDATA 'KantoorCO2Demo/caddy-data'
caddy validate --config infra/Caddyfile --adapter caddyfile
caddy run --config infra/Caddyfile --adapter caddyfile
```

Open `https://localhost` zodra de browser het publieke certificaat van deze Caddy-instantie vertrouwt. Laat de certificaatcontrole ingeschakeld. Het rootcertificaat staat bij deze configuratie in `%LOCALAPPDATA%\KantoorCO2Demo\caddy-data\caddy\pki\authorities\local\root.crt`. Bewaar de private sleutels van de CA in de Caddy-map buiten Git. Stop Caddy in de terminal met Ctrl+C.

## Demonstreren met de simulator

Maak via de [opstartinstructies](#installeren-op-een-andere-laptop) een apart toestel voor de simulator. Zet `SIMULATION_ENABLED=true` en `SIMULATION_DEVICE_ID` op de UUID van dat toestel vóór je FastAPI start.

```powershell
$rootCert = Join-Path $env:LOCALAPPDATA 'KantoorCO2Demo/caddy-data/caddy/pki/authorities/local/root.crt'
$demoKey = Join-Path $env:LOCALAPPDATA 'KantoorCO2Demo/simulator.key'
python tools/simulator.py --device-id '<UUID van het simulatietoestel>' --ca-file $rootCert --key-file $demoKey
```

De simulator controleert eerst of de sleutel bij het opgegeven toestel hoort en of dat toestel actief is. Hij verspreidt vervolgens vijf metingen over veertig seconden. Zo zie je bij een grens van 1.000 ppm eerst lage waarden, daarna de waarschuwing en dan weer lagere waarden. Het dashboard toont deze gegevens als simulatie. Gebruik `--count` en `--interval` voor een kortere reeks. Je kunt `--key-file` weglaten om je sleutel veilig via de terminal in te geven.

## Op het lokale netwerk

Kies een naam die het toestel op het lokale netwerk kan vinden. `co2.example.test` is een voorbeeld. Stel `CO2_HOST` in op de gekozen naam en `CO2_BIND_ADDR` op het LAN-adres van de laptop. Herstart FastAPI met `APP_ORIGIN` gelijk aan het nieuwe HTTPS-adres. Gebruik hetzelfde adres in de firmware en geef het publieke CA-certificaat mee. Bij een IP-adres moet het certificaat datzelfde IP-adres bevatten.

De standaardconfiguratie luistert alleen op loopback. Spreek de LAN-toegang en het vertrouwen van de lokale CA af voordat je de configuratie wijzigt.

### Windows met rechtstreeks HTTPS

Als alternatief voor Caddy kun je na de bootstrap infra/Start-LokaleDemo.ps1 gebruiken. Plaats root.crt, server-<IP>.crt en server-<IP>.key in de submap LocalHttps van KantoorCO2Demo onder LOCALAPPDATA. Geef met -ServerAddress het lokale IPv4-adres op dat in het certificaat staat. Controleer de seriële poort en kies die met -SerialPort. Sluit eerst de seriële monitor. Met -OpenDashboard opent de browser de demo op poort 8443.
