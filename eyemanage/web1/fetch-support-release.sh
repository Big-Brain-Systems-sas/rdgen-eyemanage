#!/usr/bin/env bash
# =============================================================================
# EyeManage Support (DT-66666-26): laatste gepubliceerde release van de fork ophalen
# naar de downloadmap van help.eyemanage.work. Draait op web1 via
# fetch-support-release.timer (elke 15 min) als gebruiker supportdl, zonder token
# (de repo is publiek; anoniem 60 API-aanroepen per uur, wij doen er 4).
#
# - Kiest de nieuwste NIET-draft, niet-prerelease release met tag support-*.
# - Gaat alleen door als EyeManageSupport-install.exe, EyeManageSupport.msi,
#   EyeManageSupport.dmg en SHA256SUMS er alle vier in staan en de checksums kloppen.
# - Zet de bestanden atomair neer: eerst in een tijdelijke map BINNEN de doelmap (zelfde
#   bestandssysteem), daarna per bestand rename(2); versie.json als laatste.
# - Archief: archief/<tag>/ met dezelfde bestanden; de laatste 5 blijven staan.
# - Zelfde tag als in versie.json: niets doen.
# - Logt naar stdout/stderr = journald (SyslogIdentifier=fetch-support-release).
#
# Configuratie (env): SUPPORT_RELEASE_REPO, SUPPORT_DOWNLOAD_DIR, SUPPORT_ARCHIVE_KEEP.
# =============================================================================
set -euo pipefail

REPO="${SUPPORT_RELEASE_REPO:-Big-Brain-Systems-sas/rdgen-eyemanage}"
DEST="${SUPPORT_DOWNLOAD_DIR:-/opt/www-html/help.eyemanage.work/downloads}"
KEEP="${SUPPORT_ARCHIVE_KEEP:-5}"
ASSETS=(EyeManageSupport-install.exe EyeManageSupport.msi EyeManageSupport.dmg)

# Alleen https, ook na redirects (GitHub stuurt downloads door naar objects.githubusercontent.com).
CURL=(curl -fsSL --proto '=https' --proto-redir '=https')

log() { echo "$*"; }
fail() { echo "FOUT: $*" >&2; exit 1; }

for t in curl python3 sha256sum flock; do
    command -v "$t" >/dev/null 2>&1 || fail "$t ontbreekt"
done
[[ -d "$DEST" && -w "$DEST" ]] || fail "doelmap $DEST bestaat niet of is niet schrijfbaar"

# Niet twee runs tegelijk.
exec 9>"$DEST/.fetch.lock"
flock -n 9 || { log "vorige run loopt nog; overslaan"; exit 0; }

TMP="$(mktemp -d "$DEST/.incoming.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

"${CURL[@]}" --max-time 60 \
    -H "Accept: application/vnd.github+json" -H "X-GitHub-Api-Version: 2022-11-28" \
    "https://api.github.com/repos/$REPO/releases?per_page=30" -o "$TMP/releases.json" \
    || fail "GitHub-API niet bereikbaar of fout (repo $REPO)"

# Regel 1: tag, regel 2: published_at, daarna "<naam> <download-url>" per asset.
python3 -I - "$TMP/releases.json" > "$TMP/selected.txt" <<'PY' || fail "geen bruikbare support-release gevonden"
import json, sys
releases = json.load(open(sys.argv[1]))
cands = [r for r in releases
         if not r.get("draft") and not r.get("prerelease")
         and str(r.get("tag_name", "")).startswith("support-") and r.get("published_at")]
if not cands:
    sys.exit("geen gepubliceerde release met tag support-*")
r = max(cands, key=lambda x: x["published_at"])
print(r["tag_name"])
print(r["published_at"])
for a in r.get("assets", []):
    print(a["name"], a["browser_download_url"])
PY

TAG="$(sed -n 1p "$TMP/selected.txt")"
PUBLISHED="$(sed -n 2p "$TMP/selected.txt")"
# support-<versie>-<run_number>-<run_attempt> (generator-windows.yml, job release-windows)
[[ "$TAG" =~ ^support-([A-Za-z0-9._-]+)-([0-9]+)-([0-9]+)$ ]] || fail "onverwachte tag '$TAG'"
VERSION="${BASH_REMATCH[1]}"
BUILD="${BASH_REMATCH[2]}.${BASH_REMATCH[3]}"

