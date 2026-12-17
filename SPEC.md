# SM5K SPE Tuner — Komplett programspecifikation
*Används för att återskapa programmet från grunden.*

---

## ⚠ VIKTIGA FALLGROPAR — läs innan du ändrar något

### AMP ON/OFF
- Styrs via **DTR** (porten öppen/stängd), INTE via RTS eller keycode
- Arkitektur: `start_serial()` / `stop_serial()` — två separata funktioner
- TCI och serial är **separata trådar med separata `running`-flaggor**
- `_amp_connect()` startar serial, `_amp_disconnect()` stoppar den
- **Ändra inte detta till RTS-styrning** — det fungerar inte (steget startar ändå vid portöppning)

### OP/STANDBY-debounce — får INTE förenklas bort
- Steget skickar spuriösa paket vid reläbyte → utan debounce flimrar knappen
- Tre lager krävs alla tre:
  1. **Optimistisk uppdatering** i `toggle_mode()` — GUI svarar omedelbart
  2. **Settling-fönster** (`_relay_settling_until`) — ignorerar paket 500ms efter toggle/ant
  3. **2-pakets-konsensus** — accepterar bara ändring om två paket i rad är lika
- `_apply_op_state(op)` uppdaterar mode_btn + SWR-rubrik atomärt — använd alltid denna

### HIGH/LOW power-bit
- `pkt[5] & 0b10000` satt = **HIGH** (inte LOW som man kan tro)
- Verifierat mot hårdvara — ändra inte utan test

### tx_trx-detektering — KRITISK, ändra inte utan att ha testat båda radiorna

`tx_trx` (0=RX1, 1=RX2) bestäms av TCI via **tre källor** i prioritetsordning:

1. **`tune:N,true`** — ExpertSDR skickar detta när tune startar på TRX N. Mest omedelbar signal. Sätt `tx_trx = N` direkt.

2. **`tx_sensors:N,...,power_peak,...`** — ExpertSDR skickar TX-parametrar med TRX-nummer och effekt. Sätt `tx_trx = N` om `power_peak > 1W`. Fungerar för både hårdvaru-keyer och macro-CW. Aktiveras med `tx_sensors_enable:true,100;` vid anslutning.

3. **`trx:N,true`** — Skickas av ExpertSDR vid macro-CW och DIGU men **inte alltid** vid hårdvaru-keyer CW. Sätt `tx_trx = N` vid true. False ignoreras för tx_trx (ändrar bara `trx_active`-dicten).

**Vad som INTE fungerar:**
- `tx_enable:N,true/false` — opålitlig, ExpertSDR skickar den för intern routing, TRX-numret stämmer inte med aktiv radio
- RS232 active_input (byte [18]) — steget rapporterar vilken ingång som är aktiv, inte radion. Ska **inte** användas för tx_trx.
- "lowest active wins" på trx_active — ExpertSDR skickar ofta `trx:0,true` oavsett vilket TRX som sänder, vilket alltid ger tx_trx=0

**Varför tre källor behövs:**
- CW hårdvaru-keyer → ExpertSDR skickar ALDRIG `trx:1,true` för RX2. Bara `tx_sensors` fångar det.
- Tune → ExpertSDR skickar `tune:N,true` direkt. `tx_sensors` kommer en bråkdel senare.
- DIGU/FT8 → `trx:N,true` fungerar korrekt.

**Manuell override:** klick på RX1/RX2-etiketten (`_toggle_rx()`) togglar tx_trx direkt. Används när auto-detektering av något skäl inte hunnit uppdatera.

### PyInstaller cache
- `pyinstaller spec` utan `--clean` kan använda cachad EXE och INTE bygga om
- Använd alltid `--clean` när du behöver verifiera en kodändring

### Fönsterstorlek
- Använd `resizable(False, False)` — men sätt INTE `geometry()` explicit (blockerar log-expansion)
- Dynamiska widgets (status-text, radio-label) måste ha fast `width=` för att inte tvinga resize
- Meter-labels ska ha `width=6` för att hålla fast bredd vid olika värden

---

