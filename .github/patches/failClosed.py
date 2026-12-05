#!/usr/bin/env python3
"""EyeManage (DT-66666-26): make the client FAIL CLOSED.

Run AFTER allowCustom.py (which keeps the signature check and sets our key).
Upstream, a missing or invalid custom.txt only logs an error and the client
starts as a freely configurable RustDesk. After this patch it refuses to start:

* src/common.rs
  - read_custom_client() returns bool: false on every error path it already
    had (decode / public key / signature / JSON), true at the end. Nothing else
    in it changes: the settings it applies are exactly the same.
  - load_custom_client() returns bool: false when custom_.txt is missing or
    unreadable, otherwise the result of read_custom_client().
  - new enforce_custom_client(loaded): if !loaded, log, show a simple dialog
    for an interactive start on Windows/macOS, and std::process::exit(78).
* src/core_main.rs   core_main(): the shared entry of the GUI, --service,
  --server, --tray, --cm, --install, --portable-service, ... (Windows runner
  main.cpp, macOS MainFlutterWindow.swift, src/main.rs all go through it).
* src/service.rs     the separate macOS "service" binary (launchd daemon).
* src/flutter_ffi.rs initialize() on desktop (defence in depth; core_main
  already ran in the same process).

Fails hard (exit 1) when CONFIG_PUBKEY is not set, when allowCustom.py has not
run, or when any pattern is not found exactly once. Idempotent.
"""

import os
import sys

MARK = "EyeManage fail-closed"


