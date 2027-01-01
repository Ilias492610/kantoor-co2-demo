# CO₂-meter voor de kantoorkamer

## Systeemontwerp

**SCD40 → I²C → ESP32-C6 → wifi en HTTPS → FastAPI ↔ SQLite**

**Browser ↔ HTTPS ↔ FastAPI ↔ SQLite**

| Onderdeel | Wat het doet |
| --- | --- |
| SCD40 | Meet CO₂ in ppm en temperatuur in °C. De ESP32 leest de sensor op I²C-adres 0x62. |
| ESP32-C6 | Haalt zijn rechten op, leest de sensor en stuurt een meting om de tien seconden als de meter actief en online is. |
| FastAPI | Controleert de toestelsleutel, de invoer en de rechten. Berekent de waarschuwing en verwerkt wijzigingen aan instellingen. |
| SQLite | Bewaart accounts, sessies, meters, instellingen, metingen en loggegevens. |
| Dashboard | Haalt ongeveer om de vijf seconden gegevens op wanneer de tab zichtbaar is. Toont waarden, status, historiek en instellingen. |

### Van meting tot dashboard

Na een herstart krijgt de ESP32 via USB de huidige UTC-tijd. Daarna kan het toestel het HTTPS-certificaat controleren. Het vraagt zijn rechten op met de eigen apparaatsleutel. Pas met geldige rechten start de sensor. De backend bewaart geldige metingen en registreert sensorfouten apart. Het toestel stuurt een opstart-ID en een volgnummer mee. Zo kan de backend een herhaalde aanvraag herkennen.

De backend toont een waarschuwing als een actuele meting boven de ingestelde grens ligt. De startgrens is 1.000 ppm en het instelbereik loopt van 400 tot 2.000 ppm. Na dertig seconden zonder geldige meting toont het dashboard de laatste waarde als verouderd. Een gewone gebruiker ziet alleen de toegewezen meters. De beheerder kan meters beheren, toewijzen en uitschakelen.

## Technische keuzes

| Keuze | Reden en alternatief |
| --- | --- |
| ESP32-C6 met SCD40 | De ESP32 heeft wifi aan boord en ondersteunt I²C. De SCD40 meet CO₂ rechtstreeks. Een BME280 meet temperatuur, vochtigheid en druk en kan de CO₂-vraag dus niet beantwoorden. Een bord zonder ingebouwde wifi zou een extra module vragen. |
| Arduino C++ met PlatformIO | De code gebruikt de Sensirion-bibliotheek en een vaste bouwomgeving. ESP-IDF geeft meer controle maar vraagt bij dit prototype meer opzet en code. |
| FastAPI met Jinja en gewone JavaScript | FastAPI valideert aanvragen en maakt een OpenAPI-schema. Jinja en beperkte JavaScript houden de webcomponent in hetzelfde project. Flask zou meer validatie en API-documentatie apart vragen. |
| REST en polling | Om de vijf seconden ophalen is voldoende voor het dashboard. WebSockets vragen een open verbinding en extra herstelgedrag waar deze opstelling weinig aan heeft. |
| SQLite | Eén lokale backend en één meter passen in een eenvoudige databank zonder apart serverproces. Bij meerdere backendservers kan PostgreSQL beter passen. |
| HTTPS en eigen toestelsleutel | HTTPS beschermt het verkeer. De API herkent elke meter via een aparte sleutel. Webgebruikers werken met een eigen account, Argon2id, sessiecookies en CSRF-controle. |

De API bewaart een hash van de toestelsleutel. Wifi-instellingen, sleutels en de databank staan lokaal buiten Git en OneDrive. De auditlog bevat de gebeurtenis, het tijdstip, een aanvraag-ID en beperkte details. Voorbeelden zijn een login, een aangepaste grens, een geaccepteerde meting en een sensorfout.

### Datamodel

| Tabel | Belangrijkste velden en relatie |
| --- | --- |
| users | Account, rol, wachtwoordhash en actiefstatus. Een gebruiker kan meerdere meters en sessies hebben. |
| sessions | Sessiehash, vervaltijd en CSRF-hash. Vóór login is er een tijdelijke sessie zonder gebruiker. |
| devices | Toestel-ID, eigenaar, naam, sleutelhash en actiefstatus. |
| configurations | Eén configuratie per meter, met versie en CO₂-grens. |
| measurements | Toestel-ID, opstart-ID, volgnummer, meet- en ontvangsttijd, temperatuur, CO₂ en aanduiding echt of simulatie. |
| audit_events | Actie, actor, tijdstip, aanvraag-ID en details. Een gebeurtenis kan bij een meter horen. |