## Syfte
Windows-applikation (Python/tkinter, single-file EXE via PyInstaller) för daglig drift av
SPE Expert 1K-FA slutsteg tillsammans med ExpertSDR3. Ersätter SPE:s egna program för
all löpande körning — inget behov av att röra frontpanelen eller originalprogram under QSO.

---

## Kommunikation

### RS232 — SPE Expert 1K-FA
- Port: konfigureras i settings (standard COM3)
- Baudrate: 9600, timeout=1.0 s
- Porten hålls **alltid öppen när AMP är ON** — stängs aldrig pga timeout. DTR förblir hög.
- **AMP ON/OFF styrs via DTR**: porten öppen = DTR hög = steget på; porten stängd = DTR låg = steget av
- Init-paket vid öppning och re-init vid timeout: `[0x55, 0x55, 0x55, 0x01, 0x80, 0x80]`
- Telemetripaket: 35 bytes, börjar med `0xAA 0xAA 0xAA`
- Kommandon skickas som RS232-keycode-paket: `[0x55, 0x55, 0x55, 0x02, 0x10, keycode, checksum]`
  - checksum = `(0x10 + keycode) & 0xFF`
- Kommandon (keycode):
  - `toggle_operate()`: `0x1C`
  - `next_antenna()`: `0x2B`
  - `toggle_power_mode()`: `0x1A`
  - `send_tune()`: `0x34`

### TCI — ExpertSDR3
- WebSocket, port konfigureras i settings (standard 50001)
- Protokoll: text, gemener, semikolon-separerade meddelanden t.ex. `vfo:0,0,14000000;`
- Prenumererar på: `vfo:0,0`, `vfo:1,0`, `trx:`, `tx_frequency:`
- Skickar: `vfo:N,0,FREQ;`, `tune:N,true/false;`, `modulation:N,CW;`
- `trx:N,true/false` = faktisk TX-status per TRX (pålitlig — använd denna, INTE tx_enable)
- TCI startar alltid vid appstart (oberoende av AMP ON/OFF)

---

## Delad state (`latest`-dict, trådsäker via GIL)

```python
latest = {
    "flags":        None,       # dict: op, tx, tune, alarm
    "power":        None,       # float W
    "freq":         None,       # aktiv TX-frekvens (Hz)
    "freq_rx0":     None,       # VFO A på TRX 0 (RX1/vänster)
    "freq_rx1":     None,       # VFO A på TRX 1 (RX2/höger)
    "tx_trx":       0,          # aktivt TX-TRX (0=RX1, 1=RX2)
    "trx_active":   {0: False, 1: False},
    "timestamp":    0,
    "ser":          None,       # aktiv serial.Serial-instans
    "active_radio": None,
}
```

---

## Dual-RX TX-tracking
- `tx_trx` uppdateras från tre TCI-källor (se fallgropar ovan för fullständig beskrivning):
  1. `tune:N,true` → `tx_trx = N` (omedelbart vid tune-start)
  2. `tx_sensors:N,...,power_peak,...` → `tx_trx = N` om power_peak > 1W (fungerar för keyer+macro)
  3. `trx:N,true` → `tx_trx = N` (fungerar för macro/DIGU, inte alltid för keyer)
- `trx_active[N]` uppdateras för varje `trx:N,true/false` men styr **inte** tx_trx vid false
- `tx_sensors_enable:true,100;` skickas vid TCI-anslutning för att aktivera TX_SENSORS
- `_active_tx_freq()` returnerar rätt frekvens baserat på `tx_trx`
- `_toggle_rx()` — manuell override via klick på RX1/RX2-etiketten
- Vid TCI-disconnect: `trx_active` nollställs, tx_trx behålls

---

## Trådar
- `telemetry_loop(callback, running)` — RS232, startas av `start_serial()`, daemon
- `tci_listener_loop(callback, running)` — WebSocket, startas av `start_tci()`, daemon
- `start_serial()` / `stop_serial(running)` — separata från TCI
- TCI startas vid app-init; serial startas bara när AMP: ON klickas
- `running = {"run": True}` — sätts till False för att stoppa loop

