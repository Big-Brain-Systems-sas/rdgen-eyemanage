# EyeManage Support: instellingen-preset voor rdgen

Dit is de vaste invulling van het rdgen-formulier voor de client **EyeManage Support**
(DT-66666-26). Eén build per platform: eerst *Windows 64Bit*, daarna *macOS*, met
dezelfde waarden (alleen `Name for EXE file` verschilt, zie §1).

Bron van de bewijsregels: RustDesk **tag 1.5.3** (de versie die rdgen standaard bouwt,
`rdgenerator/forms.py:23`), submodule `libs/hbb_common` op `fae47e0`. Paden hieronder
zijn relatief aan de RustDesk-repo; `hbb_common/…` = `libs/hbb_common/src/…`.
Regels in rdgen zelf: `rdgenerator/views.py` in deze repo.

## Hoe rdgen de instellingen doorgeeft

- rdgen bouwt een JSON-object, **ondertekent het met onze eigen ed25519-sleutel** (op appl1,
  `rdgenerator/views.py` `_sign_custom_config`), base64-codeert het en de workflow schrijft het als
  `custom_.txt` naast de exe (Windows, step *Create custom.txt file*) of in
  `Contents/Resources/custom_.txt` (macOS, step *Embed custom config into the .app bundle*).
- De client leest dat bij het opstarten in `load_custom_client()` / `read_custom_client()`
  (`src/common.rs:2509-2521`, `:2607`). Daar: `decode64` (base64 STANDARD met padding,
  `:2153-2156`, crate base64 0.22), dan `sign::verify(&data, &pk)` van sodiumoxide 0.2 in
  combined mode (64-byte handtekening ‖ bericht, `:2617`) tegen de ingebouwde sleutel `KEY`
  (`:2612`). Onze patch `.github/patches/allowCustom.py` laat die controle staan en vervangt
  alleen `KEY` door repo-variabele `CONFIG_PUBKEY`; ontbreekt of klopt die niet, dan faalt de
  build. rdgen tekent met PyNaCl `SigningKey.sign()` (ook combined mode) en codeert met
  `base64.b64encode` (STANDARD): dat is precies wat de client verwacht, geen omgekeerde of
  URL-safe base64. Een custom_.txt die niet met onze private sleutel is ondertekend, wordt niet
  toegepast (`log::error!("Failed to dec custom client config")`).
- **Fail-closed** (besluit Richard, patch `.github/patches/failClosed.py`, draait direct na
  `allowCustom.py` in `generator-windows.yml` en `generator-macos.yml`): ontbreekt
  `custom_.txt`, is hij onleesbaar, geen base64, verkeerd ondertekend of geen JSON, dan
  **start de client niet**. `read_custom_client()`/`load_custom_client()` geven daarvoor een
  `bool` terug; `enforce_custom_client()` logt, toont bij een start door een persoon (zonder
  argumenten of met `--install`) een melding, en stopt met exitcode 78. Aangeroepen in
  `core_main()` (`src/core_main.rs:49`: GUI, `--service`, `--server`, `--tray`, `--cm`,
  `--install`, `--portable-service`, … op Windows via `flutter/windows/runner/main.cpp:58`, op
  macOS via `MainFlutterWindow.swift:59`), in de aparte macOS-daemon (`src/service.rs:9`) en in
  Flutter `initialize()` op desktop (`src/flutter_ffi.rs:51`). De zelfuitpakker
  (`libs/portable`) pakt alleen uit en start daarna de client, die zelf controleert. Aan de
  instellingen die bij een geldige config worden toegepast verandert niets.
- **Geen config uit de exe-naam** (besluit Richard, `.github/patches/noExeNameConfig.py`, na
  `failClosed.py`): RustDesk leest op Windows normaal server/key/api ook uit de bestandsnaam of
  `RUSTDESK_APPNAME`, en dat won van de override. In onze build geven
  `get_custom_server_from_string` (`src/custom_server.rs:44`), `get_license_from_exe_name`
  (`src/platform/windows.rs:2174`) en `windows::get_license` (`:4217`) altijd niets terug.
  `custom-rendezvous-server`, `key`, `relay-server` en `api-server` komen dus alleen uit
  `custom_.txt` (§2). App-naam en installatie via `…install.exe` werken als voorheen.
