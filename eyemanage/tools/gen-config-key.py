#!/usr/bin/env python3
"""Make the ed25519 key pair that signs custom_.txt of EyeManage Support.

Run once, by Richard, on appl1 (the private key never leaves that machine,
except as a backup in Bitwarden):

    python3 -m pip install pynacl        # or run it inside the rdgen container
    python3 gen-config-key.py /opt/rdgen-eyemanage/eyemanage/deploy/secrets/config-signing.key

- writes the PRIVATE key (base64 32-byte seed) to the given file, mode 0600,
  and refuses to overwrite an existing file;
- prints ONLY the public key: put it in repository variable CONFIG_PUBKEY of
  the fork (Settings -> Secrets and variables -> Actions -> Variables).

A client built with that CONFIG_PUBKEY only accepts a custom_.txt signed by
this private key (.github/patches/allowCustom.py, rdgenerator/views.py).
"""

import base64
import os
import sys

try:
    from nacl.signing import SigningKey
except ImportError:
    sys.exit("PyNaCl missing: python3 -m pip install pynacl")


def main():
    if len(sys.argv) != 2:
        sys.exit(f"usage: {sys.argv[0]} <path-for-private-key-file>")
    path = sys.argv[1]
    key = SigningKey.generate()
    seed_b64 = base64.b64encode(bytes(key)).decode("ascii")
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        sys.exit(f"{path} already exists; not overwriting an existing key")
    with os.fdopen(fd, "w") as f:
        f.write(seed_b64 + "\n")
    os.chmod(path, 0o600)
    print(base64.b64encode(bytes(key.verify_key)).decode("ascii"))


if __name__ == "__main__":
    main()