---

## AMP ON/OFF-arkitektur
- **AMP: OFF** (starttillstånd): `_serial_running = None`, serieporten stängd, DTR låg → steget av
- **AMP: ON**: `_amp_connect()` anropas → `start_serial()` → porten öppnas, DTR hög → steget på
- **AMP: OFF** (klick): `_amp_disconnect()` → `stop_serial()` → loopen avslutas → porten stängs, DTR låg
- Kontrollknappar (Mode, ANT, Power, Tune) är disabled tills AMP: ON
- Vid stängning (klienten `spe_tuner_klient.py`): ingen dialog. Är AMP ON anropas `_amp_disconnect()` och programmet avslutas efter 1 s. `spe_ampd` stänger dessutom av steget när sista klienten kopplar från. (Den lokala `spe_tuner.py` har kvar sin `_CloseDialog`.)

---

## Tune-flöde

### Manual Tune (Tune, single)
1. Snapshotta `tx_trx` och frekvens (`freq_rx0`/`freq_rx1`) vid start
2. `modulation:TRX,CW;`
3. Vänta på STANDBY (max 3 toggle, 0.05s poll)
4. TX ON: `tune:TRX,true;`
5. Validera RF: 2–15W inom 3 sekunder
6. `send_tune()` via RS232
7. Poll `flags["tune"]` true → false (max 10s)
8. TX OFF: `tune:TRX,false;`
9. Återställ ursprungligt mode i `finally` (från v1.2.1): `orig_mode = latest["modulation"].get(trx)` snapshottas innan steg 2, `modulation:TRX,{orig_mode};` skickas om `orig_mode` finns och skiljer sig från `CW`. Ingen explicit drive-återställning — effektregleringsloopen normaliserar automatiskt mot rätt börvärde när moduleringen är rätt igen.

### Tune, sweep
- Bestäm segment från VFO via `freq_to_band(freq)`
- Spara `restore_freq` och `orig_mode` innan sweep
- Stega 20 kHz per steg, startar 1 kHz in i bandet (`f = start_f + 1000`)
- Kör manual tune-flöde på varje frekvens
- Återställ alltid `restore_freq` och `orig_mode` i `finally`
- `stop_requested` (threading.Event) — STOP avbryter

### Bandplan
```python
BANDS = {
    "160l": (1810000,  1838000),  "160h": (1840000,  2000000),
    "80l":  (3500000,  3599000),  "80h":  (3600000,  3800000),
    "40l":  (7000000,  7099000),  "40h":  (7100000,  7200000),
    "30l":  (10100000, 10150000),
    "20l":  (14000000, 14099000), "20h":  (14100000, 14350000),
    "17l":  (18068000, 18110000), "17h":  (18110000, 18168000),
    "15l":  (21000000, 21099000), "15h":  (21100000, 21450000),
    "12l":  (24890000, 24920000), "12h":  (24920000, 24990000),
    "10l":  (28000000, 28099000), "10h":  (28100000, 29700000),
    "6l":   (50000000, 50130000), "6h":   (50131000, 52000000),
}
```

---

## Telemetri — paketparsning (RS232, 35 bytes, header `0xAA 0xAA 0xAA`)
- `get_flags(pkt)`: `pkt[5]` → `op=bit1, tx=bit2, tune=bit0, alarm=bit3`
- `get_power(pkt)`: `((pkt[27]<<8)|pkt[26]) / 10.0` W
- `get_swr(pkt)`: `(pkt[24]<<8)|pkt[23]` / 100.0 (None i OPERATE eller vid 0/9999)
- `get_reflected_power(pkt)`: `((pkt[29]<<8)|pkt[28]) / 10.0` W
- `get_temp(pkt)`: `pkt[25]`; enhet: bit 7 av pkt[5] → °C (1) eller °F (0)
- `get_band(pkt)`: `pkt[18] >> 4` → index i `["160","80","40","30","20","17","15","12","10","6"]`
- `get_antenna(pkt)`: `(pkt[22] & 0x0F) + 1`
- `get_input(pkt)`: `(pkt[18] & 0x0F) + 1`
- `get_power_mode(pkt)`: `"HIGH" if (pkt[5] & 0b10000) else "LOW"` ← **bit satt = HIGH** (omvänt mot vad man förväntar — verifierat mot hårdvara)
- `get_warning(pkt)`: `pkt[6]` → WARNINGS-dict

