#!/usr/bin/env python3
"""Let the client accept a custom config signed with OUR ed25519 key.

RustDesk's read_custom_client() (src/common.rs) base64-decodes custom.txt,
verifies it with sodiumoxide sign::verify (combined mode: signature || message)
against a built-in public key `KEY`, and only then parses the JSON.

Upstream rdgen removed that verification. This patch keeps it and only replaces
the public key with the one in env CONFIG_PUBKEY (repository variable
vars.CONFIG_PUBKEY: base64 of 32 bytes). The rdgen server signs the config with
the matching private key (rdgenerator/views.py, _sign_custom_config).

Fails hard (exit 1) when:
  * CONFIG_PUBKEY is missing or not base64 of exactly 32 bytes;
  * read_custom_client() no longer has exactly one `const KEY` line, or the
    get_rs_pk(KEY) / sign::verify(&data, &pk) checks are gone.
There is no fallback to "no verification".

The file name stays custom_.txt (as before): the build steps that write the
config and eyemanage/macos/sign-notarize.sh use that name. With the signature in
place the name is not a security boundary any more.

Idempotent: a second run on an already patched tree succeeds.
"""

import base64
import binascii
import os
import re
import sys

COMMON_RS = os.path.join("src", "common.rs")
KEY_LINE = re.compile(r'^(\s*const KEY: &str = ")([A-Za-z0-9+/=]+)(";\s*)$')


def fail(msg):
    print(f"allowCustom: ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def read_pubkey():
    value = (os.environ.get("CONFIG_PUBKEY") or "").strip()
    if not value:
        fail("CONFIG_PUBKEY is empty. Set repository variable CONFIG_PUBKEY "
             "(public key from eyemanage/tools/gen-config-key.py). Refusing to build "
             "a client without config signature verification.")
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        fail("CONFIG_PUBKEY is not valid base64.")
    if len(raw) != 32:
        fail(f"CONFIG_PUBKEY decodes to {len(raw)} bytes, expected 32 (ed25519 public key).")
    return value


def function_body(lines, start_marker):
    """Return (start, end) line indexes of the fn starting with start_marker."""
    start = next((i for i, l in enumerate(lines) if l.startswith(start_marker)), None)
    if start is None:
        return None, None
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("}")), None)
    return start, end


def main():
    pubkey = read_pubkey()
    try:
        with open(COMMON_RS, encoding="utf-8") as f:
            lines = f.readlines()
    except FileNotFoundError:
        fail(f"{COMMON_RS} not found (run from the RustDesk source root).")

    start, end = function_body(lines, "pub fn read_custom_client(")
    if start is None or end is None:
        fail("read_custom_client() not found in src/common.rs; RustDesk changed it.")
    body = "".join(lines[start:end])
    if "get_rs_pk(KEY)" not in body or "sign::verify(&data, &pk)" not in body:
        fail("read_custom_client() no longer verifies with get_rs_pk(KEY) and "
             "sign::verify(&data, &pk); refusing to patch blindly.")

    key_lines = [i for i in range(start, end) if KEY_LINE.match(lines[i].rstrip("\n"))]
    if len(key_lines) != 1:
        fail(f"expected exactly one `const KEY` line in read_custom_client(), found {len(key_lines)}.")
    i = key_lines[0]
    m = KEY_LINE.match(lines[i].rstrip("\n"))
    if m.group(2) != pubkey:
        lines[i] = f"{m.group(1)}{pubkey}{m.group(3)}\n"
        print(f"allowCustom: config public key set at {COMMON_RS}:{i + 1}")
    else:
        print(f"allowCustom: config public key already set at {COMMON_RS}:{i + 1}")

    text = "".join(lines)
    renamed = text.replace('"./custom.txt"', '"./custom_.txt"').replace(
        'join("custom.txt")', 'join("custom_.txt")')
    if 'join("custom_.txt")' not in renamed:
        fail("load_custom_client() does not read custom.txt via path.join any more.")

    with open(COMMON_RS, "w", encoding="utf-8") as f:
        f.write(renamed)
    print("allowCustom: signature check kept, config file name custom_.txt")


if __name__ == "__main__":
    main()
