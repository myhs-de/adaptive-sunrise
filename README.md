# Adaptive Sunrise

Home-Assistant-Integration für einen natürlichen Sonnenaufgang und Sonnenuntergang mit deinen Leuchten. Farben und Helligkeit folgen dem Sonnenstand, auch bei grauem Himmel so, wie an einem klaren Morgen.

## Funktionen

- **Startmodus Sonnenaufgang**
  - **Sonnenstand:** folgt der realen Sonne ab der bürgerlichen Dämmerung
  - **Mobilgerät:** volle Helligkeit zur Weckzeit vom Smartphone (z. B. iPhone per Kurzbefehl), ohne Weckzeit wie Sonnenstand
  - **Feste Weckzeit:** täglich volle Helligkeit zur eingestellten Weckzeit
- **Wecker wie der echte Morgen:** Sonnenhöhe, Farben und Helligkeit folgen dem echten Sonnenaufgang des Tages, gestaucht auf die Vorlaufzeit
- **Lichtmodus** je Ablauf: **Adaptiv** (Farbe und Helligkeit je Leuchte) oder **Eigene Szene** (Hue-Szene wird gedimmt), umschaltbar auch mitten im Ablauf
- **Farbverlauf im Raum** bei mehreren Leuchten, vom Fenster in den Raum
- **Sonnenuntergang** (optional): mit der realen Sonne oder ab fester Startzeit, mit Mindesthelligkeit und optionalem Ausschalten
- **Neue Weckzeit gilt sofort**, auch während eines laufenden Aufgangs
- **Manuell übersteuert:** von Hand verstellte Leuchten bleiben unverändert; aus- und wieder einschalten übernimmt sie wieder
- **Übergabe an Adaptive Lighting** (optional): nahtloser Übergang auf dessen aktuelle Farbtemperatur und Helligkeit
- **Freigabe-Entität** (optional), z. B. `binary_sensor.workday_sensor`
- Kein Dauertakt: kleine Schritte nur während eines Ablaufs

## Entitäten

| Entität | Zweck |
|---|---|
| Automatik Sonnenaufgang / Sonnenuntergang | Ein- und ausschalten |
| Startmodus | Sonnenstand · Mobilgerät · Feste Weckzeit |
| Weckzeit | Feste Weckzeit |
| Lichtmodus Sonnenaufgang / Sonnenuntergang | Adaptiv · Eigene Szene |
| Nächste Weckzeit · Volle Helligkeit | Sensoren |
| Start Sonnenaufgang · Fortschritt · Ereignisse | Diagnose |

## Installation über HACS

1. HACS → ⋮ → **Benutzerdefinierte Repositories**
2. Repository: `https://github.com/myhs-de/adaptive-sunrise`, Typ: **Integration**
3. **Adaptive Sunrise** herunterladen und Home Assistant neu starten.
4. Einstellungen → Geräte & Dienste → Integration hinzufügen → **Adaptive Sunrise**.

Neue Versionen bietet HACS danach automatisch an.

## Installation von Hand

`custom_components/adaptive_sunrise` nach `/config/custom_components/` kopieren, neu starten, dann Schritt 4.

## Weckzeit vom iPhone

Der Kurzbefehl liest die aktiven Wecker und schreibt die nächste Weckzeit in einen Helfer (`input_datetime` mit Datum und Uhrzeit). Diesen Helfer unter **Konfigurieren → Sonnenaufgang → Weckzeit-Entität** eintragen und den Startmodus **Mobilgerät** wählen. Ohne aktiven Wecker setzt der Kurzbefehl den 01.01.2000, dann gilt der Sonnenstand.

Optional übernimmt die Aktion `adaptive_sunrise.set_iphone_alarms` das Auswerten: je Wecker `Stunde:Minute|Wochentage`, mehrere mit `;` getrennt.

## Hinweise

- Einzelne Leuchten wählen, keine Gruppen und keine Hue-Räume oder -Zonen.
- Eigenes Icon ab Home Assistant 2026.3.