---

## Debounce-logik (GUI, viktigt)

### OP/STANDBY — 2-pakets-konsensus + settling-fönster
- `toggle_mode()`: optimistisk GUI-uppdatering direkt + `_relay_settling_until = now + 0.5s`
- `next_ant()`: sätter bara settling-fönstret (skyddar mot OP-flimmer vid reläbyte)
- `process_queue`: accepterar OP-ändring bara om två paket i rad är lika OCH utanför settling
- Första paketet efter ny anslutning accepteras direkt (`_op_raw_prev is None`)
- `_apply_op_state(op)`: uppdaterar mode_btn + SWR-meter-rubrik atomärt

### TX — 400 ms debounce
- `_tx_pending_since`: sätts när TX=True, nollställs vid False
- TX visas som ON först efter 400ms kontinuerlig True

### Band — 500 ms debounce
- `_band_pending = (band_str, timestamp)`: uppdateras vid nytt band
- Band visas först efter 500ms stabilt värde

### Alarm — 400 ms debounce
- `_alarm_pending_since`: samma mönster som TX

---

## GUI

### Fönster
- Titel: `"SM5K SPE Tuner vX.Y.Z"`
- `resizable(False, False)` — aldrig resize pga innehåll
- Mörkt tema:
  ```
  BG="#16181d", PANEL="#1e2028", BORDER="#2a2d3a", TEXT="#d4d8e8"
  MUTED="#555a6e", GREEN="#48c774", RED="#e05252", AMBER="#e8a030"
  BTNBG="#2a2d3a", BTNFG="#d4d8e8", TUNEBG="#1a3d1a", TUNEFG="#48c774"
  STOPBG="#3d1a1a", STOPFG="#e05252"
  ```

### Topbar (vänster → höger)
- `TCI: OK/LOST` (grön/röd, width=14)
- `Serial: OK/LOST` (grön/röd, width=14)
- `AMP: ON/AMP: OFF` (grön/röd, klickbar, width=8) — startar/stoppar serieporten
- [höger] ⚙ → SettingsDialog
- [höger] radionamn / frekvens (width=14, anchor=e)

### Mätare (POWER + REF POWER/SWR)
- Två Meter-widgets sida vid sida, lika stora (expand=True, fill=both)
- POWER: 0–150W, gul >60W, röd >100W; font Consolas 28 bold, width=6
- REF POWER (i OPERATE): 0–200W, gul >60W, röd >150W
- SWR (i STANDBY): 0–3.0, gul >1.5, röd >2.5
- Rubrik växlar mellan "REF POWER" och "SWR" beroende på OP-läge

### Statusrad
- `TX: OFF` / `● TX ON` (röd bg, fast width=8) — 400ms debounce
- `Band: 20` (500ms debounce)
- `Temp: 29°C` (röd ≥83°C, gul ≥70°C, enhetssäker jämförelse)
- `RX1/RX2 14.074000 MHz` — klick på label växlar manuellt aktiv TX-TRX

### Kontrollknappar (tre i rad, lika breda via columnconfigure weight=1)
- `Mode: OPERATE` (gul bg i OPERATE) / `Mode: STANDBY` — toggle_operate()
- `ANT: 2` — next_antenna()
- `Power: HIGH` / `Power: LOW` — toggle_power_mode()
- Alla disabled när AMP: OFF

### Tune-knappar (två i rad, exakt lika stora via grid+columnconfigure weight=1)
- `Tune, single` — tunar på aktuell VFO-frekvens
- `Tune, sweep` — kör bandsweep för aktuellt segment
- Disabled när AMP: OFF

### STOP-knapp
- Röd, full bredd, sätter stop_requested

