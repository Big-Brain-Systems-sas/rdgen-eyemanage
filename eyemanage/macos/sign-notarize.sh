#!/usr/bin/env bash
# =============================================================================
# EyeManage Support (DT-66666-26): rdgen-macOS-build opnieuw signeren met onze
# Developer ID, notariseren bij Apple en het ticket stapelen. Draait op mac-studio.
#
# Gebruik (op mac-studio, of via SSH in ÉÉN sessie):
#   eyemanage/macos/sign-notarize.sh <EyeManageSupport-aarch64.dmg | EyeManageSupport.app> [uitvoermap]
#   ssh mac-studio 'bash ~/rdgen-eyemanage/eyemanage/macos/sign-notarize.sh ~/rdgen-in/EyeManageSupport-aarch64.dmg ~/rdgen-out'
#
# Invoer: de dmg die rdgen aflevert (generator-macos.yml; ad-hoc gesigneerd, of met rcodesign
# als MACOS_P12_BASE64 gezet is) of een losse .app. Per architectuur één aanroep
# (x86_64 en aarch64 zijn aparte dmg's).
# Uitvoer: <uitvoermap>/<zelfde naam>.dmg, Developer ID-gesigneerd, genotariseerd en gestapeld.
#
# Stappen:
#   1. .app uit de dmg kopiëren; controleren dat Contents/Resources/custom_.txt erin zit en
#      een ondertekende config met de preset bevat (rdgen schrijft custom_.txt: de patch
#      allowCustom.py hernoemt het bestand in de RustDesk-bron en zet onze publieke sleutel).
#   2. oude handtekeningen verwijderen (binnen → buiten), extended attributes weg.
#   3. keychain ontgrendelen IN DEZE SESSIE (anders errSecInternalComponent over SSH).
#   4. signeren van binnen naar buiten, hardened runtime + secure timestamp; entitlements
#      (Release.entitlements uit RustDesk 1.5.3, flutter/macos/Runner/Release.entitlements)
#      alleen op de buitenste .app. Volgorde = RustDesk's eigen .github/scripts/sign-macos-app.sh.
#   5. nieuwe dmg (hdiutil, met snelkoppeling naar /Applications), dmg signeren.
#   6. xcrun notarytool submit --wait; status ≠ Accepted → notarylog tonen en falen.
#   7. stapler staple + validate; spctl-controle op dmg en op de .app in de dmg.
#
# Configuratie (standaard = mac-studio-inrichting, zelfde als Station):
#   MAC_SIGN_IDENTITY       Developer ID Application: Big Brain Systems (5H582M4GYF)
#   MAC_KEYCHAIN            ~/Library/Keychains/station-signing.keychain-db
#   MAC_KEYCHAIN_PASS_FILE  ~/signing/.keychain-pass
#   MAC_NOTARY_PROFILE      station-notary
#   MAC_NOTARY_TIMEOUT      2h
#   MAC_ENTITLEMENTS        <dir van dit script>/Release.entitlements
#   SUPPORT_RELEASE_REPO    Big-Brain-Systems-sas/rdgen-eyemanage (voor --release)
#
# Optioneel --release <tag> (bv. support-1.5.3-57-1, de draft-release die generator-windows.yml
# aanmaakte): na het notariseren wordt de dmg als EyeManageSupport.dmg aan die draft toegevoegd,
# SHA256SUMS bijgewerkt en de release gepubliceerd (gh release edit --draft=false). Vereist gh
# met een token dat alleen contents:write op de fork heeft (README stap 11). Alleen de
# Apple-chip-dmg (aarch64): EyeManageSupport.dmg is één bestand.
# =============================================================================
set -euo pipefail

RELEASE_TAG=""
POSITIONAL=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        --release) RELEASE_TAG="${2:-}"; shift 2 || { echo "--release vereist een tag" >&2; exit 2; } ;;
        --release=*) RELEASE_TAG="${1#--release=}"; shift ;;
        *) POSITIONAL+=("$1"); shift ;;
    esac
