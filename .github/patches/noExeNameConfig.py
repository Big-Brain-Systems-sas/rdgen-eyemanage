#!/usr/bin/env python3
"""EyeManage (DT-66666-26): no server/key configuration from the exe name.

Upstream RustDesk on Windows reads host, key, api and relay from the name of the
running exe (e.g. "App-host=server,key=K.exe", or a base64 config string after
"--", which is accepted even unsigned), or from env RUSTDESK_APPNAME that the
portable packer sets to its own file name. That value wins over the override
settings of the signed custom_.txt. Anyone could rename our signed installer and
point it at another ID/rendezvous server.

After this patch the build reads server and key ONLY from custom_.txt:

* src/custom_server.rs  get_custom_server_from_string() always returns Err in
  a normal build (the shared parser of exe names, `--config <string>` in
  core_main and the `naming` tool). Unit tests (cfg(test)) still parse.
* src/platform/windows.rs
  - get_license_from_exe_name() always returns Err, without reading the exe
    name or RUSTDESK_APPNAME. Callers: get_rendezvous_server, get_key,
    get_custom_rendezvous_server, get_api_server_ (src/common.rs), bootstrap()
    (EXE_RENDEZVOUS_SERVER), get_license() and ui_interface::get_license (About).
  - get_license() (used by install_me to write key/server/api into the config)
    returns None, so it no longer falls back to old registry values Key/Host/Api.

Unchanged: the app name (from custom_.txt), install detection on a file name
ending in "install.exe" (common::is_setup, separate code), and the portable
packer still setting RUSTDESK_APPNAME (it is simply not read any more).

Fails hard when a pattern is not found exactly once. Idempotent.
"""

import os
import sys

MARK = "EyeManage no-exe-name-config"


def fail(msg):
    print(f"noExeNameConfig: ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def patch(path, old, new, what):
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        fail(f"{path} not found (run from the RustDesk source root).")
    if new in text:
        print(f"noExeNameConfig: {what}: already patched")
        return
    n = text.count(old)
    if n != 1:
        fail(f"{what}: expected the pattern exactly once in {path}, found {n}.")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.replace(old, new, 1))
    print(f"noExeNameConfig: {what}: patched")


CS_OLD = """pub fn get_custom_server_from_string(s: &str) -> ResultType<CustomServer> {
"""
CS_NEW = f"""pub fn get_custom_server_from_string(s: &str) -> ResultType<CustomServer> {{
    // {MARK}: server and key come only from the signed custom_.txt.
    if cfg!(not(test)) {{
        bail!("custom server from a file name or config string is disabled in this build");
    }}
"""

LIC_OLD = """pub fn get_license_from_exe_name() -> ResultType<CustomServer> {
    let mut exe = std::env::current_exe()?.to_str().unwrap_or("").to_owned();
    // if defined portable appname entry, replace original executable name with it.
    if let Ok(portable_exe) = std::env::var(PORTABLE_APPNAME_RUNTIME_ENV_KEY) {
        exe = portable_exe;
    }
    get_custom_server_from_string(&exe)
}
"""
LIC_NEW = f"""pub fn get_license_from_exe_name() -> ResultType<CustomServer> {{
    // {MARK}: never read server/key/api/relay from the exe name or from env
    // RUSTDESK_APPNAME (set by the portable packer); only the signed custom_.txt counts.
    let _ = PORTABLE_APPNAME_RUNTIME_ENV_KEY;
    Err(anyhow!("custom server from exe name is disabled in this build"))
}}
"""

GETLIC_OLD = """fn get_license() -> Option<CustomServer> {
    let mut lic: CustomServer = Default::default();
    if let Ok(tmp) = get_license_from_exe_name() {
        lic = tmp;
    } else {
        // for back compatibility from migrating from <= 1.2.1 to 1.2.2
        lic.key = get_reg("Key");
        lic.host = get_reg("Host");
        lic.api = get_reg("Api");
    }
    if lic.key.is_empty() || lic.host.is_empty() {
        return None;
    }
    Some(lic)
}
"""
GETLIC_NEW = f"""fn get_license() -> Option<CustomServer> {{
    // {MARK}: no server/key from the exe name or from old registry values (Key/Host/Api).
    None
}}
"""


def main():
    patch(os.path.join("src", "custom_server.rs"), CS_OLD, CS_NEW,
          "custom_server::get_custom_server_from_string")
    patch(os.path.join("src", "platform", "windows.rs"), LIC_OLD, LIC_NEW,
          "windows::get_license_from_exe_name")
    patch(os.path.join("src", "platform", "windows.rs"), GETLIC_OLD, GETLIC_NEW,
          "windows::get_license (registry fallback)")
    print("noExeNameConfig: done")


if __name__ == "__main__":
    main()
