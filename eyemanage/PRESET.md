# EyeManage Support: instellingen-preset voor rdgen

Dit is de vaste invulling van het rdgen-formulier voor de client **EyeManage Support**
(DT-66666-26). Eén build per platform: eerst *Windows 64Bit*, daarna *macOS*, met
dezelfde waarden (alleen `Name for EXE file` verschilt, zie §1).

Bron van de bewijsregels: RustDesk **tag 1.5.3** (de versie die rdgen standaard bouwt,
`rdgenerator/forms.py:23`), submodule `libs/hbb_common` op `fae47e0`. Paden hieronder
zijn relatief aan de RustDesk-repo; `hbb_common/…` = `libs/hbb_common/src/…`.
Regels in rdgen zelf: `rdgenerator/views.py` in deze repo.

## Hoe rdgen de instellingen doorgeeft

- rdgen bouwt een JSON-object, base64-codeert het en de workflow schrijft het als
  `custom_.txt` naast de exe (Windows, step *Create custom.txt file*) of in
  `Contents/Resources/custom_.txt` (macOS, step *Embed custom config into the .app bundle*).
- De client leest dat bij het opstarten in `load_custom_client()` / `read_custom_client()`
  (`src/common.rs:2509-2521`, `:2607`). RustDesk eist daar een handtekening van RustDesk zelf
  (`src/common.rs:2612`); de patch `.github/patches/allowCustom.py` haalt die controle weg en
  hernoemt het bestand naar `custom_.txt`. rdgen ondertekent dus niets met een eigen sleutel:
  het patcht de bron.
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
- rdgen-formulier → JSON: `rdgenerator/views.py:201-321`. Velden die het formulier niet heeft,
  gaan via het tekstvak **Override settings** (`overrideManual`): elke regel `sleutel=waarde`
  komt in `override-settings`, behalve de "hard"-sleutels die naar top-level gaan
  (`views.py:294-321`). Een regel daar overschrijft ook wat het formulier eerder zette.

## 1. Formuliervelden

| Formulierveld | Waarde | Wordt in custom_.txt / build | Bewijs |
|---|---|---|---|
| Platform | `Windows 64Bit` (build 1), `macOS` (build 2) | kiest `generator-windows.yml` / `generator-macos.yml` | `views.py:330-341` |
| Self-hosted secret (`sh_secret_field`, als het formulier het toont) | **leeg laten** | gelijk aan `SH_SECRET` → `sh-generator-windows.yml`, die route heeft géén Azure-signing | `views.py:74-75`, `:331-333` |
| Version | `1.5.3` | git-tag van RustDesk die gebouwd wordt | `forms.py:23`, workflow step *Checkout source code* |
| Name for EXE file | Windows: `EyeManageSupport-install`; macOS: `EyeManageSupport` | bestandsnaam van exe/msi/dmg | `views.py:117` |
| Custom App Name | `EyeManage Support` (zie waarschuwing hieronder) | `app-name` (top-level) + productnaam in de build zonder spatie: `EyeManageSupport` | `views.py:116`, `:209-210`; `src/common.rs:2628` |
| Connection direction | `Incoming Only` | `conn-type=incoming` (top-level) | `views.py:203-204`; `hbb_common/config.rs:2870` (`is_incoming_only`) |
| Disable Installation | `No, enable installation` | geen `disable-installation` | `views.py:205-206`; `hbb_common/config.rs:2917` |
| Disable Settings | `No, enable settings` | geen `disable-settings` (we verbergen alleen het netwerkdeel, §2) | `views.py:207-208` |
| Host | `rustdesk.eyemanage.work` | ingebakken als standaardserver (sed op `rs-ny.rustdesk.com`) én `override-settings.custom-rendezvous-server` | workflow step *set server, serverPort, key, and apiserver*; `views.py:287-288`; `hbb_common/config.rs:116` |
| Port | leeg (= `21116`) | rendezvous 21116, relay 21117, ws 21118/21119 | `views.py:99-100`, workflow zelfde step |
| Key | `<HBBS_PUBLIC_KEY>`: inhoud van `id_ed25519.pub` van hbbs (vult Richard in, niet in git) | ingebakken als `RS_PUB_KEY` (sed) | `hbb_common/config.rs:117`; fallback `src/common.rs:2166-2176` |
| API Server | leeg | rdgen vult `rustdesk.eyemanage.work:21114` in `override-settings.api-server`; er draait daar niets (geen api-server, besluit) | `views.py:103-104`, `:289` |
| Custom URL for links / downloading new versions | leeg, of de downloadpagina zodra die bestaat | alleen linkteksten in de UI | workflow steps *change url / download link* |
| Company name | `Big Brain Systems` | productinfo exe/msi | workflow step *change company name* |
| Custom App Icon / Logo | EyeManage-icoon (PNG) indien gewenst | iconen | `views.py:162-183` |
| Password approve mode (`passApproveMode`) | `Accept sessions via password` | `override-settings.approve-mode=password` | `views.py:281`; `hbb_common/password_security.rs:77-86` |
| Verification method | `Use one-time password` | **alleen** `default-settings.verification-method` (klant kan dit wijzigen) → daarom ook in Override settings, zie §2 | `views.py:262` |
| Permanent password | leeg | geen preset-wachtwoord | `views.py:227-228` |
| Permissions / Enable … | rdgen-standaard (Custom, alles aan behalve *remote config modification*) | `override-settings.enable-*`, `allow-remote-config-modification=N` | `views.py:264-286`; `keys.rs:55`, `:289` |
| Hide connection window | uit | `allow-hide-cm=N` | `views.py:276-282` |
| Remove new version notification | aan (wij bepalen updates zelf) | sed in Flutter-UI | workflow step *removeNewVersionNotif* |