done
INPUT="${POSITIONAL[0]:-}"
OUT_DIR="${POSITIONAL[1]:-$PWD/signed}"
if [[ -z "$INPUT" || ! -e "$INPUT" ]]; then
    echo "Gebruik: $0 <rdgen.dmg|App.app> [uitvoermap] [--release <support-tag>]" >&2
    exit 2
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MAC_SIGN_IDENTITY="${MAC_SIGN_IDENTITY:-Developer ID Application: Big Brain Systems (5H582M4GYF)}"
MAC_KEYCHAIN="${MAC_KEYCHAIN:-$HOME/Library/Keychains/station-signing.keychain-db}"
MAC_KEYCHAIN_PASS_FILE="${MAC_KEYCHAIN_PASS_FILE:-$HOME/signing/.keychain-pass}"
MAC_NOTARY_PROFILE="${MAC_NOTARY_PROFILE:-station-notary}"
MAC_NOTARY_TIMEOUT="${MAC_NOTARY_TIMEOUT:-2h}"
MAC_ENTITLEMENTS="${MAC_ENTITLEMENTS:-$SCRIPT_DIR/Release.entitlements}"
TEAM_ID="${MAC_SIGN_IDENTITY##*(}"; TEAM_ID="${TEAM_ID%)}"

fail() { echo "FOUT: $*" >&2; exit 1; }

for t in codesign security hdiutil ditto plutil file xattr base64; do
    command -v "$t" >/dev/null 2>&1 || fail "$t ontbreekt"
done
xcrun --find notarytool >/dev/null 2>&1 || fail "xcrun notarytool ontbreekt (Xcode Command Line Tools)"
xcrun --find stapler >/dev/null 2>&1 || fail "xcrun stapler ontbreekt (Xcode Command Line Tools)"
[[ -f "$MAC_ENTITLEMENTS" ]] || fail "entitlements niet gevonden: $MAC_ENTITLEMENTS"
plutil -lint "$MAC_ENTITLEMENTS" >/dev/null || fail "entitlements geen geldige plist: $MAC_ENTITLEMENTS"

