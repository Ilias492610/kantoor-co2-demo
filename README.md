# CO₂-meter voor de kantoorkamer

Volg CO₂ en temperatuur op het dashboard. Een ESP32-C6 leest de SCD40 uit en verstuurt metingen via HTTPS. Voor een demo zonder hardware is er een simulator.

1. Maak de Python-omgeving, beheerder en meter aan volgens de [installatiegids](infra/README.md).
2. Kies een simulatietoestel of volg de [bedrading en firmwarebouw](firmware/README.md).
3. Start de API en HTTPS volgens de gids. Open bij lokaal gebruik https://localhost en meld je aan. Controleer het tijdstip en de ingestelde CO₂-grens.

Zie [projectdocumentatie](docs/PROJECTDOCUMENTATIE.md) voor de architectuur, rollen, API en werking zonder wifi. Houd alle sleutels en lokale gegevens buiten Git.