- `custom_.txt` gaat mee naar de installatiemap: exe-installatie kopieert de hele uitgepakte map
  (`XCOPY … /E`, `src/platform/windows.rs:1509-1519`, aangeroepen in `install_me` `:1812`); de
  MSI neemt elk bestand uit `rustdesk/` op als component in dezelfde map als de exe
  (`res/msi/preprocess.py:161-196`, `ComponentGroup Directory="INSTALLFOLDER_INNER"`
  `res/msi/Package/Components/RustDesk.wxs:148`), en de dienst start
  `[INSTALLFOLDER_INNER]<app>.exe --service` (`RustDesk.wxs:18`). macOS: in de app-bundel,
  `Contents/Resources/custom_.txt`.
- De bestandsnaam blijft `custom_.txt` (de patch hernoemt `custom.txt` in de bron, zoals
  upstream): de build-steps en `macos/sign-notarize.sh` gebruiken die naam. Met de handtekening
  is de naam geen beveiligingsgrens meer.
- Indeling van het JSON-object (`src/common.rs:2607-2677`):
  - `app-name` → `APP_NAME` (`:2628`);
  - `default-settings` → standaardwaarde, klant/oude installatie mag overschrijven (`:2650`);
  - `override-settings` → vaste waarde die altijd wint (`:2660`);
  - sleutels die in `KEYS_BUILDIN_SETTINGS` staan komen uit beide blokken in `BUILTIN_SETTINGS`
    (`:2567`), dat zijn de verberg-/blokkeerschakelaars van de UI;
  - alle overige top-level sleutels (o.a. `conn-type`) → `HARD_SETTINGS` (`:2672`).
- Een override wint altijd: `Config::get_option` kijkt eerst in `OVERWRITE_SETTINGS`, dan in de
  lokale config, dan in de defaults (`hbb_common/config.rs:1381` met `get_or` op `:2840`), en
  `set_option` weigert een sleutel die in de override staat (`is_option_can_save`, `:2855`).
  De UI toont zo'n optie als vast (grijs).
- rdgen-formulier → JSON: `rdgenerator/views.py:263-383`. Velden die het formulier niet heeft,
  gaan via het tekstvak **Override settings** (`overrideManual`): elke regel `sleutel=waarde`
  komt in `override-settings`, behalve de "hard"-sleutels die naar top-level gaan
  (`views.py:356-383`). Een regel daar overschrijft ook wat het formulier eerder zette.

## 1. Formuliervelden