# --release: alles vooraf controleren, zodat we niet pas na een notarisatie van minuten falen.
SUPPORT_RELEASE_REPO="${SUPPORT_RELEASE_REPO:-Big-Brain-Systems-sas/rdgen-eyemanage}"
RELEASE_ASSET="EyeManageSupport.dmg"
if [[ -n "$RELEASE_TAG" ]]; then
    [[ "$RELEASE_TAG" =~ ^support-[A-Za-z0-9._-]+-[0-9]+-[0-9]+$ ]] || fail "--release verwacht een tag support-<versie>-<run>-<poging>, kreeg '$RELEASE_TAG'"
    case "$(basename "$INPUT")" in
        *x86_64*) fail "--release neemt alleen de Apple-chip-dmg (aarch64) als $RELEASE_ASSET; Intel-dmg niet publiceren via dit pad" ;;
    esac
    PATH="$PATH:$HOME/bin:/usr/local/bin:/opt/homebrew/bin"
    command -v gh >/dev/null 2>&1 || fail "gh (GitHub CLI) ontbreekt op deze Mac. Installeren: zie eyemanage/README.md stap 11
      (gh_<versie>_macOS_universal.pkg van https://github.com/cli/cli/releases), daarna
      gh auth login --with-token < <bestand-met-fine-grained-token>  (alleen Contents: read+write op $SUPPORT_RELEASE_REPO)"
    gh auth status >/dev/null 2>&1 || fail "gh is niet ingelogd: gh auth login --with-token < <tokenbestand> (zie README stap 11)"
    is_draft="$(gh release view "$RELEASE_TAG" -R "$SUPPORT_RELEASE_REPO" --json isDraft --jq .isDraft 2>/dev/null || true)"
    [[ "$is_draft" == "true" ]] || fail "release $RELEASE_TAG niet gevonden als draft in $SUPPORT_RELEASE_REPO (al gepubliceerd, of verkeerde tag?)"
    assets="$(gh release view "$RELEASE_TAG" -R "$SUPPORT_RELEASE_REPO" --json assets --jq '.assets[].name')"
    for a in EyeManageSupport-install.exe EyeManageSupport.msi SHA256SUMS; do
        grep -qx "$a" <<<"$assets" || fail "release $RELEASE_TAG mist $a (Windows-build niet compleet?)"
    done
    echo "Release $RELEASE_TAG (draft) gevonden; dmg wordt na notarisatie toegevoegd en gepubliceerd."
fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/emsupport-sign.XXXXXX")"
MOUNTS=()
keychain_lock() { security lock-keychain "$MAC_KEYCHAIN" >/dev/null 2>&1 || true; }
cleanup() {
    local m
    for m in "${MOUNTS[@]:-}"; do [[ -n "$m" ]] && hdiutil detach "$m" -quiet -force >/dev/null 2>&1 || true; done
    rm -rf "$WORK"
    keychain_lock
}
trap cleanup EXIT

# Keychain ontgrendelen in deze sessie. Wachtwoord via `security -i` op stdin, zodat het
# niet in de proceslijst staat (patroon uit EyeManage scripts/deploy/station-mac-signing.sh).
keychain_unlock() {
    local pw=""
    [[ -f "$MAC_KEYCHAIN" ]] || fail "keychain niet gevonden: $MAC_KEYCHAIN"
    [[ -r "$MAC_KEYCHAIN_PASS_FILE" ]] || fail "wachtwoordbestand niet leesbaar: $MAC_KEYCHAIN_PASS_FILE"
    IFS= read -r pw < "$MAC_KEYCHAIN_PASS_FILE" || true
    case "$pw" in *\"*|*\\*) fail "keychain-wachtwoord bevat \" of \\ — niet veilig door te geven" ;; esac
    printf 'unlock-keychain -p "%s" "%s"\n' "$pw" "$MAC_KEYCHAIN" | security -i >/dev/null 2>&1 || true
    pw=""
    security show-keychain-info "$MAC_KEYCHAIN" >/dev/null 2>&1 \
        || fail "keychain $MAC_KEYCHAIN blijft vergrendeld"
}

# --- 1. .app ophalen ---------------------------------------------------------
echo "[1/7] Invoer: $INPUT"
APP_SRC=""
case "$INPUT" in
    *.dmg)
        mnt="$WORK/in-mnt"; mkdir -p "$mnt"
        hdiutil attach "$INPUT" -nobrowse -readonly -noautoopen -mountpoint "$mnt" -quiet \
            || fail "dmg niet te mounten: $INPUT"
        MOUNTS+=("$mnt")
        APP_SRC="$(find "$mnt" -maxdepth 1 -name '*.app' -type d | head -n 1)"
        [[ -n "$APP_SRC" ]] || fail "geen .app in $INPUT"
        ;;
    *.app|*.app/) APP_SRC="${INPUT%/}" ;;
    *) fail "invoer moet een .dmg of .app zijn" ;;
esac
APP_NAME="$(basename "$APP_SRC")"
APP="$WORK/stage/$APP_NAME"
mkdir -p "$WORK/stage"
ditto "$APP_SRC" "$APP"
if [[ "${#MOUNTS[@]}" -gt 0 ]]; then hdiutil detach "${MOUNTS[0]}" -quiet -force || true; MOUNTS=(); fi

