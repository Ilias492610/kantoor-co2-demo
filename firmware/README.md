# Firmware voor de CO₂-meter

De ESP32-C6 leest de SCD40 via I²C en stuurt elke tien seconden een meting naar de REST-API zodra het toestel geldige rechten en verbinding heeft. Bij wifi-uitval bewaart de ESP32 de rechten maximaal tien minuten in RAM vanaf de laatste geldige config. Hij kan in die periode lokaal meten, maar bewaart geen wachtrij. Na herstel haalt hij verse rechten op en start hij een nieuwe meetcyclus. Na een herstart wacht het toestel op de klok en verse rechten. De firmware bewaakt de vervaltijd ook wanneer een netwerkverzoek blijft wachten.

## Bestanden

- [main.cpp](src/main.cpp) leest de sensor en beslist wanneer de meter mag meten of sturen.
- [meter_api.cpp](src/meter_api.cpp) verwerkt wifi en HTTPS.
- [rights_cache.h](include/rights_cache.h) bewaart de laatste toestemming. [serial_clock.cpp](src/serial_clock.cpp) verwerkt de tijd via USB.

## Aansluiten en instellen

1. Controleer eerst de opschriften en pinout van je breakout. De code gebruikt GPIO6 voor SDA en GPIO7 voor SCL. Verbind GND met GND en voed de breakout op 3,3 V als de documentatie van jouw module dat toelaat. Controleer dat de I²C-pull-ups ook naar 3,3 V gaan. Het I²C-adres van de SCD40 is 0x62.
2. Kopieer **include/secrets.example.h** naar **secrets.h** in de lokale instellingenmap hieronder. Vul je wifi, toestel-ID, de bijbehorende toestelsleutel en het HTTPS-adres van de API in. **https://co2.example.test** is een voorbeeld. Het echte adres moet vanaf het toestel bereikbaar zijn en overeenkomen met het servercertificaat.
3. Kopieer **include/tls_ca.example.h** naar **tls_ca.h** in diezelfde map. Vul `trustedCaPem` met het publieke CA-certificaat in PEM-formaat. Een C++ raw string werkt hiervoor. De private sleutel van de CA hoort op de laptop, buiten de firmware. Zonder een ingevuld certificaat en toestelgegevens wacht de firmware.
4. Bouw vanuit deze map met `pio run -e esp32dev`. Gebruik de USB-naar-UART-poort op het DevKitC-bord. Controleer bord en COM-poort voordat je op het fysieke toestel uploadt. Gebruik voor de seriële monitor 115200 baud en regeleinde LF of CRLF.
5. Stel na iedere herstart de UTC-klok in via de fysieke seriële monitor. Gebruik PowerShell om de regel voor de huidige tijd te maken, plak ze in de monitor en druk op Enter.

```powershell
"TIME $([DateTimeOffset]::UtcNow.ToUnixTimeSeconds())"
```

In de seriële uitvoer verschijnt eerst **UTC ingesteld** en na een succesvol HTTPS-verzoek ook de versie en status van de ontvangen toestelrechten.

## Bouwen met PlatformIO

Bewaar beide eigen headers buiten Git. Geef het pad van de lokale instellingenmap via de compileroptie -I in PLATFORMIO_BUILD_FLAGS mee. Zonder die map worden de voorbeeldheaders gebruikt. Bouw met pio run -e esp32dev en open na het uploaden de monitor met pio device monitor -b 115200.

## Controles

- Controleer bij de fysieke proef dat een echte meting in het dashboard verschijnt. Zet daarna de wifi uit vanaf verse rechten en volg de seriële uitvoer. Controleer dat de ESP32 tijdelijk lokaal meet en stopt bij het verstrijken van de rechten.
- Zet de wifi terug aan. Controleer dat de ESP32 eerst nieuwe rechten ophaalt en daarna alleen nieuwe metingen verstuurt. Herhaal met een uitgeschakeld toestel en een verkeerd certificaat. Hou hardwarebewijs apart van de softwaretests.

Bronnen voor aansluiting en bibliotheken. [Espressif DevKitC-1](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32c6/esp32-c6-devkitc-1/user_guide.html) · [Sensirion SCD4x](https://github.com/Sensirion/arduino-i2c-scd4x/tree/1.1.0) · [Arduino-platform voor ESP32-C6](https://github.com/pioarduino/platform-espressif32/releases/tag/55.03.36)