| Formulierveld | Waarde | Wordt in custom_.txt / build | Bewijs |
|---|---|---|---|
| Platform | `Windows 64Bit` (build 1), `macOS` (build 2) | kiest `generator-windows.yml` / `generator-macos.yml` | `views.py:392-403` |
| Self-hosted secret (`sh_secret_field`, als het formulier het toont) | **leeg laten** | gelijk aan `SH_SECRET` → `sh-generator-windows.yml`, die route heeft géén Azure-signing | `views.py:136-137`, `:393-395` |
| Version | `1.5.3` | git-tag van RustDesk die gebouwd wordt | `forms.py:23`, workflow step *Checkout source code* |
| Name for EXE file | Windows: `EyeManageSupport-install`; macOS: `EyeManageSupport` | bestandsnaam van exe/msi/dmg | `views.py:179` |
| Custom App Name | `EyeManageSupport` (zonder spatie, zie *App-naam* hieronder) | `app-name` (top-level) + productnaam in de build: `EyeManageSupport` | `views.py:178`, `:271-272`; `src/common.rs:2628` |
| Connection direction | `Incoming Only` | `conn-type=incoming` (top-level) | `views.py:265-266`; `hbb_common/config.rs:2870` (`is_incoming_only`) |
| Disable Installation | `No, enable installation` | geen `disable-installation` | `views.py:267-268`; `hbb_common/config.rs:2917` |
| Disable Settings | `No, enable settings` | geen `disable-settings` (we verbergen alleen het netwerkdeel, §2) | `views.py:269-270` |
| Host | `rustdesk.eyemanage.work` | ingebakken als standaardserver (sed op `rs-ny.rustdesk.com`) én `override-settings.custom-rendezvous-server` | workflow step *set server, serverPort, key, and apiserver*; `views.py:349-350`; `hbb_common/config.rs:116` |
| Port | leeg (= `21116`) | rendezvous 21116, relay 21117, ws 21118/21119 | `views.py:161-162`, workflow zelfde step |
| Key | `<HBBS_PUBLIC_KEY>`: inhoud van `id_ed25519.pub` van hbbs (vult Richard in, niet in git) | ingebakken als `RS_PUB_KEY` (sed) | `hbb_common/config.rs:117`; fallback `src/common.rs:2166-2176` |
| API Server | leeg | rdgen vult `rustdesk.eyemanage.work:21114` in `override-settings.api-server`; er draait daar niets (geen api-server, besluit). Wordt genegeerd door `register-device=N` (§2) | `views.py:165-166`, `:351` |
| Custom URL for links / downloading new versions | leeg, of de downloadpagina zodra die bestaat | alleen linkteksten in de UI | workflow steps *change url / download link* |
| Company name | `Big Brain Systems` | productinfo exe/msi | workflow step *change company name* |
| Custom App Icon / Logo | EyeManage-icoon (PNG) indien gewenst | iconen | `views.py:224-245` |
| Password approve mode (`passApproveMode`) | `Accept sessions via password` | `override-settings.approve-mode=password` | `views.py:343`; `hbb_common/password_security.rs:77-86` |
| Verification method | `Use one-time password` | **alleen** `default-settings.verification-method` (klant kan dit wijzigen) → daarom ook in Override settings, zie §2 | `views.py:324` |
| Permanent password | leeg | geen preset-wachtwoord | `views.py:289-290` |
| Permissions / Enable … | rdgen-standaard (Custom, alles aan behalve *remote config modification*) | `override-settings.enable-*`, `allow-remote-config-modification=N` | `views.py:326-348`; `keys.rs:55`, `:289` |
| Hide connection window | uit | `allow-hide-cm=N` | `views.py:338-344` |
| Remove new version notification | aan (wij bepalen updates zelf) | sed in Flutter-UI | workflow step *removeNewVersionNotif* |

**App-naam: `EyeManageSupport`, zonder spatie.** RustDesk kent één naam voor alles: de
runtime-naam `APP_NAME` uit `app-name` (`src/common.rs:2628`, `get_app_name` `:1226-1228`).
Met een spatie gaat het mis bij het zelf installeren van de dienst, want die wordt ongequote
aangemaakt: `sc create {app_name} binpath= …` (`src/platform/windows.rs:4101`). Daarom intern
`EyeManageSupport`, gelijk aan de productnaam die rdgen in de build zet (`views.py:178`).

Waar ziet de klant de naam, en kan daar "EyeManage Support" met spatie staan? Onderzocht in
1.5.3; alle plekken lezen dezelfde naam als de dienst:

| Plek | Bron van de naam | Bewijs |
|---|---|---|
| Venstertitel | `bind.mainGetAppNameSync()` = `APP_NAME` | `flutter/lib/main.dart:498-500` |
| Tray-tooltip | `crate::get_app_name()` | `src/tray.rs:83-93` |
| Snelkoppelingen (bureaublad, Start-menu) | `{app_name}.lnk`, `Uninstall {app_name}.lnk` | `src/platform/windows.rs:1681`, `:1685`, `:1705-1706` |
| Programma's en onderdelen (installatie via exe) | `DisplayName` = `app_name` | `src/platform/windows.rs:1784` |
| Programma's en onderdelen + dienst (installatie via msi) | `Product` = `--app-name` uit de workflow (`env.appname`, zonder spatie); dezelfde variabele is de dienstnaam | `res/msi/preprocess.py:252`; `res/msi/Package/Components/RustDesk.wxs:18` |
| Bestandseigenschappen exe, teksten in de app | sed met `env.appname` (zonder spatie) | workflow step *change appname to custom* |

