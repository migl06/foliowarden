# Handy mit dem PC abgleichen

## Einmalig einrichten

1. **App am PC neu starten:** alle FolioWarden-Tabs schließen, eine halbe Minute warten, neu öffnen.
2. **Neue Handy-App installieren** (deine Daten auf dem Handy bleiben):
   die APK [selbst bauen](docs/entwicklung.md#android-app-bauen), per USB-Kabel aufs Handy kopieren und dort antippen.
3. **Koppeln:**
   - PC: **Sync → Handy koppeln**. Ein QR-Code erscheint.
   - Handy: **Mehr → Sync → QR-Code scannen**.
   - PC: **Koppeln** klicken (innerhalb von 90 Sekunden).

## Danach

Das Handy gleicht sich von selbst ab, solange FolioWarden am PC läuft: beim Öffnen der App, beim Zurückkehren in die App
(höchstens alle 5 Minuten) und im Hintergrund etwa alle 15 Minuten (Android bestimmt den genauen Zeitpunkt). Kein Code,
keine PIN, keine IP-Adresse. Unter **Mehr → Sync** steht „Stand von …“; **Jetzt abgleichen** geht weiterhin von Hand.

- **Automatisch abgleichen** (Handy, Standard an): ausschalten, wenn nur von Hand abgeglichen werden soll.
- **Im Hintergrund weiterlaufen** (PC unter Sync, Standard aus): FolioWarden beendet sich nicht mehr mit dem letzten Tab,
  solange ein Handy gekoppelt ist. Nach einem Neustart des PCs muss FolioWarden wieder gestartet sein.
- Die Daten werden nur übertragen, wenn sich am PC etwas geändert hat (Broker-Abruf, Umsätze, Watchlisten, Alarme,
  Benachrichtigungen, Simulationsrunde). Kurse holt das Handy selbst.
- Hast du am Handy selbst vom Broker abgerufen oder ein PDF gelesen und der PC ist älter oder kennt eine dieser Buchungen
  nicht, behält das Handy sein Depot.
  **Jetzt abgleichen** nimmt dann den Stand vom PC.

## Gut zu wissen

- **Sicherheit:** Die Übertragung ist Ende-zu-Ende verschlüsselt. Nur gekoppelte Handys bekommen Daten.
- **Keine Portfreigabe** in Router oder Firewall nötig.
- **Internet:** Zum Verbinden hilft ein öffentlicher Server von iroh (Relay). Er kann nichts mitlesen, sieht aber,
  dass und wann sich deine Geräte verbinden. Im WLAN laufen die Daten normalerweise direkt, unterwegs auch über das Relay.
- **Handy verloren oder verkauft:** am PC unter **Sync** beim Gerät auf **Entfernen**.
- **Nicht den QR-Code weitergeben** oder abfotografieren lassen, solange er gültig ist (10 Minuten).

## Wenn es nicht klappt

| Problem | Lösung |
| --- | --- |
| „PC nicht erreichbar“ | Läuft FolioWarden am PC? Haben beide Internet? Ein VPN testweise ausschalten. |
| Stand bleibt alt | Am PC „Im Hintergrund weiterlaufen“ einschalten. Am Handy die Akku-Beschränkung für FolioWarden aufheben. |
| „Dieses Handy ist nicht gekoppelt“ | Am Handy **Neu koppeln**. |
| „Die Daten auf diesem Handy lassen sich nicht öffnen“ | Handy neu starten. Hilft das nicht: **Neu anfangen**, dann neu koppeln. |
| Passwort der Handy-App vergessen | **Passwort vergessen?** löscht alle Daten der App auf dem Handy. Danach neu koppeln. |
| „Das ist kein Kopplungs-Code“ | PC oder Handy-App ist noch alt: Schritt 1 und 2 wiederholen. |

## Schutz der Daten

Am Handy sind die Daten der App verschlüsselt, der Schlüssel dafür liegt geschützt im Android Keystore. Am PC sind neue
Datenordner verschlüsselt, vorhandene erst nach `./depotlive.sh encrypt`. Mehr dazu: [docs/daten.md](docs/daten.md#verschlüsselung).

Ein Passwort für die Handy-App ist freiwillig („Einstellungen → Sicherheit“). Es gilt nur auf dem Handy und wird nicht abgeglichen.
