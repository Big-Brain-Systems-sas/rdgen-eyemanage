# EyeManage Support: eigen RustDesk-client via rdgen

DT-66666-26. Deze map hoort bij onze publieke fork
[Big-Brain-Systems-sas/rdgen-eyemanage](https://github.com/Big-Brain-Systems-sas/rdgen-eyemanage)
(fork van bryangerlach/rdgen, GPL-3.0). rdgen is een Django-webapp die met een formulier een
GitHub Actions-workflow in deze fork start; die bouwt een RustDesk-client met onze vaste
instellingen en levert hem terug aan de webapp.

| Bestand | Wat |
|---|---|
| `PRESET.md` | wat je in het rdgen-formulier invult, met bewijs per sleutel uit de RustDesk-bron |
| `deploy/compose.yml` | rdgen-container op appl1, alleen op 100.64.0.6:21130 |
| `deploy/rdgen.env.example` | alle omgevingsvariabelen die rdgen leest (zonder geheimen) |
| `deploy/Caddyfile.rdgen` | siteblok voor web1: basic-auth op de UI, runner-paden open |
| `macos/sign-notarize.sh` | rdgen-dmg op mac-studio hersigneren, notariseren, stapelen |
| `macos/Release.entitlements` | entitlements uit RustDesk 1.5.3 |
| `tools/gen-config-key.py` | maakt het ed25519-sleutelpaar waarmee rdgen `custom_.txt` ondertekent |
| `web1/fetch-support-release.sh` + `.service` + `.timer` | haalt elke 15 min de laatste gepubliceerde release naar `help.eyemanage.work/downloads/` |
| `web1/index.html` + `index.css` + `index.js` | statische downloadpagina (Windows/Mac, versie uit `versie.json`), zonder inline script |

Wat in de workflows is aangepast (t.o.v. upstream):
- alle runtime-downloads van patches (`allowCustom.py`, `forcePresetPassword.py`, …) en de
  printer-adapter komen uit **deze fork, branch master**, niet meer uit bryangerlach/rdgen;
- `generator-windows.yml` signeert met **Azure Artifact Signing** via OIDC: eerst de losse
  exe/dll's vóór het inpakken, daarna `rustdesk.exe` (zelfuitpakkend) en de msi, en controleert
  daarna met `Get-AuthenticodeSignature` dat alles `Valid` is (anders faalt de build).
  Repo-variabele `AZURE_SIGN=false` zet de oude `SIGN_BASE_URL`-route terug. Zonder msi faalt
  de build (de msi installeert de dienst);
- `docker-build.yml` draait alleen nog handmatig (geen image-push vanuit de fork);
- `.github/patches/allowCustom.py` laat de handtekeningcontrole van RustDesk op `custom_.txt`
  **staan** en vervangt alleen de ingebouwde sleutel door repo-variabele `CONFIG_PUBKEY`;
  ontbreekt of klopt die niet, dan faalt de build (alle generator-workflows);
- `.github/patches/failClosed.py` (Windows en macOS, direct na `allowCustom.py`): zonder
  geldige, door ons ondertekende `custom_.txt` start de client **niet** (fail-closed, PRESET
  *Hoe rdgen de instellingen doorgeeft*);
- `.github/patches/noExeNameConfig.py` (Windows en macOS, direct na `failClosed.py`): server en
  sleutel komen **alleen** uit `custom_.txt`, nooit uit de exe-naam, `RUSTDESK_APPNAME`, een
  configstring of oude registerwaarden (zie *Risico's open paden*);
- `generator-windows.yml` zet na het signeren én na de upload naar rdgen de installers klaar als
  artifact; de aparte job **`release-windows`** (alleen die job heeft `contents: write`) maakt
  daar een **draft release** `support-<versie>-<run>-<poging>` van met
  `EyeManageSupport-install.exe`, `EyeManageSupport.msi` en `SHA256SUMS` (tekstformaat,
  gecontroleerd). Alleen als de app-naam `EyeManageSupport` is en Azure-signing aan staat.
  De upload naar rdgen hangt niet van de release af.

Hoe een build bij de klant komt:
rdgen-formulier → Windows-build (Azure-gesigneerd) → draft release → macOS-build →
`sign-notarize.sh --release <tag>` op mac-studio (dmg erbij, publiceren) → web1 haalt de
gepubliceerde release binnen 15 min op → `https://help.eyemanage.work/downloads/`.

Wat in de webapp is aangepast: rdgen **ondertekent** de instellingen (`custom_.txt`) met een
eigen ed25519-sleutel (`RDGEN_CONFIG_SIGNING_KEY_FILE`, PRESET *Hoe rdgen de instellingen
doorgeeft*); zonder sleutel weigert rdgen elke build. De publieke runner-paden zijn aan één lopende build gekoppeld
(uploadtoken per build, zip alleen tijdens de build, cleanzip op de vastgelegde zip-naam),
zie *Risico's open paden*. Nieuwe migratie `rdgenerator/migrations/0003_…`; die draait bij
`docker compose up --build` vanzelf (`Dockerfile`: `manage.py migrate`).

## Runbook (Richard)

Volgorde aanhouden. Hostnaam van de webapp in dit runbook: `rdgen.eyemanage.work`.

### 0. Branch in de fork naar master

De workflows draaien op `GHBRANCH=master`, de patches worden van master gedownload en de
environment `rustdesk-release` (stap 7) laat alleen master toe. Dus eerst
`eyemanage-support-66666-26` in de fork naar `master` mergen (PR binnen de fork, base = master
van **rdgen-eyemanage**, niet bryangerlach/rdgen).

### 1. DNS-record

TransIP, zone `eyemanage.work`: A-record `rdgen` → **91.99.108.210** (publiek IP van web1).
Niet 100.64.0.3: de GitHub-runners moeten de webapp kunnen bereiken. Het antwoord gaat via
Tailscale terug naar appl1; die asymmetrische route is in orde.

### 2. Caddy op web1

1. `caddy hash-password` → hash; gebruikersnaam + wachtwoord in Bitwarden.
2. Blok uit `deploy/Caddyfile.rdgen` toevoegen aan `/etc/caddy/Caddyfile`, `<gebruiker>` en
   `<bcrypt-hash…>` invullen. **Geen** `bind 100.64.0.3` (publieke site, zoals upload).
3. `caddy validate --config /etc/caddy/Caddyfile && systemctl reload caddy`.

Open zonder wachtwoord blijven alleen `GET /get_zip`, `GET /get_png`, `POST /cleanzip`,
`POST /save_custom_client`; motivatie per pad staat in de kop van `Caddyfile.rdgen`.
`/startgh` en `/creategh` geven 404; al het andere (formulier, `/download`, `/api/*`) vraagt
basic-auth.

### 3. Headscale-ACL

In de bestaande regel web1 → application1 (waar nu `:21114` voor rdpanel staat) poort
**21130/tcp** toevoegen, bv. `"dst": ["application1:21114,21130"]` (aliasnamen zoals in de
huidige policy). Policy herladen. Controle vanaf web1: `curl -sI http://100.64.0.6:21130/`
→ `HTTP/1.1 200` (na stap 4).

### 4. rdgen op appl1

```bash
cd /opt && git clone https://github.com/Big-Brain-Systems-sas/rdgen-eyemanage.git
cd /opt/rdgen-eyemanage/eyemanage/deploy
mkdir -p data/exe data/png data/temp_zips && chown -R 1000:1000 data
cp rdgen.env.example rdgen.env && chmod 600 rdgen.env   # invullen, zie stap 5 en 6
docker compose build
# Config-sleutel (eenmalig): private sleutel blijft op appl1, publieke sleutel naar stap 6.
mkdir -p secrets && chown 1000:1000 secrets && chmod 700 secrets
docker run --rm --user 1000:1000 --entrypoint python \
  -v "$PWD/../tools:/tools:ro" -v "$PWD/secrets:/out" \
  rdgen-eyemanage:local /tools/gen-config-key.py /out/config-signing.key
#   → drukt alleen de PUBLIEKE sleutel af (base64, 44 tekens): wordt CONFIG_PUBKEY in stap 6
chmod 400 secrets/config-signing.key
docker compose up -d
docker compose ps        # healthy
curl -sI http://100.64.0.6:21130/ | head -1
```

Waarden in `rdgen.env`: `SECRET_KEY`, `ZIP_PASSWORD` en `SH_SECRET` elk een eigen lange
willekeurige string (Bitwarden). **`SH_SECRET` nooit leeg**: dan gaat elke Windows-build naar
`sh-generator-windows.yml`, die géén Azure-signing heeft. `GHBEARER` uit stap 5.
Bijwerken later: `git pull && docker compose up -d --build`.

**Config-sleutel bewaren:** de inhoud van `secrets/config-signing.key` als back-up in Bitwarden
(BWS), naam bv. `rdgen_config_signing_key`; niet in git (`deploy/.gitignore`), niet in
`rdgen.env`. Kwijt = nieuw sleutelpaar, nieuwe `CONFIG_PUBKEY` en **alle clients opnieuw
bouwen en uitrollen**: bestaande clients accepteren alleen de oude sleutel. Gelekt = hetzelfde,
want met de private sleutel kan iemand een `custom_.txt` maken die onze client accepteert.
Controle: `docker compose logs rdgen | grep -i "Build refused"` is leeg; een build zonder
sleutel geeft op de site *Config signing key missing or invalid*.

Vangnet voor achtergebleven instellingen-zips (bv. een build die nooit startte), als
`/etc/cron.d/rdgen-temp-zips`:

```
17 * * * * root find /opt/rdgen-eyemanage/eyemanage/deploy/data/temp_zips -maxdepth 1 -name 'secrets_*.zip' -mmin +180 -delete
```

Controle via web1: `https://rdgen.eyemanage.work/` vraagt om wachtwoord;
`curl -s -o /dev/null -w '%{http_code}\n' 'https://rdgen.eyemanage.work/get_png?filename=x&uuid=x'`
geeft 403 (open pad, geen 401).

### 5. GitHub fine-grained PAT

github.com → Settings → Developer settings → Fine-grained tokens → Generate:
- Resource owner: **Big-Brain-Systems-sas** (de org moet fine-grained tokens toestaan; mogelijk
  moet een org-owner hem goedkeuren);
- Repository access: *Only select repositories* → `rdgen-eyemanage`;
- Repository permissions: **Actions: Read and write** (workflow starten en run-status lezen),
  Metadata: Read (automatisch). Verder niets;
- Vervaldatum zetten en in de agenda; waarde in Bitwarden en als `GHBEARER` in `rdgen.env`.

### 6. Secrets en variabelen in de fork

Settings → Secrets and variables → Actions:

| Soort | Naam | Waarde |
|---|---|---|
| Secret | `GENURL` | `https://rdgen.eyemanage.work` (gelijk aan `GENURL` in `rdgen.env`) |
| Secret | `ZIP_PASSWORD` | gelijk aan `ZIP_PASSWORD` in `rdgen.env` |
| Variable (**verplicht**) | `CONFIG_PUBKEY` | publieke sleutel uit stap 4 (base64, 32 bytes). Ontbreekt hij, dan faalt elke build in stap *allow custom.txt* |
| Variable (optioneel) | `AZURE_SIGN_PROFILE` | alleen als je een apart certificaatprofiel wilt; standaard `EyeManageStation` (uit `station-azure-sign.json` in EyeManage) |
| Variable (alleen noodgeval) | `AZURE_SIGN` | `false` = terug naar ongesigneerd/`SIGN_BASE_URL`; niet zetten = Azure |

Niet nodig: `SIGN_BASE_URL`, `SIGN_API_KEY`, `MACOS_P12_BASE64`/`MACOS_P12_PASSWORD`
(macOS signeren we zelf op mac-studio), `ANDROID_SIGNING_KEY`.

### 7. GitHub-environment `rustdesk-release`

Settings → Environments → New environment → `rustdesk-release`:
- Deployment branches and tags: *Selected branches and tags* → branch **`master`**;
- geen required reviewers (anders wacht elke build op een handmatige goedkeuring); geen
  environment-secrets nodig.

### 8. Azure federated credential

Entra ID → App registrations → app met client-id `505ac203-9e7c-4bb2-a90f-5f77fe01ca32`
(dezelfde als Station) → Certificates & secrets → Federated credentials → Add credential →
scenario *Other issuer*:
- Issuer: `https://token.actions.githubusercontent.com`
- Subject identifier: **`repo:Big-Brain-Systems-sas@321099669/rdgen-eyemanage@1483691597:environment:rustdesk-release`**
- Audience: `api://AzureADTokenExchange`
- Naam bv. `rdgen-eyemanage-rustdesk-release`.

Het subject heeft het id-formaat (`use_immutable_subject: true`, opgevraagd met
`gh api repos/Big-Brain-Systems-sas/rdgen-eyemanage/actions/oidc/customization/sub`: org-id
321099669, repo-id 1483691597). Entra kent geen jokertekens; daarom de environment.
De app heeft de rol *Artifact Signing Certificate Profile Signer* al op profiel
`EyeManageStation` (Station gebruikt hem). Kies je in stap 6 een ander profiel, geef de app daar
dezelfde rol.

### 9. Actions inschakelen in de fork

Repo → tab **Actions**. GitHub zet workflows in een fork standaard uit; klik *I understand my
workflows, go ahead and enable them*. Controleer dat `Custom Windows Client Generator` en
`Custom macOS Client Generator` niet apart op *disabled* staan.

### 10. Eerste build

1. `https://rdgen.eyemanage.work/` → formulier invullen volgens **`PRESET.md`**, platform
   *Windows 64Bit*, *Name for EXE file* `EyeManageSupport-install`. Override-tekstvak uit
   PRESET §2 plakken, `<HBBS_PUBLIC_KEY>` vervangen (Bitwarden, `id_ed25519.pub` van hbbs).
2. De wachtpagina linkt naar de GitHub-run. Duur ≈ 45-60 min. In de run moeten de stappen
   *Verify inner signatures* en *Verify installer signatures* alleen `Valid` tonen met
   `Big Brain Systems` als subject.
   Stap *allow custom.txt* meldt `config public key set at src/common.rs:<regel>`. Aan het eind
   maakt job *Draft release EyeManage Support* een **draft release**
   `support-<versie>-<run>-<poging>` in de fork (tab Releases; de tag staat als notice in de
   run). Die is nog niet zichtbaar voor web1. Een herhaalde run (*Re-run*) krijgt een nieuwe
   tag (`-2`, `-3`, …): elke poging heeft eigen, nieuw gesigneerde installers en wordt nooit in
   de draft van een eerdere, mogelijk half gevulde poging geschoven. Oude drafts zie je alleen
   als beheerder; verwijder ze in de tab Releases.
3. Download `EyeManageSupport-install.exe` en `.msi` van de resultaatpagina (voor de test).
4. Zelfde formulier, platform *macOS*, *Name for EXE file* `EyeManageSupport`. Resultaat:
   `EyeManageSupport-x86_64.dmg` en `EyeManageSupport-aarch64.dmg` (nog niet notarized).
   Voor de release gebruiken we alleen de **aarch64** (Apple-chip).
5. Testen op een schone Windows-machine: MSI installeren → `sc query EyeManageSupport` draait;
   app toont alleen ID + eenmalig wachtwoord; Instellingen heeft geen tab Netwerk. Ook de exe
   (`EyeManageSupport-install.exe`) op een tweede machine doorlopen. De klant ziet overal
   `EyeManageSupport` (zonder spatie, PRESET §1).

### 11. macOS hersigneren op mac-studio en release publiceren

Eenmalig op mac-studio:
1. `git clone https://github.com/Big-Brain-Systems-sas/rdgen-eyemanage.git ~/rdgen-eyemanage`.
2. **gh installeren** (er is geen Homebrew): `gh_<versie>_macOS_universal.pkg` van
   <https://github.com/cli/cli/releases> downloaden en `sudo installer -pkg gh_*.pkg -target /`
   (installeert in `/usr/local/bin/gh`). Controle: `gh --version`.
3. **Token voor releases**: github.com → Fine-grained tokens → Resource owner
   Big-Brain-Systems-sas, *Only select repositories* → `rdgen-eyemanage`, Repository permissions
   **Contents: Read and write** (Metadata: Read automatisch), verder niets; vervaldatum in de
   agenda, waarde in Bitwarden. Op mac-studio:
   `gh auth login --hostname github.com --with-token < ~/signing/gh-release-token && rm ~/signing/gh-release-token`
   (token via een bestand, niet op de opdrachtregel). Controle: `gh auth status`.

Per build (tag uit stap 10.2):

```bash
scp EyeManageSupport-aarch64.dmg mac-studio:~/rdgen-in/
ssh mac-studio 'cd ~/rdgen-eyemanage && git pull -q && \
  bash eyemanage/macos/sign-notarize.sh ~/rdgen-in/EyeManageSupport-aarch64.dmg ~/rdgen-out --release support-<versie>-<run>-<poging>'
```

Met `--release` controleert het script vóór het signeren dat gh er is en ingelogd is, dat de
tag als **draft** bestaat en dat de exe, msi en `SHA256SUMS` erin staan; anders stopt het met
een instructie. Na notarisatie voegt het `EyeManageSupport.dmg` toe, werkt `SHA256SUMS` bij en
publiceert de release (`gh release edit --draft=false --latest`). Zonder `--release` werkt het
script als vroeger (alleen signeren; de dmg haal je dan zelf op met `scp`). Het script ontgrendelt de keychain zelf in dezelfde SSH-sessie
(anders `errSecInternalComponent`), controleert dat `Contents/Resources/custom_.txt` er met
de preset in zit, signeert binnen → buiten met hardened runtime + timestamp, maakt een nieuwe
dmg, notariseert (`notarytool --keychain-profile station-notary`), staplet en eindigt met
`spctl` = *accepted, source=Notarized Developer ID*. Elke afwijking = exit ≠ 0.

### 12. Downloadpagina op web1 (help.eyemanage.work/downloads)

Eenmalig op web1 (als root; de repo hoeft er niet te staan, alleen de bestanden uit
`eyemanage/web1/`):

```bash
useradd --system --no-create-home --shell /usr/sbin/nologin supportdl
install -d -o supportdl -g supportdl -m 0755 /opt/www-html/help.eyemanage.work/downloads
install -o root -g root -m 0755 fetch-support-release.sh /usr/local/bin/fetch-support-release.sh
install -o root -g root -m 0644 fetch-support-release.service fetch-support-release.timer /etc/systemd/system/
install -o root -g root -m 0644 index.html index.css index.js /opt/www-html/help.eyemanage.work/downloads/
systemctl daemon-reload
systemd-analyze security fetch-support-release.service   # verwacht: "OK" of beter (lage score)
systemctl start fetch-support-release.service && journalctl -u fetch-support-release -n 20 --no-pager
systemctl enable --now fetch-support-release.timer
```

De service draait met o.a. `ProtectSystem=strict`, `SystemCallFilter=@system-service`,
`SystemCallArchitectures=native`, `RestrictNamespaces=yes`, `ProtectKernelLogs/Clock/Hostname`.
`systemd-analyze security` toont per optie wat aan staat; de eerste handmatige `systemctl start`
bewijst dat curl, python3, sha256sum en flock er onder werken. Zie je in de journal
`Operation not permitted` of `Bad system call`, dan blokkeert de filter iets: tijdelijk
`SystemCallFilter=` in een override (`systemctl edit fetch-support-release`) leeg zetten en de
melding doorgeven. (Lokaal getest onder `systemd-run` met dezelfde opties: script, echte curl
naar api.github.com, python3, sha256sum en flock werken.)

- Vereist op web1: `curl`, `python3`, `sha256sum`, `flock` (util-linux).
- `supportdl` heeft alleen schrijfrecht op de downloadmap (eigenaar, plus `ReadWritePaths` en
  `ProtectSystem=strict` in de service). `index.html` is van root; het script raakt hem niet.
- Zolang er geen gepubliceerde release is, meldt de log *geen gepubliceerde release met tag
  support-\** en blijft de map leeg; dat is goed. Een release zonder dmg, met een checksum die
  niet klopt, een `SHA256SUMS`-regel in een ander formaat dan `<sha256>  <naam>` / `<sha256> *<naam>`,
  of een download-URL buiten `https://github.com/<repo>/releases/download/<tag>/` wordt
  overgeslagen: de vorige versie blijft staan. curl draait met `--proto '=https' --proto-redir '=https'`.
- Archief: `downloads/archief/<tag>/` (laatste 5).

**Caddy op web1:** onbekend of `help.eyemanage.work` al een `file_server` heeft; dat blok niet
blind overschrijven. Nodig binnen het bestaande siteblok van `help.eyemanage.work`:

```caddy
handle_path /downloads/* {
    root * /opt/www-html/help.eyemanage.work/downloads
    header {
        Content-Security-Policy "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        X-Content-Type-Options nosniff
        Referrer-Policy no-referrer
    }
    @bin path *.exe *.msi *.dmg
    header @bin Content-Disposition attachment
    header @bin Cache-Control "no-cache"
    header /versie.json Cache-Control "no-store"
    file_server {
        # .fetch.lock en de tijdelijke mappen .incoming.* van het ophaalscript
        hide .*
    }
}
redir /downloads /downloads/ 308
```

`handle_path` haalt `/downloads` van het pad af, zodat `root` naar de map zelf wijst. Staat
`help.eyemanage.work` al met `root /opt/www-html/help.eyemanage.work` en een `file_server`,
dan werkt `/downloads/` ook zonder dit blok, maar zet de `header`-regels en `hide .*` er dan
wel bij. `frame-ancestors` werkt alleen als header (niet in de meta-CSP van `index.html`). `caddy validate` en
`systemctl reload caddy`. Controle: `curl -sI https://help.eyemanage.work/downloads/EyeManageSupport.msi`
→ 200 met `Content-Disposition: attachment` en `X-Content-Type-Options: nosniff`;
`curl -s -o /dev/null -w '%{http_code}\n' https://help.eyemanage.work/downloads/.fetch.lock` → 404.

Na een geslaagde release de builds op appl1 opruimen (`data/exe/<uuid>/`).

### 13. Open punt server: relay op hostnaam

`/opt/rustdesk/rdpanel.env` op appl1 heeft `RELAY=91.99.70.214`. hbbs geeft dat adres aan
clients door als relay. Advies: `RELAY=rustdesk.eyemanage.work` (DNS-record wijst al naar
appl1), daarna `docker compose up -d` in `/opt/rustdesk`. Bestaande clients blijven werken (zelfde
machine, zelfde poort 21117); bij een serververhuizing hoeft dan alleen DNS om. De EyeManage
Support-client gebruikt de hostnaam al via `relay-server` in de override (PRESET §2),
ongeacht deze instelling; voor de clients van onze eigen medewerkers geldt de serverwaarde.

## Risico's open paden

De runners hebben geen inloggegevens, dus vier paden staan zonder basic-auth open
(`deploy/Caddyfile.rdgen`). Wat er nu tegen misbruik staat (`rdgenerator/views.py`):

| Pad | Bescherming | Restrisico |
|---|---|---|
| `GET /get_zip` | alleen de zip-naam van een build die loopt (niet afgerond, < 12 uur oud); naam is willekeurig (`secrets_<uuid4>.zip`); inhoud AES met `ZIP_PASSWORD` | wie binnen dat venster de naam raadt, krijgt alleen versleutelde data |
| `GET /get_png` | uuid- en bestandsnaamcontrole (`_safe_parts`) | iconen van een build zijn op te halen met uuid + naam; geen geheimen |
| `POST /cleanzip` | uuid moet een geldige uuid zijn; verwijdert alleen de zip die bij die build is vastgelegd | wie een lopende uuid kent, kan de zip te vroeg weghalen: build faalt, geen lek |
| `POST /save_custom_client` | `Authorization: Bearer <token>`: per build een willekeurig token, alleen als hash opgeslagen, aan de runner gegeven binnen de versleutelde zip; alleen tijdens een lopende build; Caddy: POST en max. 300 MB | wie `ZIP_PASSWORD` én een lopende zip heeft, kan een bestand voor die build uploaden. Daarom `ZIP_PASSWORD` behandelen als geheim (Bitwarden), niet hergebruiken |

**Eigen `custom_.txt` (misbruik van de client) is dicht.** De client controleert de
handtekening op `custom_.txt` tegen onze publieke sleutel (`CONFIG_PUBKEY`, ingebakken bij de
build). Een zelfgemaakte of gewijzigde `custom_.txt` naast de exe of in de app-bundel (bv.
met een andere server, uitgaande verbindingen of een vast wachtwoord) wordt niet toegepast,
en door de fail-closed-patch **start de client dan helemaal niet** (ook niet als dienst); dat
geldt ook als `custom_.txt` is verwijderd. Wie de private sleutel op appl1 heeft, kan wel een
geldige config maken; zie *Config-sleutel bewaren* in stap 4.

Wat fail-closed in de praktijk betekent:
- Melding en log: bij een start door een persoon (dubbelklik, installer) een venster *"EyeManageSupport
  kan niet starten … Installeer EyeManageSupport opnieuw!"*; bij `--service`, `--server`,
  `--tray`, `--cm` alleen de log. Omdat de app-naam pas uit de config komt, staat die log in de
  **RustDesk**-logmap (Windows: `%APPDATA%\RustDesk\log\`, voor de dienst
  `C:\Windows\ServiceProfiles\LocalService\AppData\Roaming\RustDesk\log\`; macOS:
  `~/Library/Logs/RustDesk/`, voor de daemon `/var/root/Library/Logs/RustDesk/`), regel `Fail-closed: custom client config missing or invalid`.
- Exitcode 78. De Windows-dienst en de macOS-daemon (launchd, KeepAlive) proberen het
  telkens opnieuw; dat blijft falen tot er een geldige installatie staat.
- Verwijderen via de MSI (Programma's en onderdelen) werkt altijd; verwijderen via
  `EyeManageSupport.exe --uninstall` niet als `custom_.txt` weg of ongeldig is. Gebruik voor
  uitrol en verwijderen dus bij voorkeur de MSI.
- **Server via de exe-naam: dicht (besluit Richard, `noExeNameConfig.py`).** Upstream leest
  RustDesk op Windows host, key, api en relay uit de **naam van de exe** (bv.
  `EyeManageSupport-host=evil.example,key=K.exe`), uit omgevingsvariabele `RUSTDESK_APPNAME`
  (die de zelfuitpakker op zijn eigen bestandsnaam zet), of uit een configstring na `--` in de
  naam, die zelfs **ongesigneerd** wordt geaccepteerd (`src/custom_server.rs:24-42`, `:85-100`).
  Die waarde won van de override uit `custom_.txt`, zonder beheerdersrecht: een hernoemde
  installer volstond voor een door Big Brain Systems gesigneerde client die met de server van
  een aanvaller praat. De patch zet de bron dicht:
  - `get_custom_server_from_string()` (`src/custom_server.rs:44`) geeft in de build altijd een
    fout. Daarmee vallen ook `--config <string>` (`src/core_main.rs:489-506`) en het hulpprogramma
    `naming` weg. De upstream-unittests (cfg(test)) parsen nog wel;
  - `get_license_from_exe_name()` (`src/platform/windows.rs:2174`) geeft altijd een fout en
    leest exe-naam en `RUSTDESK_APPNAME` niet meer. Alle aanroepers krijgen dus niets:
    `get_rendezvous_server`, `get_custom_rendezvous_server`, `get_api_server_`, `get_key`
    (`src/common.rs:797`, `:1255`, `:1289`, `:2160`), `bootstrap()` (de enige plek die
    `EXE_RENDEZVOUS_SERVER` zet, `windows.rs:2212-2213`; die blijft leeg en hbb_common valt
    terug op de config) en het Over-scherm (`src/ui_interface.rs:151`);
  - `windows::get_license()` (`windows.rs:4217`, gebruikt door `install_me` `:1737` om
    server/key in de config te schrijven) geeft `None`, ook geen terugval op oude
    registerwaarden `Key`/`Host`/`Api`.

  Ongewijzigd: de app-naam (uit `custom_.txt`), de installatie bij een bestandsnaam op
  `install.exe` (`common::is_setup`, `src/common.rs:1249`, leest alleen het achtervoegsel) en de
  zelfuitpakker. Voor onze eigen bestandsnamen gaf de parser upstream al een fout, dus voor een
  normale installatie verandert er niets. macOS en Linux hebben geen eigen variant van deze
  route; de gedeelde parser is ook daar dicht.
- **Ingebouwd updatepad levert een client die niet start.** Het updatepad van RustDesk zet
  `custom.txt` klaar (zonder underscore: `src/platform/windows.rs:2117` en `:3929`), terwijl
  onze client `custom_.txt` leest. Een auto-update via dat pad levert daardoor een client op
  zonder geldige config, en die start door fail-closed niet. **Updates altijd via onze MSI of
  exe** (nieuwe build, zelfde installatiemap), nooit via de update-functie in de client.

**Releases.** Alleen job *release-windows* heeft `contents: write`; die bouwt niets, krijgt
geen secrets en geen Azure-toegang, en zet alleen de artifacts van de build-job in een draft.
De build-job zelf heeft `contents: read` (plus `id-token: write` voor Azure). Wat de jobs
draaien staat op master (branch protection hieronder). Het mac-token in stap 11 mag alleen releases/inhoud van deze fork schrijven. web1
leest zonder token en neemt alleen een gepubliceerde (geen draft) release met alle vier
bestanden en kloppende `SHA256SUMS`.

Overige maatregelen:
- **Cron op appl1** (stap 4) ruimt zips ouder dan 3 uur op, ook als `cleanzip` nooit kwam.
- **Branch protection op `master` van de fork** (Settings → Rules → Rulesets, branch `master`):
  pull request verplicht, geen force-push, geen verwijderen, alleen Richard mag bypassen. Reden:
  wat op master staat (workflows én `.github/patches/`, die elke build van master downloadt) draait
  in environment `rustdesk-release` en mag via OIDC met ons certificaat signeren. Push op master =
  willekeurige code signeren als Big Brain Systems.
- De uploads naar `save_custom_client` in `generator-windows.yml` en `generator-macos.yml`
  gebruiken `curl --fail-with-body`: een geweigerde upload (bv. 403, ongeldig token) maakt de job
  rood, met de foutmelding van rdgen in het log. De overige generator-workflows (x86, linux,
  android, sh) hebben dat niet; die gebruiken we niet.
- Ongesigneerde routes (`generator-windows-x86.yml`, `sh-generator-windows.yml`) niet aan
  klanten uitleveren (PRESET §5).

## Onderhoud

- **Upstream bijwerken:** `git remote add upstream https://github.com/bryangerlach/rdgen.git`,
  `git fetch upstream && git merge upstream/master` op een branch; let op nieuwe
  `raw.githubusercontent.com/bryangerlach/...`-verwijzingen (`grep -rn bryangerlach .github`)
  en op wijzigingen in `.github/patches/` (die komen in elke build).
- **RustDesk-versie:** het formulier biedt 1.5.3/1.5.1/1.5.0/nightly (`rdgenerator/forms.py:23`).
  Nieuwe versie = eerst testbuild en PRESET-sleutels nalopen (sleutels staan in
  `libs/base/src/config/keys.rs`). Daarnaast bij elke nieuwe versie:
  - `allowCustom.py` en `failClosed.py` falen hard als de bron is veranderd (patroon niet
    precies één keer gevonden). Dan in de nieuwe bron nakijken: `load_custom_client()` en
    `read_custom_client()` in `src/common.rs` (nog steeds `get_rs_pk(KEY)` + `sign::verify`,
    vier foutpaden), en de aanroepen in `src/core_main.rs`, `src/service.rs` en
    `src/flutter_ffi.rs`; daarna de patch bijwerken.
  - Nieuwe ingangen zoeken: `grep -rn "load_custom_client\|read_custom_client\|fn main" src`
    en `grep -n "\[\[bin\]\]" -A2 Cargo.toml`. Elk nieuw programma of `main` dat RustDesk
    draait zonder `core_main()` moet ook `enforce_custom_client` krijgen.
  - Controleren dat de exe-installatie (`install_me`/`copy_raw_cmd` in
    `src/platform/windows.rs`) nog de hele map kopieert en dat `res/msi/preprocess.py` nog
    alle bestanden uit de distributiemap opneemt; anders start de geïnstalleerde client niet.
  - `noExeNameConfig.py` faalt hard als `get_custom_server_from_string`,
    `get_license_from_exe_name` of `windows::get_license` is veranderd. Daarnaast zoeken naar
    nieuwe lezers van naam-/omgevingsconfig: `grep -rn "get_custom_server\|get_license\|EXE_RENDEZVOUS_SERVER\|RUSTDESK_APPNAME\|PORTABLE_APPNAME" src libs`
    (en `EXE_RENDEZVOUS_SERVER` in hbb_common). Elke nieuwe plek die server of key uit iets
    anders dan de config haalt, moet mee in de patch.
  - Testbuild: hernoem de installer naar `EyeManageSupport-host=example.invalid,key=x-install.exe`
    en start hem: de client moet gewoon `rustdesk.eyemanage.work` gebruiken.
  - Testbuild: zonder `custom_.txt` moet de client weigeren (venster + exitcode 78), met de
    echte `custom_.txt` normaal starten, ook na installatie (dienst draait).