## API en foutafhandeling

Alle JSON-routes staan onder /api/v1. Het volledige schema is op de draaiende API beschikbaar onder /docs. Wijzigingen via het dashboard vereisen een sessie, het CSRF-token en dezelfde HTTPS-origin. De meter gebruikt de Authorization-header met ApiKey en zijn eigen geheime sleutel.

| Methode en route | Toegang en resultaat |
| --- | --- |
| POST /auth/login | Tijdelijke sessie + CSRF. E-mail en wachtwoord. Geeft een account en een ingelogde sessie terug. |
| POST /auth/logout | Sessie + CSRF. Lege JSON-body. Beëindigt de sessie en geeft 204. |
| GET /device/config | Toestelsleutel. Geeft ID, versie, actiefstatus, meetinterval en geldigheidsduur terug. |
| POST /device/measurements | Sleutel van actieve meter. Meetgegevens of sensorfout. Nieuwe meting geeft 201. |
| GET /devices | Sessie. Geeft de meters en hun actuele status terug, volgens rol en eigenaar. |
| GET /devices/{id}/measurements | Eigenaar of beheerder. Optioneel from, to, limit en before_id. Geeft metingen in pagina’s terug. |
| PATCH /devices/{id}/config | Eigenaar of beheerder + CSRF. Vereist version en co2_limit_ppm. Geeft nieuwe versie en grens terug. |
| PATCH /admin/devices/{id} | Beheerder + CSRF. Wijzigt name, owner_id of enabled. Geeft de bijgewerkte meter terug. |
| GET /admin/users | Beheerder. Haalt actieve gebruikers op. |
| POST /admin/users | Beheerder + CSRF. Vereist email, password en role. Geeft het nieuwe account terug met 201. |

Een geslaagde configuratie bevat bijvoorbeeld enabled=true, sample_interval_seconds=10 en rights_ttl_seconds=600. Voor een grenswijziging kan de browser {"version":4,"co2_limit_ppm":1000} sturen. De versie beschermt tegen twee wijzigingen op dezelfde oude versie.

Bij een ontbrekende sessie of verkeerde sleutel volgt 401. Onvoldoende rechten of een ongeldige CSRF-aanvraag geven 403. Een meter buiten de eigendom van een gebruiker geeft 404. Bij een verouderde versie of conflicterend volgnummer volgt 409. Ongeldige invoer geeft 422. Een aanvraag-ID helpt om een fout in de log terug te vinden.

## Demo

Volg de [installatie](../infra/README.md). Meld je aan en selecteer de meter. Vergelijk waarde en tijdstip, wijzig als eigenaar de grens en controleer de waarschuwing bij een nieuwe meting boven die grens. Gebruik een apart simulatietoestel om dit zonder sensor te demonstreren.

### Tijdelijk offline

Bij wifi-uitval blijft de meter lokaal meten zolang de laatst ontvangen toestemming nog geldig is. Die toestemming zit in RAM en vervalt na maximaal 600 seconden vanaf het laatste geslaagde antwoord. De meter houdt geen wachtrij van offline metingen bij. Na herstel vraagt hij eerst opnieuw toestemming en start hij een nieuwe meetcyclus. Na een stroomonderbreking moet hij opnieuw tijd en rechten krijgen. Een wijziging in de backend kan een meter tijdens wifi-uitval pas bereiken wanneer de verbinding terugkomt.

## Eindcontroles

Geteste codeversie f31b608. Alleen dit verslag verandert na de controles.

- De Python-tests controleren de backend en de HTTP-routes. De JavaScript-tests controleren de dashboardstatus. De browserproef gebruikt een tijdelijke database op loopback.
- De simulator verstuurde een gesimuleerde meting via lokaal HTTPS met certificaatcontrole. De native C++-tests controleren de geldigheidsduur van de rechten. De firmware bouwde voor ESP32-C6 met voorbeeldinstellingen.
- De Windows-startcode is op syntaxis gecontroleerd. De Caddy-configuratie is alleen nagelezen. De fysieke sensorproef vond plaats op een eerdere privéopstelling. Upload, bedrading, USB-klok en werkelijk wifi-verlies zijn voor deze versie niet opnieuw getest.