Alleen de weergavenaam van de dienst (`DisplayName= "{app_name} Service"`) is gequote, maar
die zie je alleen in `services.msc`. Conclusie: zonder bronpatch is er geen aparte weergavenaam;
"EyeManage Support" met spatie kan alleen met een extra patch op titel, tray, snelkoppelingen,
ARP en msi-`Product` die de dienstnaam ongemoeid laat. **Besluit Richard (05-12-2026):
`EyeManageSupport` zonder spatie**; geen aparte weergavenaam.

## 2. Tekstvak "Override settings"

Plak precies dit (één sleutel per regel). Vervang `<HBBS_PUBLIC_KEY>` door de echte key.

```
verification-method=use-temporary-password
approve-mode=password
key=<HBBS_PUBLIC_KEY>
relay-server=rustdesk.eyemanage.work
hide-network-settings=Y
hide-server-settings=Y
hide-proxy-settings=Y
hide-websocket-settings=Y
disable-change-permanent-password=Y
register-device=N
```

| Sleutel = waarde | Waarom | Bewijs (RustDesk 1.5.3) |
|---|---|---|
| `verification-method=use-temporary-password` | Alleen eenmalig wachtwoord. Het formulier zet dit alleen als default; hier vast. Permanent wachtwoord wordt dan bij inloggen niet meer geprobeerd. | sleutel `libs/base/src/config/keys.rs:74`, in `KEYS_SETTINGS` `:306`; uitleg `hbb_common/password_security.rs:42-51`, `:64-70`; gebruik `src/server/connection.rs:2621-2635`; Flutter `flutter/lib/consts.dart:135` |
| `approve-mode=password` | Verbinding alleen met het eenmalige wachtwoord, geen "klik accepteren". Alternatief `password-click` (klant mag ook klikken) is een keuze voor Richard. Dubbel met het formulierveld, voor de zekerheid vast. | `keys.rs:73`, `:305`; `hbb_common/password_security.rs:77-86`; `flutter/lib/consts.dart:136` |
| `key=<HBBS_PUBLIC_KEY>` | Ook als lokale config ooit een andere key had, wint deze. De ingebakken key (formulier) is de fallback. | `keys.rs:78`, `:313`; `src/common.rs:2166-2176` |
| `relay-server=rustdesk.eyemanage.work` | Client gebruikt de relay op hostnaam, ook zolang hbbs nog `RELAY=91.99.70.214` meegeeft. Zonder deze regel neemt de client de relay die hbbs doorgeeft. | `hbb_common/config.rs:2973`, `keys.rs:328`; `src/rendezvous_mediator.rs:1367-1376` |
| `hide-network-settings=Y` | Tab Netwerk in Instellingen verbergen. | `keys.rs:120`, in `KEYS_BUILDIN_SETTINGS` `:348`; `flutter/lib/desktop/pages/desktop_setting_page.dart:74-76` |
| `hide-server-settings=Y`, `hide-proxy-settings=Y`, `hide-websocket-settings=Y` | Ook de losse server-/proxy-/websocket-blokken weg (mobiel/oudere UI en de netwerkpagina zelf). | `keys.rs:121`, `:122`, `:124`, in `KEYS_BUILDIN_SETTINGS` `:349-352`; `desktop_setting_page.dart:1832-1840` |
| `disable-change-permanent-password=Y` | Knop "permanent wachtwoord instellen" weg. | `hbb_common/config.rs:2978`, `keys.rs:369` |
| `register-device=N` | Geen api-server (besluit): de client meldt zich nergens aan en doet geen heartbeat/sync naar `:21114`. `get_api_server` geeft dan altijd een lege string, dus de `api-server` die rdgen zet wordt genegeerd. | in `KEYS_BUILDIN_SETTINGS` `keys.rs:365`; `Config::no_register_device()` `hbb_common/config.rs:1303-1310` (leest `BUILTIN_SETTINGS`, waarde `N`); `get_api_server` `src/common.rs:1270-1273` |

Al door rdgen zelf vast gezet (niets extra nodig): `custom-rendezvous-server`
(`views.py:350`), `api-server` (`:351`, genegeerd door `register-device=N`), `allow-remote-config-modification=N` (`:335`),
`hide-powered-by-me=Y` (`:287`).

