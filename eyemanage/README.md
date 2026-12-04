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

Wat in de workflows is aangepast (t.o.v. upstream):
- alle runtime-downloads van patches (`allowCustom.py`, `forcePresetPassword.py`, …) en de
  printer-adapter komen uit **deze fork, branch master**, niet meer uit bryangerlach/rdgen;
- `generator-windows.yml` signeert met **Azure Artifact Signing** via OIDC: eerst de losse
  exe/dll's vóór het inpakken, daarna `rustdesk.exe` (zelfuitpakkend) en de msi, en controleert
  daarna met `Get-AuthenticodeSignature` dat alles `Valid` is (anders faalt de build).
  Repo-variabele `AZURE_SIGN=false` zet de oude `SIGN_BASE_URL`-route terug. Zonder msi faalt
  de build (de msi installeert de dienst);
- `docker-build.yml` draait alleen nog handmatig (geen image-push vanuit de fork).

Wat in de webapp is aangepast: de publieke runner-paden zijn aan één lopende build gekoppeld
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
docker compose up -d --build
docker compose ps        # healthy
curl -sI http://100.64.0.6:21130/ | head -1
```

Waarden in `rdgen.env`: `SECRET_KEY`, `ZIP_PASSWORD` en `SH_SECRET` elk een eigen lange
willekeurige string (Bitwarden). **`SH_SECRET` nooit leeg**: dan gaat elke Windows-build naar
`sh-generator-windows.yml`, die géén Azure-signing heeft. `GHBEARER` uit stap 5.
Bijwerken later: `git pull && docker compose up -d --build`.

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
3. Download `EyeManageSupport-install.exe` en `.msi` van de resultaatpagina.
4. Zelfde formulier, platform *macOS*, *Name for EXE file* `EyeManageSupport`. Resultaat:
   `EyeManageSupport-x86_64.dmg` en `EyeManageSupport-aarch64.dmg` (nog niet notarized).
5. Testen op een schone Windows-machine: MSI installeren → `sc query EyeManageSupport` draait;
   app toont alleen ID + eenmalig wachtwoord; Instellingen heeft geen tab Netwerk. Ook de exe
   (`EyeManageSupport-install.exe`) op een tweede machine doorlopen. De klant ziet overal
   `EyeManageSupport` (zonder spatie, PRESET §1).

### 11. macOS hersigneren op mac-studio

```bash
scp EyeManageSupport-*.dmg mac-studio:~/rdgen-in/
ssh mac-studio 'cd ~/rdgen-eyemanage && git pull -q && \
  for f in ~/rdgen-in/EyeManageSupport-*.dmg; do bash eyemanage/macos/sign-notarize.sh "$f" ~/rdgen-out || exit 1; done'
scp 'mac-studio:~/rdgen-out/EyeManageSupport-*.dmg' .
```

(eenmalig: `git clone https://github.com/Big-Brain-Systems-sas/rdgen-eyemanage.git ~/rdgen-eyemanage`
op mac-studio). Het script ontgrendelt de keychain zelf in dezelfde SSH-sessie
(anders `errSecInternalComponent`), controleert dat `Contents/Resources/custom_.txt` er met
de preset in zit, signeert binnen → buiten met hardened runtime + timestamp, maakt een nieuwe
dmg, notariseert (`notarytool --keychain-profile station-notary`), staplet en eindigt met
`spctl` = *accepted, source=Notarized Developer ID*. Elke afwijking = exit ≠ 0.

### 12. Bestanden naar de downloadplek

Er is nog geen downloadplek of -pagina (open punt). Te publiceren:
`EyeManageSupport-install.msi` (aanbevolen: installeert en start de dienst),
`EyeManageSupport-install.exe` (zelfde, als exe), `EyeManageSupport-aarch64.dmg` (Apple-chip),
`EyeManageSupport-x86_64.dmg` (Intel-Mac). Daarna de builds op appl1 opruimen
(`data/exe/<uuid>/`).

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
  `libs/base/src/config/keys.rs`).