def fail(msg):
    print(f"failClosed: ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        fail(f"{path} not found (run from the RustDesk source root).")


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def replace_once(text, old, new, what):
    n = text.count(old)
    if n != 1:
        fail(f"{what}: expected the pattern exactly once, found {n}.")
    return text.replace(old, new, 1)


LOAD_OLD = '''pub fn load_custom_client() {
    #[cfg(debug_assertions)]
    if let Ok(data) = std::fs::read_to_string("./custom_.txt") {
        read_custom_client(data.trim());
        return;
    }
    let Some(path) = std::env::current_exe().map_or(None, |x| x.parent().map(|x| x.to_path_buf()))
    else {
        return;
    };
    #[cfg(target_os = "macos")]
    let path = path.join("../Resources");
    let path = path.join("custom_.txt");
    if path.is_file() {
        let Ok(data) = std::fs::read_to_string(&path) else {
            log::error!("Failed to read custom client config");
            return;
        };
        read_custom_client(&data.trim());
    }
}
'''

LOAD_NEW = '''// EyeManage fail-closed: returns whether a valid custom config was loaded.
pub fn load_custom_client() -> bool {
    #[cfg(debug_assertions)]
    if let Ok(data) = std::fs::read_to_string("./custom_.txt") {
        return read_custom_client(data.trim());
    }
    let Some(path) = std::env::current_exe().map_or(None, |x| x.parent().map(|x| x.to_path_buf()))
    else {
        return false;
    };
    #[cfg(target_os = "macos")]
    let path = path.join("../Resources");
    let path = path.join("custom_.txt");
    if path.is_file() {
        let Ok(data) = std::fs::read_to_string(&path) else {
            log::error!("Failed to read custom client config");
            return false;
        };
        return read_custom_client(&data.trim());
    }
    log::error!("Custom client config not found: {:?}", path);
    false
}
'''

ENFORCE = '''
// EyeManage fail-closed (DT-66666-26): without a valid custom config signed with our key this
// client must not run as a freely configurable RustDesk. Called at every entry point.
pub fn enforce_custom_client(loaded: bool) {
    if loaded {
        return;
    }
    let _ = hbb_common::init_log(false, "");
    let msg = "EyeManageSupport kan niet starten: de ingebouwde instellingen (custom_.txt) ontbreken of de handtekening klopt niet. Installeer EyeManageSupport opnieuw!";
    log::error!("Fail-closed: custom client config missing or invalid, exiting");
    eprintln!("{}", msg);
    // Only for a start by a person (no arguments, or the installer); never for --service,
    // --server, --tray, --cm, ...: those run without a desktop or start automatically.
    #[cfg(any(windows, target_os = "macos"))]
    {
        let first = std::env::args().nth(1).unwrap_or_default();
        if first.is_empty() || first == "--install" {
            #[cfg(windows)]
            crate::platform::windows::message_box(msg);
            #[cfg(target_os = "macos")]
            let _ = std::process::Command::new("/usr/bin/osascript")
                .arg("-e")
                .arg(format!(
                    "display alert \\"EyeManageSupport\\" message \\"{}\\" as critical",
                    msg
                ))
                .status();
        }
    }
    std::process::exit(78); // EX_CONFIG
}
'''


def patch_common():
    path = os.path.join("src", "common.rs")
    text = read(path)
    if 'join("custom_.txt")' not in text or "const KEY: &str" not in text:
        fail("src/common.rs is not patched by allowCustom.py; run that first.")
    if f"// {MARK}" in text:
        print("failClosed: src/common.rs already patched")
        return

    text = replace_once(text, LOAD_OLD, LOAD_NEW, "load_custom_client()")

    sig_old = "pub fn read_custom_client(config: &str) {\n"
    text = replace_once(text, sig_old, "pub fn read_custom_client(config: &str) -> bool {\n",
                        "read_custom_client() signature")
    lines = text.splitlines(keepends=True)
    start = next(i for i, l in enumerate(lines)
                 if l.startswith("pub fn read_custom_client(config: &str) -> bool {"))
    end = next((i for i in range(start + 1, len(lines)) if lines[i] == "}\n"), None)
    if end is None:
        fail("read_custom_client(): end of function not found.")
    returns = [i for i in range(start, end) if lines[i] == "        return;\n"]
    if len(returns) != 4:
        fail(f"read_custom_client(): expected 4 error returns, found {len(returns)}.")
    for i in returns:
        lines[i] = "        return false;\n"
    if lines[end - 1] != "    }\n":
        fail("read_custom_client(): unexpected last statement.")
    lines.insert(end, "    true\n")
    lines.insert(end + 2, ENFORCE)
    write(path, "".join(lines))
    print("failClosed: src/common.rs patched (load/read_custom_client -> bool, enforce_custom_client)")


def patch_simple(path, old, new, what):
    text = read(path)
    if new in text:
        print(f"failClosed: {path} already patched")
        return
    write(path, replace_once(text, old, new, what))
    print(f"failClosed: {path} patched")


def main():
    if not (os.environ.get("CONFIG_PUBKEY") or "").strip():
        fail("CONFIG_PUBKEY is empty; fail-closed only makes sense with our signed config.")
    patch_common()
    patch_simple(
        os.path.join("src", "core_main.rs"),
        "    crate::load_custom_client();\n",
        "    crate::common::enforce_custom_client(crate::load_custom_client()); // EyeManage fail-closed\n",
        "core_main(): load_custom_client call")
    patch_simple(
        os.path.join("src", "service.rs"),
        "    crate::common::load_custom_client();\n",
        "    crate::common::enforce_custom_client(crate::common::load_custom_client()); // EyeManage fail-closed\n",
        "service.rs: load_custom_client call")
    patch_simple(
        os.path.join("src", "flutter_ffi.rs"),
        """    if custom_client_config.is_empty() {
        crate::load_custom_client();
    } else {
        crate::read_custom_client(custom_client_config);
    }
""",
        """    let _loaded = if custom_client_config.is_empty() {
        crate::load_custom_client()
    } else {
        crate::read_custom_client(custom_client_config)
    };
    // EyeManage fail-closed (desktop; core_main already enforced it in this process)
    #[cfg(not(any(target_os = "android", target_os = "ios")))]
    crate::common::enforce_custom_client(_loaded);
""",
        "flutter_ffi.rs initialize(): custom client block")
    print("failClosed: done")


if __name__ == "__main__":
    main()