Bewust **niet** in de preset (keuze voor Richard; desgewenst als override-regel toevoegen):
`hide-stop-service=Y` (klant kan de dienst dan niet meer stoppen, `keys.rs:125`),
`hide-security-settings=Y` (`keys.rs:119`), `disable-settings=Y` (hele instellingen weg).

## 3. Installeren als dienst

Er is geen custom.txt-sleutel "installeer als dienst"; het is een eigenschap van de installer.

- **Windows MSI** (`EyeManageSupport-install.msi`): maakt en start de dienst bij installatie,
  `CreateStartService` met `--service` (`res/msi/Package/Components/RustDesk.wxs:18`, voorwaarde
  `:55`: niet bij `conn-type=outgoing`). Eén klik = dubbelklik op de MSI; stil:
  `msiexec /i EyeManageSupport-install.msi /qn`.
- **Windows exe** (`EyeManageSupport-install.exe`): een naam die eindigt op `install.exe` start
  bij dubbelklikken direct de installatie (portable wrapper `libs/portable/src/main.rs:286`,
  `:304-309`; app `src/core_main.rs:137-138`, `src/common.rs:1249`). Stil: `--silent-install`
  (`libs/portable/src/main.rs:304`). Daarom staat `Disable Installation` op *No*.
- **macOS**: na het slepen naar Programma's toont de app de kaart "Install" voor de
  achtergronddienst (LaunchDaemon, vraagt beheerderswachtwoord) en de kaarten voor
  schermopname/toegankelijkheid (`flutter/lib/desktop/pages/desktop_home_page.dart`,
  `buildInstallCard` voor `isMacOS`). Dat blijft een paar klikken; macOS staat stil installeren
  van een daemon zonder beheerder niet toe.

## 4. Controle na de build

`custom_.txt` = base64 van 64 bytes handtekening gevolgd door het JSON. Controle (zonder iets
te wijzigen; de eerste 64 bytes overslaan):

```bash
# Windows: custom_.txt staat in de uitgepakte map van de exe en in de MSI-installatiemap
base64 -d custom_.txt | tail -c +65 | python3 -m json.tool
# macOS
base64 -D -i "EyeManageSupport.app/Contents/Resources/custom_.txt" | tail -c +65 | python3 -m json.tool
```

Verwacht (key ingekort):

```json
{
  "conn-type": "incoming",
  "app-name": "EyeManageSupport",
  "override-settings": {
    "hide-powered-by-me": "Y",
    "approve-mode": "password",
    "allow-remote-config-modification": "N",
    "custom-rendezvous-server": "rustdesk.eyemanage.work",
    "api-server": "rustdesk.eyemanage.work:21114",
    "verification-method": "use-temporary-password",
    "key": "…",
    "relay-server": "rustdesk.eyemanage.work",
    "hide-network-settings": "Y",
    "hide-server-settings": "Y",
    "hide-proxy-settings": "Y",
    "hide-websocket-settings": "Y",
    "disable-change-permanent-password": "Y",
    "register-device": "N"
  },
  "default-settings": { "verification-method": "use-temporary-password" }
}
```

(plus de `enable-*`-, `access-mode`- en `enable-lan-discovery`-regels die rdgen altijd zet).
`api-server` staat er nog in, maar wordt door `register-device=N` genegeerd
(`src/common.rs:1270-1273`).
Op de client: Instellingen heeft geen tab Netwerk, onder Beveiliging is "Eenmalig wachtwoord"
vast gekozen en grijs, en het hoofdscherm toont alleen ID + eenmalig wachtwoord.

## 5. Welke builds zijn gesigneerd

Alleen *Windows 64Bit* via `generator-windows.yml` (Azure Artifact Signing) en macOS na
`macos/sign-notarize.sh`. **Ongesigneerd** blijven:
- *Windows 32Bit* (`generator-windows-x86.yml`): geen Azure-stappen, alleen de oude
  `SIGN_BASE_URL`-route, die wij niet inrichten;
- elke build waarbij het formulierveld `sh_secret_field` gelijk is aan `SH_SECRET`
  (`views.py:136-137`): die gaat naar `sh-generator-windows.yml`, ook zonder Azure-stappen.
  Daarom `SH_SECRET` altijd een lange willekeurige waarde en het veld leeg laten.
Deze builds niet aan klanten uitleveren.
