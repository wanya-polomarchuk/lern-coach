# Lern-Coach: Anleitung

[← Back to the README](../README.md)

Läuft auf deinem Mac, kostenlos, mit einem lokalen Modell über Ollama.
Alle Befehle startest du in diesem Ordner: `cd ~/Documents/Carrier_Coach`

## Die App

`~/Applications/Coach.app` (oder `./coach app`): Heute, Stochastik, Programmieren mit LeetCode,
Eintragen, Fortschritt. Sie läuft im Hintergrund weiter (Dock und **∑** in der Menüleiste) und holt sich nach
vorn, wenn du aus der Schule kommst (Schulschluss aus Untis + `heimweg_min`), an freien Tagen um
`start_frei`. Die Zeiten sind Berliner Zeit. ⌘Q schließt nur das Fenster; ganz beenden über ∑.
Sie braucht keine KI. LeetCode liest der Coach nicht aus: Du sagst ihm, wie es lief.

**Sperrbildschirm statt Fenster?** Das ist die Bildschirmzeit: dort wie bei anderen Programmen für
heute erlauben. Dauerhaft: *Systemeinstellungen → Bildschirmzeit → Immer erlaubt → Coach*
(bei verwalteter Bildschirmzeit muss die verwaltende Person das freigeben).

## Einmal einrichten

### 1. Google Kalender (ca. 10 Minuten)

1. [console.cloud.google.com](https://console.cloud.google.com): neues Projekt „Coach“.
2. *APIs & Dienste → Bibliothek*: **Google Calendar API** aktivieren.
3. *Google Auth Platform*: App-Name „Coach“, deine Mail, Zielgruppe **Extern**.
4. *Zielgruppe*: **App veröffentlichen** (sonst läuft die Anmeldung alle 7 Tage ab).
5. *Clients*: Typ **Desktop-App**, **JSON herunterladen** (bleibt in Downloads).
6. `./coach setup google`. Bei der Warnung „nicht überprüft“: *Erweitert → Weiter*.

Der Coach darf alle Termine lesen, aber nur in seinen eigenen Kalender „Coach“ schreiben.

### 2. Untis

WebUntis im Browser: *Profil → Freigaben → Anzeigen*. Dann in einem **eigenen Terminal-Fenster**
(nicht in einem KI-Chat) `./coach setup untis`. Der Schlüssel landet im macOS-Schlüsselbund.

### 3. Automatik und Kontrolle

    ./coach setup pruefen       # alles grün?
    ./coach setup automatik     # baut die App, startet sie beim Anmelden (aus: ... automatik aus)

Die App plant um 06:30, 13:00 und 21:30 selbst neu. macOS fragt einmal, ob „Coach“ auf den
Ordner „Dokumente“ zugreifen darf: erlauben. Dafür wird Xcode (oder `xcode-select --install`)
gebraucht. Ohne geht `./coach web` im Browser, dann aber ohne selbstständiges Öffnen.

### 4. iPhone

Google-Kalender-App installieren, mit demselben Konto anmelden, Kalender „Coach“ einblenden.

## Jeden Tag

| Befehl | Wofür |
|---|---|
| `./coach` | Was steht an, was kommt als Nächstes |
| `./coach test` | **Zuerst:** Einstufung Stochastik (12 Aufgaben) |
| `./coach ueben` | Stochastik-Training (auch `./coach ueben binomial`) |
| `./coach sim` / `sim check` | Die letzte Aufgabe selbst in Python nachsimulieren |
| `./coach python` / `python check` | Programmieraufgabe holen, lösen, testen |
| `./coach python review` | KI-Feedback zu deinem Code |
| `./coach morgen` | Auf den nächsten Schultag vorbereiten |
| `./coach notiz Mathe "Hypothesentests angefangen"` | Festhalten, was dran war (auch `--foto bild.heic`) |
| `./coach hausaufgabe Deutsch "S. 12" --bis fr` | Hausaufgabe eintragen (falls nicht in Untis) |
| `./coach klausur Informatik 15.01. Automaten` | Klausur eintragen |
| `./coach erledigt 3` / `fertig abi 45` | Abhaken / Lernzeit von Hand eintragen |
| `./coach plan` | Sofort neu planen |
| `./coach chat` | Mit dem Coach reden |
| `./coach stand` | Fortschritt |

Die Vorbereitung auf den Unterricht ist nur so gut wie deine Notizen: Untis kennt meist nur das Fach.

## Anpassen

    ./coach einstellung                      # alles anzeigen
    ./coach einstellung heimweg_min 45
    ./coach einstellung feierabend 20:30
    ./coach einstellung leichter_tag samstag
    ./coach einstellung minuten_python 60
    ./coach einstellung app_automatisch nein # nicht mehr von selbst nach vorn holen
    ./coach einstellung editor Cursor        # womit Aufgaben geöffnet werden

## Mac mini als Modell-Server (über Tailscale)

Noch nicht getestet. Auf dem **Mac mini** (Tailscale und Ollama installiert):

    ollama pull gemma4:26b
    tailscale serve --bg --tcp 11434 tcp://localhost:11434
    tailscale ip -4            # zeigt die Adresse 100.x.y.z

Fehlt der Befehl `tailscale`, liegt er unter `/Applications/Tailscale.app/Contents/MacOS/Tailscale`.
Auf dem **MacBook**:

    ./coach einstellung ollama_url http://100.x.y.z:11434
    ./coach einstellung modell gemma4:26b
    ./coach setup pruefen

So ist Ollama nur für deine eigenen Tailscale-Geräte erreichbar, nicht für das WLAN. Der Mac mini
darf dafür nicht schlafen. Zurück auf lokal: `ollama_url http://127.0.0.1:11434` und `modell gemma4:12b`.

## Später: Claude statt lokalem Modell

Mit deinem eigenen Claude-Code-Konto:

    ./coach einstellung ki claude     # zurück: ... ki ollama

Oder einfach `claude` in diesem Ordner starten; die Regeln stehen in `CLAUDE.md`.
Lernstand, Plan und Aufgaben bleiben dieselben. Claude läuft nicht lokal: Was du dem Coach dort
schreibst, geht an Anthropic.

## Grenzen

- Die Untis-Anbindung nutzt die Schnittstelle der App Untis Mobile. Sie ist nicht offiziell
  dokumentiert und kann sich ändern. Frag im Zweifel, ob deine Schule das erlaubt.
- `./coach chat` ist auf dem MacBook der schwächste Teil: meist 10 bis 30 Sekunden pro Antwort,
  manchmal über eine Minute, und nicht jeder Satz wird gespeichert. Das Modell belegt viel Speicher,
  also vorher große Programme schließen. Zum Eintragen sind `notiz`, `hausaufgabe` und `klausur`
  sofort und sicher.
- Lokale Modelle irren sich. Deshalb rechnet und bewertet die KI nie selbst: Lösungen und Tests
  stehen im Code. Glaub ihr auch nicht „ist gespeichert“, wenn keine Zeile wie
  `[hausaufgabe_eintragen: ...]` erschienen ist.
- Ferien und Abi-Termin sind voreingestellt (Stand Dezember 2026). Gleiche den Abi-Termin mit dem
  offiziellen Plan ab: `./coach einstellung abi_mathe 2027-05-05`
- Deine Daten liegen in `data/` und deine Lösungen in `uebungen/`. Protokoll der App:
  `~/Library/Logs/lern-coach.log`.

## Für Entwickler

    python3 -m unittest discover -s tests -t .