**Waarschuwing app-naam met spatie.** De productnaam in de build is altijd zonder spatie
(`EyeManageSupport`, `views.py:116`), maar `app-name` uit custom_.txt (met spatie) wordt de
runtime-naam (`src/common.rs:2628`) en die gebruikt Windows ongequote bij het zelf installeren
van de dienst: `sc create {app_name} binpath= …` (`src/platform/windows.rs:4101`, 1.5.3).
De MSI maakt de dienst onder de productnaam (`res/msi/Package/Components/RustDesk.wxs:18`).
Met een spatie kan het installeren vanuit de app (en de controle "dienst geïnstalleerd?")
dus misgaan. Advies: eerste build met `EyeManage Support`, op een testmachine zowel de MSI als
`EyeManageSupport-install.exe` doorlopen en `sc query` controleren; werkt de dienst niet, dan
`Custom App Name` = `EyeManageSupport`. Dat is een productkeuze voor Richard (open punt).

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

Al door rdgen zelf vast gezet (niets extra nodig): `custom-rendezvous-server`
(`views.py:288`), `api-server` (`:289`), `allow-remote-config-modification=N` (`:273`),
`hide-powered-by-me=Y` (`:225`).

Bewust **niet** in de preset (keuze voor Richard, zie README open punten):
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

Het gegenereerde JSON staat base64 in `custom_.txt`. Controle (zonder iets te wijzigen):

```bash
# Windows: custom_.txt staat in de uitgepakte map van de exe en in de MSI-installatiemap
base64 -d custom_.txt | python3 -m json.tool
# macOS
base64 -d "EyeManageSupport.app/Contents/Resources/custom_.txt" | python3 -m json.tool
```

Verwacht (key ingekort):

```json
{
  "conn-type": "incoming",
  "app-name": "EyeManage Support",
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
    "disable-change-permanent-password": "Y"
  },
  "default-settings": { "verification-method": "use-temporary-password" }
}
```

(plus de `enable-*`-, `access-mode`- en `enable-lan-discovery`-regels die rdgen altijd zet).
Op de client: Instellingen heeft geen tab Netwerk, onder Beveiliging is "Eenmalig wachtwoord"
vast gekozen en grijs, en het hoofdscherm toont alleen ID + eenmalig wachtwoord.