### LOG (CollapsibleSection)
- Expanderbar sektion längst ned
- Tidsstämpel (HH:MM:SS) framför varje rad

### Larmbanners
- `alarm_lbl`: röd banner med `⚠ MSG ⚠`, visas med pack() efter meters_frame
- `other_radio_lbl`: grå banner vid okänd ingång, låser kontroller

---

## Effektreglering

### Syfte
Håller utgångseffekten konstant på inställt börvärde (separat för CW och DIGU)
oavsett band, antenn och driftsförhållanden. Aktiveras med REG-knappen.

### Börvärden
- Lagras i `cfg["target_power"]` per mode: `{"CW": 300, "DIGU": 300}`
- Justeras med +/− knapparna (steg 10W). Gäller alla band.
- Framtida: separata börvärden per band (HIGH/LOW-inställning på steget)

### Minne av senast stabila drive (från v1.2.2-arbetet, 2026-11-10)
- `cfg["last_drive"]["{band}|{mode}|{HIGH/LOW}|RX{1/2}"] = {börvärde_W: drive}`, sparas i settings (överlever omstart). Ett värde per börvärde, så 300 W kan komma tillbaka efter ett byte till 200 W.
- Sparas när regleringen blir stabil (FAS1 → FAS2), bara vid vanlig sändning, inte `tune_drive`
- Effektläget (HIGH/LOW, `power_mode` i telemetrin) ingår i nyckeln både för minnet och för drivkurvan (`"{band}|{HIGH/LOW}|RX{1/2}"`). Okänt läge ger inget minne och ingen kurva, regleringen söker då. Gamla nycklar utan läge migrerades till LOW (Jonny kört LOW hittills, 2026-11-10).
- Radiokanalen (RX1/RX2, `latest["tx_trx"]`) ingår i nyckeln: RX1 och RX2 har olika drive-till-effekt-samband. Gamla nycklar utan RX migrerades till RX2 (allt inlärt kom från RX2, 2026-11-11).
- Diagnos: varje byte av `tx_trx` loggas i `reg_log_klient.csv` som `TXTRX` med källa (`trx`, `tx_sensors`, `tune`, `manuell`). Rad `VARNING ... stall RXn` betyder att mätt effekt ändrats mindre än 5 W över 6 drive-ändringar, alltså troligen fel radiokanal vald som aktiv.
- Vid TX-start och vid börvärdesbyte med +/− används minnet för just det börvärdet först, annars kurvan (nedan).
- Rörs inte av TX av, bara historiken nollställs. Funktion: `spe_logic.choose_ff_drive`.
- Bandet för minne, FF och reglering kommer från radions TX-frekvens via TCI (`amp_band_from_freq`, BANDS utan l/h), reserv slutstegets rapporterade band. Slutstegets band släpar efter bandbyte (500 ms debounce + rapport först efter RF) och gav fel minne vid första TX efter bandbyte (loggen 2026-11-10). FF-raden i reglerloggen slutar på `band-TCI` eller `band-amp`.

### Feed-forward (FF), reserv när inget minne finns
- Vid TX-start interpoleras ett känt drivenivåvärde ur inlärd kurva
- Kurvan (`cfg["drive_curve"]`) lagrar `{band: {drive: uppmätt_effekt}}`
- Interpolering: linjär mellan närmaste kända punkter
- Om kurva saknas → hoppa direkt till FAS1

### Mätning och filtrering
- `measured_w` läses från RS232-telemetri (byte [26-27], 10× W)
- `min_w = max(50, target - 100)` — dynamisk undregräns filtrerar CW inter-element-glapp
- `is_transient = measured_w > target + 100` — överskjutning mer än 100W = transient
- `is_valid = min_w <= measured_w <= target + 100` — mätpunkt räknas in i medelvärde

### Regleringsfaser

**FAS1 — Aktiv sökning**
- Samlar 4 mätpunkter (rullande buffer, ~2s vid 2Hz mätfrekvens)
- Beräknar medelvärde och fel (avg − target)
- Inom ±10W och stabilt i 2s → spara kurv-punkt, gå till FAS2
- Utanför → proportionell justering:
  - Fel >80W: steg=4, intervall=150ms
  - Fel >40W: steg=3, intervall=200ms
  - Fel >20W: steg=2, intervall=300ms
  - Annars:  steg=1, intervall=500ms