CURRENT=""
if [[ -f "$DEST/versie.json" ]]; then
    CURRENT="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get("tag",""))' "$DEST/versie.json" 2>/dev/null || true)"
fi
if [[ "$TAG" == "$CURRENT" ]]; then
    log "ongewijzigd: $TAG staat er al"
    exit 0
fi

url_of() { awk -v n="$1" '$1 == n { print $2 }' <(tail -n +3 "$TMP/selected.txt"); }
URL_PREFIX="https://github.com/$REPO/releases/download/$TAG/"
for f in "${ASSETS[@]}" SHA256SUMS; do
    u="$(url_of "$f")"
    [[ -n "$u" ]] || fail "release $TAG mist $f; niets gewijzigd (dmg nog niet toegevoegd?)"
    [[ "$u" == "$URL_PREFIX$f" ]] || fail "onverwachte download-URL voor $f: $u (verwacht $URL_PREFIX$f)"
done

log "nieuwe release $TAG (gepubliceerd $PUBLISHED); downloaden"
for f in "${ASSETS[@]}" SHA256SUMS; do
    "${CURL[@]}" --max-time 900 --retry 3 -o "$TMP/$f" "$(url_of "$f")" || fail "download van $f mislukt"
done

# SHA256SUMS: tekstformaat ("<hash>  <naam>") en binair formaat ("<hash> *<naam>", sha256sum
# onder MSYS) accepteren en naar tekstformaat normaliseren; elke andere regel = stoppen.
sed -E 's/^([0-9a-f]{64}) [ *]/\1  /' "$TMP/SHA256SUMS" | tr -d '\r' > "$TMP/SHA256SUMS.norm"
mv -f "$TMP/SHA256SUMS.norm" "$TMP/SHA256SUMS"
if grep -vqE '^[0-9a-f]{64}  EyeManageSupport(-install\.exe|\.msi|\.dmg)$' "$TMP/SHA256SUMS"; then
    fail "SHA256SUMS in $TAG bevat een regel die geen '<sha256>  <naam>' is; niets gewijzigd"
fi
# Elke asset moet precies één regel in SHA256SUMS hebben, en die moet kloppen.
for f in "${ASSETS[@]}"; do
    [[ "$(grep -c "  $f\$" "$TMP/SHA256SUMS")" == "1" ]] || fail "SHA256SUMS in $TAG heeft geen (unieke) regel voor $f"
done
( cd "$TMP" && grep -E "  (EyeManageSupport-install\.exe|EyeManageSupport\.msi|EyeManageSupport\.dmg)\$" SHA256SUMS \
    | sha256sum -c --strict --quiet - ) || fail "checksum klopt niet voor $TAG; niets gewijzigd"

python3 -I - "$TMP/versie.json" "$TAG" "$VERSION" "$BUILD" "$PUBLISHED" <<'PY'
import json, sys, datetime
path, tag, version, build, published = sys.argv[1:6]
json.dump({
    "tag": tag,
    "versie": version,
    "build": build,
    "gepubliceerd": published,
    "opgehaald": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    "bestanden": {
        "windows": "EyeManageSupport-install.exe",
        "windows_msi": "EyeManageSupport.msi",
        "mac": "EyeManageSupport.dmg",
    },
}, open(path, "w"), indent=2)
PY
chmod 0644 "$TMP"/*

# Archief (zelfde bestandssysteem: hardlinks, kost geen extra ruimte).
ARCH="$DEST/archief/$TAG"
mkdir -p "$DEST/archief"
if [[ ! -d "$ARCH" ]]; then
    mkdir -p "$ARCH.partial"
    for f in "${ASSETS[@]}" SHA256SUMS versie.json; do ln -f "$TMP/$f" "$ARCH.partial/$f"; done
    mv -T "$ARCH.partial" "$ARCH"
fi

# Atomair per bestand; versie.json als laatste, zodat de pagina pas de nieuwe versie toont
# als alle bestanden er staan.
for f in "${ASSETS[@]}" SHA256SUMS versie.json; do
    mv -f "$TMP/$f" "$DEST/$f"
done
log "geïnstalleerd: $TAG in $DEST"

# Oudere archieven opruimen.
mapfile -t old < <(ls -1dt "$DEST"/archief/support-* 2>/dev/null | tail -n +"$((KEEP + 1))")
for d in "${old[@]}"; do
    rm -rf -- "$d" && log "archief opgeruimd: $(basename "$d")"
done
