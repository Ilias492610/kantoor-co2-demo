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