CUSTOM="$APP/Contents/Resources/custom_.txt"
[[ -f "$CUSTOM" ]] || CUSTOM="$APP/Contents/Resources/custom.txt"
[[ -s "$CUSTOM" ]] || fail "Contents/Resources/custom_.txt ontbreekt of is leeg: dit is geen rdgen-client met instellingen"
# custom_.txt = base64(handtekening(64 bytes) || JSON), ondertekend door rdgen met onze config-sleutel.
# De handtekening controleert de client zelf (CONFIG_PUBKEY); hier alleen of de vorm en inhoud kloppen.
base64 -D -i "$CUSTOM" -o "$WORK/custom.bin" 2>/dev/null || fail "$(basename "$CUSTOM") is geen base64"
[[ "$(wc -c < "$WORK/custom.bin" | tr -d ' ')" -gt 64 ]] || fail "$(basename "$CUSTOM") is te kort voor een ondertekende config"
CUSTOM_JSON="$(tail -c +65 "$WORK/custom.bin")"
[[ "$CUSTOM_JSON" == \{* ]] || fail "$(basename "$CUSTOM") bevat na de 64-byte handtekening geen JSON (niet door onze rdgen ondertekend?)"
for k in '"conn-type": "incoming"' '"custom-rendezvous-server"' '"verification-method": "use-temporary-password"'; do
    grep -qF "$k" <<<"$CUSTOM_JSON" || fail "$(basename "$CUSTOM") mist $k — build niet volgens eyemanage/PRESET.md"
done
echo "    $(basename "$CUSTOM") aanwezig, incoming-only + eenmalig wachtwoord bevestigd"

MAIN_EXE="$(plutil -extract CFBundleExecutable raw -o - "$APP/Contents/Info.plist")"
[[ -f "$APP/Contents/MacOS/$MAIN_EXE" ]] || fail "hoofdbinary $MAIN_EXE ontbreekt"

# Signeervolgorde: alle Mach-O-bestanden en geneste bundles, diepste pad eerst, zonder de buitenste .app.
SIGN_LIST="$WORK/sign-order.txt"
{
    find "$APP" -type f ! -path '*/_CodeSignature/*' -exec file --mime-type {} + \
        | sed -n 's|: *application/x-mach-binary$||p'
    find "$APP" -mindepth 1 -type d \( -name '*.framework' -o -name '*.app' -o -name '*.xpc' \
        -o -name '*.appex' -o -name '*.bundle' \)
} | awk -F/ '{ print NF "\t" $0 }' | sort -t "$(printf '\t')" -k1,1nr -k2 | cut -f2- > "$SIGN_LIST"
# De hoofdbinary wordt meegesigneerd met de buitenste .app.
grep -vxF "$APP/Contents/MacOS/$MAIN_EXE" "$SIGN_LIST" > "$SIGN_LIST.tmp" || true
mv "$SIGN_LIST.tmp" "$SIGN_LIST"

# --- 2. oude handtekeningen weg ---------------------------------------------
echo "[2/7] Oude handtekeningen verwijderen ($(wc -l < "$SIGN_LIST" | tr -d ' ') geneste items + app)"
xattr -cr "$APP"
while IFS= read -r item; do
    [[ -n "$item" ]] && codesign --remove-signature "$item" >/dev/null 2>&1 || true
done < "$SIGN_LIST"
codesign --remove-signature "$APP" >/dev/null 2>&1 || true

# --- 3. keychain -------------------------------------------------------------
echo "[3/7] Keychain ontgrendelen en identiteit controleren"
keychain_unlock
security find-identity -v -p codesigning "$MAC_KEYCHAIN" | grep -qF "\"$MAC_SIGN_IDENTITY\"" \
    || fail "identiteit '$MAC_SIGN_IDENTITY' niet in $MAC_KEYCHAIN"
security find-generic-password -a "com.apple.gke.notary.tool.saved-creds.$MAC_NOTARY_PROFILE" \
    "$MAC_KEYCHAIN" >/dev/null 2>&1 || fail "notary-profiel '$MAC_NOTARY_PROFILE' ontbreekt in $MAC_KEYCHAIN"
probe="$WORK/codesign-probe"; cp /usr/bin/true "$probe"
codesign --force --sign "$MAC_SIGN_IDENTITY" --keychain "$MAC_KEYCHAIN" "$probe" >/dev/null 2>&1 \
    || fail "proefhandtekening mislukt (errSecInternalComponent? keychain niet in deze sessie ontgrendeld)"

# --- 4. signeren binnen → buiten ---------------------------------------------
echo "[4/7] Signeren met $MAC_SIGN_IDENTITY"
SIGN_ARGS=(--force --timestamp --options runtime --keychain "$MAC_KEYCHAIN" --sign "$MAC_SIGN_IDENTITY")
count=0
while IFS= read -r item; do
    [[ -n "$item" ]] || continue
    out="$(codesign "${SIGN_ARGS[@]}" "$item" 2>&1)" || { echo "$out" >&2; fail "codesign van $item mislukt"; }
    count=$((count + 1))
done < "$SIGN_LIST"
echo "    $count geneste Mach-O's/bundles gesigneerd"
codesign "${SIGN_ARGS[@]}" --generate-entitlement-der --entitlements "$MAC_ENTITLEMENTS" "$APP" \
    || fail "codesign van $APP_NAME mislukt"
codesign --verify --deep --strict --verbose=2 "$APP" || fail "codesign --verify faalt op $APP_NAME"
SIG_INFO="$(codesign -dv --verbose=2 "$APP" 2>&1)"
grep -q "TeamIdentifier=$TEAM_ID" <<<"$SIG_INFO" || fail "TeamIdentifier is niet $TEAM_ID"
grep -q "flags=.*runtime" <<<"$SIG_INFO" || fail "hardened runtime ontbreekt"
ENT="$(codesign -d --entitlements :- "$APP" 2>/dev/null)"
[[ "$(plutil -extract 'com\.apple\.security\.device\.audio-input' raw - <<<"$ENT" 2>/dev/null)" == "true" ]] \
    || fail "entitlement audio-input ontbreekt na signeren"

# --- 5. dmg ------------------------------------------------------------------
mkdir -p "$OUT_DIR"
case "$INPUT" in *.dmg) DMG_NAME="$(basename "$INPUT")" ;; *) DMG_NAME="${APP_NAME%.app}.dmg" ;; esac
DMG="$OUT_DIR/$DMG_NAME"
echo "[5/7] Dmg maken: $DMG"
ln -s /Applications "$WORK/stage/Applications"
rm -f "$DMG"
hdiutil create -volname "${APP_NAME%.app}" -srcfolder "$WORK/stage" -ov -format UDZO -quiet "$DMG" \
    || fail "hdiutil create mislukt"