- Historik rensas atomärt vid varje drive-ändring (undviker gammalt brus)

**FAS2 — Långsam underhållsreglering**
- Samlar 50 mätpunkter (~25s)
- Om snitt inom ±10W → stabil, fortsätt
- Annars → spara kurv-punkt, justera 1 steg, tillbaka till FAS1

### Överskyddsfunktion (SKYDD)
- Vid 3+ transienter i rad (även utan historik): minska drive omedelbart
- Återgår till FAS1 efter skyddsåtgärd

### Tillståndsåterställning
- TX av → rensa historik, nollställ ff_applied och phase2
- Börvärdesbyte → samma återställning
- Drive-ändring (`set_drive()`) → rensa historik atomärt

### Loggning
`reg_log.csv` skapas bredvid EXE med kolumner:
`time, phase, band, mode, target, measured, avg, drive, new_drive, action`
Faserna: FF, TRANSIENT, SKYDD, FAS1, FAS1-stabil, FAS1-väntar, FAS1-just, FAS1→FAS2, FAS2, FAS2-OK, FAS2-drift

---

## Ingångshantering
- RS232-telemetri rapporterar aktiv ingång (`get_input(pkt)`)
- `find_radio(inp)` matchar mot konfigurerade radios
- Känd ingång: kontroller aktiverade, topbar grön
- Okänd ingång: kontroller låsta (disabled), varningsbanner visas

---

## Inställningar (settings.json)
- Sparas bredvid EXE (sys.executable i frozen-läge)
- Fält: `serial_port`, `radios` (lista med `name`, `input`, `tci_host`, `tci_port`)
- SettingsDialog: modal Toplevel med grab_set()

---

## Stängning
- `WM_DELETE_WINDOW` → `_on_close()`
- Klienten: om AMP ON → `_amp_disconnect()`, fönstret döljs, `_finish_close()` efter 1 s (amp_off hinner ut via skrivartråden) → `destroy()`. Ingen bekräftelsedialog.
- Högerklicksmenyn (Settings…/Avsluta) binds en gång per widget (`_drag_bound`), CTk binder själv sina inre widgetar.

---

## Bygge
```
cd "C:\claude\Tune\sm5k-spe-tuner"
python -m PyInstaller SM5K_SPE_Tuner.spec
```
- Python 3.14, PyInstaller 6.20
- GitHub: https://github.com/sm5tog/sm5k-spe-tuner

---

## Versionshistorik
- v1.0.0: Första release
- v1.0.1: Sweep integrerad, 20 kHz steg, fix serial-looping/DTR-cykling
- v1.0.2: AMP ON/OFF via DTR (start_serial/stop_serial), OP-debounce (2-pakets-konsensus + settling), TX/band/alarm-debounce, stängdialog, optimistisk GUI-uppdatering
- v1.0.3: Lika stora tune-knappar, fast fönsterstorlek, frekvensåterställning efter sweep, dual-RX frekvensvisning med RX-prefix
- v1.0.4: Dual-RX TX-tracking via `trx:N,true/false`, `trx_active`-dict, AMP ON/OFF återinförd korrekt, OP-debounce återinförd, HIGH/LOW power-fix
- v1.0.5: Effektreglering (CW/DIGU), feed-forward kurva, FAS1/FAS2, TX-TRX-detektering via `tx_sensors` + `tune:N,true`
- v1.1.0 (spe_tuner_klient.py, ny separat variant): klient/daemon-split för fjärrstyrning, se avsnitt nedan

---

## Klient/daemon-arkitektur (spe_tuner_klient.py + spe_ampd.py), 2026-07-31

**Bakgrund:** slutsteget kan stå i Ramnäs eller Blecket, operatören kan sitta på andra orten. RS232 (DTR/timing-känsligt) och TCI (WebSocket mot ExpertSDR3) måste båda vara lokala för att fungera pålitligt — se historiken i `radioutrustning/kunskapsbank_fjarrstyrning.md`.

**Filer (samma repo, `spe_tuner.py` orört):**
- `spe_ampd.py` — headless daemon, kör som systemd-tjänst (`spe-ampd.service`) på en Raspberry Pi fysiskt vid slutsteget. Äger `serial.Serial`, DTR/AMP on-off, init-paket, 35-byte telemetriparsning. Egen `ampd_config.json` (serieport, lyssn-host/port, `heartbeat_timeout`).
- `spe_tuner_klient.py` — identiskt GUI med `spe_tuner.py`, men `serial`-importen och all direkt portåtkomst ersatt av en beständig TCP/JSON-anslutning (`ampd_listener_loop`, mirrorspegel av den befintliga `tci_listener_loop`). Egna config-/loggfiler (`settings_klient.json`, `reg_log_klient.csv`).

**Protokoll (JSON-rader över TCP, en rad = ett meddelande):**
- Klient → daemon: `{"cmd":"amp_on"}`, `{"cmd":"amp_off"}`, `{"cmd":"key","code":N}` (samma keycodes som RS232-protokollet ovan), `{"cmd":"heartbeat"}` (var 1:a s).
- Daemon → klient (broadcast till alla anslutna): `{"type":"telemetry", ...samma fältnamn som callback("telemetry", ...) redan använde...}`, `{"type":"serial_status","value":"connected"/"disconnected"}`, `{"type":"amp_status","value":"on"/"off"}`, `{"type":"log","msg":"..."}`.
- `latest["ser"]` (boolean-check i `manual_tune`/`run_tune`) ersatt av `latest["amp_on"]`, satt från `amp_status`-meddelanden.

**Failsafe (kritiskt):** daemonen stänger serieporten (DTR låg, AMP OFF) omedelbart om sista klienten kopplar från, eller om `heartbeat_timeout` (default 5 s) löper ut utan livstecken. Ett obemannat 1 kW-slutsteg lämnas alltså aldrig i ON/OPERATE om styrlänken dör. Flera klienter kan vara anslutna samtidigt (ingen arbitrering mellan dem — se TODO.md).

**Känd race, fixad:** att stänga serieporten (`amp_off`) från en annan tråd medan `_telemetry_loop` gör en blockerande `ser.read()` kunde krascha läs-tråden (pyserial kastar en malplacerad `TypeError` när fd:t stängs mitt i). Löst genom att fånga alla exceptions runt `read_packet()`-anropet och tolka det som normal avstängning.

**Driftsättning (nuvarande instans):** `ramnas-station` (`192.168.68.107:5560`), eftersom slutsteget står i Ramnäs. USB-dongel: Prolific "ATEN USB to Serial Bridge" (`067b:23a3`), `pl2303`-drivrutinen inbyggd i Raspberry Pi OS Trixie, ingen extra installation.

**GUI på fjärrmaskin — TCI-fallgrop:** `Settings → Radio N → TCI Host` får INTE stå kvar på `127.0.0.1` om GUI:t körs på en annan dator än den som kör ExpertSDR3 — det är bara loopback lokalt. Måste sättas till den datorns riktiga LAN-IP (t.ex. tomahawks `192.168.68.103`), samma port som vanligt.

## Responsivitet och trådning (2026-11-01)

- `process_queue` (klienten) kör `_process_events` i ett skyddat block och planerar alltid nästa körning. Ett undantag loggas med traceback till `klient_fel.log` (gitignorad, max 200 poster per körning) och stoppar inte uppdateringen av GUI:t. Infört 2026-11-10 efter att ett saknat metodanrop frös GUI:t.

Gäller `spe_tuner_klient.py` och `spe_tuner.py`. Logik utan GUI-import ligger i tre små moduler som båda programmen importerar och som testas i `tests/` (`python -m pytest tests -q`).