codesign --force --timestamp --keychain "$MAC_KEYCHAIN" --sign "$MAC_SIGN_IDENTITY" "$DMG" \
    || fail "codesign van dmg mislukt"

# --- 6. notariseren ----------------------------------------------------------
echo "[6/7] Notariseren (wacht op Apple, max. $MAC_NOTARY_TIMEOUT)"
keychain_unlock
JSON="$WORK/notary.json"
xcrun notarytool submit "$DMG" --keychain-profile "$MAC_NOTARY_PROFILE" --keychain "$MAC_KEYCHAIN" \
    --wait --timeout "$MAC_NOTARY_TIMEOUT" --output-format json > "$JSON" || true
status="$(plutil -extract status raw -o - "$JSON" 2>/dev/null || true)"
id="$(plutil -extract id raw -o - "$JSON" 2>/dev/null || true)"
if [[ "$status" != "Accepted" ]]; then
    echo "Notarisatie: status '${status:-onbekend}', submission '${id:-geen}'" >&2
    cat "$JSON" >&2 || true
    if [[ -n "$id" ]]; then
        echo "--- notarylog ---" >&2
        xcrun notarytool log "$id" --keychain-profile "$MAC_NOTARY_PROFILE" --keychain "$MAC_KEYCHAIN" >&2 || true
    fi
    fail "notarisatie niet geaccepteerd"
fi
echo "    Accepted (submission $id)"