| Modul | Innehåll |
|---|---|
| `spe_logic.py` | `BANDS`, `freq_to_band`, `curve_interpolate`, `curve_update` (drivkurvan). Reglerlogiken i `_regulation_step` ligger kvar i GUI-klassen (se TODO.md). |
| `spe_net.py` | `command_writer` / `start_command_writer`: en skrivartråd per anslutning som blockerar på kommandokön och skickar direkt, med valfri heartbeat. |
| `spe_bridge.py` | `TkBridge` (post/schedule/drain, bara GUI-tråden läser) och `FakeBridge` för tester. `POLL_MS = 20` är takten för `process_queue`. |

- **Spärrtest för GUI-klassen (`tests/test_gui_methods.py`, 2026-11-13):** tolkar `spe_tuner_klient.py` och `spe_tuner.py` med `ast` (ingen import, inget GUI byggs) och kräver att varje `self.x` som `TunerGUI` läser är definierat (`def`, klassnivåtilldelning eller `self.x`-skrivning någonstans i klassen). Fallerar med fil, rad och namn. Orsak: en saknad metod (`_tx_band`) frös GUI:t 2026-11-10. Baslinjen `BASELINE` (`_sweep_var`, `_sweep_chk`, bara använda i den döda metoden `_on_sweep_toggle`) får bara krympa: testet fallerar även när en baslinjepost inte längre är saknad.

- **Kommandon ut:** AMP ON/OFF, tangenttryck (`key`) och TCI-kommandon läggs i en kö och skickas av skrivartråden direkt. Före ändringen skickades de först när `recv` returnerade (ampd-slingan hade 1 s timeout, TCI-slingan 0,15 s). Heartbeat till `spe_ampd` skickas av samma skrivartråd var 1:a s. Skrivfel stänger anslutningen så att läsaren väcks och återanslutning sker som förut.
- **GUI-tråden:** `process_queue` körs var 20 ms. Mätare, etiketter, knappar och larmbanderollen uppdateras bara när värdet ändrats. Loggen (`tk.Text`) kapas till de senaste ca 500 raderna.
- **Inställningsdialogen (klienten):** byggs 1,5 s efter start och målas osynligt (alpha 0) första gången 4 s efter start (skjuts upp under TX/tune), därefter parkeras den utanför bild. Visa/dölj flyttar den och ändrar alpha, ingen `withdraw`/`deiconify`. Orsak: första synliga målningen av fönstret kostar 0,2-2,7 s, en omvisning av ett redan målat fönster 10-60 ms.
- **Stängning:** `_on_close` gömmer fönstret och stänger 1 s senare via `after` i stället för `time.sleep` på GUI-tråden.

## Control interface (spe_tuner_klient.py)

TCP on 127.0.0.1, settings key `control_port` (default 5570, 0 = off). One JSON object per line, one reply per line.
Commands: `status` (target per mode, current mode, regulation on/off, status text, amp connected), `step` {mode: CW|DIGU, dir: -1|1} (same steps as the - and + buttons), `reg` {on: true|false}. Requests are executed on the GUI thread. Server: `spe_control.py`.

`tune` {trx: 0|1, port} runs the single tune on that receiver (reply {ok, id}); refused if the tuner is on another TCI port, the amplifier gives no fresh telemetry or has an alarm, a tune runs, the radio transmits or the frequency is unknown. `sweep` {trx: 0|1, port} runs the sweep button's sequence (`run_tune`) on that receiver: the half band that VFO A on the receiver is in, one tune every 20 kHz from 1 kHz into the band, frequency and mode restored at the end (reply {ok, id}, the sweep goes on in the background); refused for the same reasons as `tune` and when the frequency is outside the bands. `tune_stop` stops any running tune or sweep (the sweep ends after the step in progress, carrier off). `status.tune` = {id, running, result: done|failed|stopped, detail, kind: tune|sweep, band}, and for a running sweep also {freq (Hz), step, steps}. A tuner without `kind` in `status.tune` has no sweep command. Logic: `spe_remote_tune.py`.

## Ikon (2026-12-16)

`spe_tuner.ico` (16 till 256 px) sätts av `app_icon.py` tillsammans med ett eget app-id. Mörk platta #14202e, en mätarbåge #3fb6c9 och en visare #ff9f1c.