# --- 7. stapelen + Gatekeeper-controle ---------------------------------------
echo "[7/7] Ticket stapelen en Gatekeeper-controle"
xcrun stapler staple "$DMG"
xcrun stapler validate "$DMG"
spctl -a -vv -t open --context context:primary-signature "$DMG" 2>&1 | tee "$WORK/spctl-dmg.txt"
grep -q "accepted" "$WORK/spctl-dmg.txt" || fail "spctl weigert de dmg"
mnt="$WORK/out-mnt"; mkdir -p "$mnt"
hdiutil attach "$DMG" -nobrowse -readonly -noautoopen -mountpoint "$mnt" -quiet || fail "nieuwe dmg niet te mounten"
MOUNTS+=("$mnt")
spctl -a -vv -t exec "$mnt/$APP_NAME" 2>&1 | tee "$WORK/spctl-app.txt"
grep -q "accepted" "$WORK/spctl-app.txt" || fail "spctl weigert $APP_NAME"
grep -q "Notarized Developer ID" "$WORK/spctl-app.txt" || fail "spctl ziet $APP_NAME niet als Notarized Developer ID"
[[ -s "$mnt/$APP_NAME/Contents/Resources/$(basename "$CUSTOM")" ]] || fail "$(basename "$CUSTOM") ontbreekt in de uitvoer"
hdiutil detach "$mnt" -quiet -force || true
MOUNTS=()

echo
echo "Klaar: $DMG"
echo "  Developer ID-gesigneerd ($TEAM_ID), genotariseerd, ticket gestapeld, Gatekeeper accepted."
shasum -a 256 "$DMG"

# --- 8. (optioneel) release publiceren ---------------------------------------
if [[ -n "$RELEASE_TAG" ]]; then
    echo "[8/8] $RELEASE_ASSET toevoegen aan $RELEASE_TAG en publiceren"
    rel="$WORK/release"; mkdir -p "$rel"
    cp "$DMG" "$rel/$RELEASE_ASSET"
    gh release download "$RELEASE_TAG" -R "$SUPPORT_RELEASE_REPO" -p SHA256SUMS -D "$rel" --clobber \
        || fail "SHA256SUMS niet te downloaden uit $RELEASE_TAG"
    # Tekstformaat ("<hash>  <naam>") en binair formaat ("<hash> *<naam>", sha256sum onder MSYS)
    # accepteren; we schrijven terug in tekstformaat. Elke andere regel = stoppen.
    sed -E 's/^([0-9a-f]{64}) [ *]/\1  /' "$rel/SHA256SUMS" | tr -d '\r' > "$rel/SHA256SUMS.norm"
    if grep -vqE '^[0-9a-f]{64}  EyeManageSupport(-install\.exe|\.msi|\.dmg)$' "$rel/SHA256SUMS.norm"; then
        fail "SHA256SUMS in $RELEASE_TAG bevat een regel die geen '<sha256>  <naam>' is"
    fi
    grep -v "  $RELEASE_ASSET\$" "$rel/SHA256SUMS.norm" > "$rel/SHA256SUMS.new" || true
    for a in EyeManageSupport-install.exe EyeManageSupport.msi; do
        [[ "$(grep -c "  $a\$" "$rel/SHA256SUMS.new")" == "1" ]] || fail "SHA256SUMS in $RELEASE_TAG heeft geen (unieke) regel voor $a"
    done
    ( cd "$rel" && rm -f SHA256SUMS.norm && shasum -a 256 "$RELEASE_ASSET" >> SHA256SUMS.new && mv SHA256SUMS.new SHA256SUMS && grep "  $RELEASE_ASSET\$" SHA256SUMS | shasum -a 256 -c - )
    gh release upload "$RELEASE_TAG" -R "$SUPPORT_RELEASE_REPO" --clobber "$rel/$RELEASE_ASSET" "$rel/SHA256SUMS" \
        || fail "upload naar $RELEASE_TAG mislukt"
    gh release edit "$RELEASE_TAG" -R "$SUPPORT_RELEASE_REPO" --draft=false --latest \
        || fail "publiceren van $RELEASE_TAG mislukt (assets staan er wel; handmatig publiceren kan)"
    echo "  Gepubliceerd: https://github.com/$SUPPORT_RELEASE_REPO/releases/tag/$RELEASE_TAG"
    echo "  web1 haalt hem binnen 15 minuten op (fetch-support-release.timer)."
fi
