"""Drive an Android emulator or device by on-screen text instead of pixel coordinates.

Uses only the official adb / emulator binaries from the Android SDK.

  python emu.py status                       is a device attached, has it finished booting
  python emu.py boot --avd NAME [--wait 180] start an AVD and wait until boot completes
  python emu.py push a.jpg b.jpg             copy files to /sdcard/Pictures and rescan media
  python emu.py shot [out.png]               save a screenshot
  python emu.py ui [--find TEXT]             list labelled elements on screen (* = clickable)
  python emu.py tap "TEXT" [--confirm]       tap the element whose label matches TEXT
  python emu.py type "ascii text"            type into the focused field (ASCII only)
  python emu.py key back|home|enter          send a key
  python emu.py open com.android.settings    launch an app by package name

Safety: if the matched label contains a word from the guard list (share, post, send,
delete, pay, buy, follow, publish ...), `tap` only prints the plan and exits with
code 3 unless --confirm is given. The agent is expected to get a human "yes" first.

Environment: ANDROID_SDK_ROOT or ANDROID_HOME (SDK location), ANDROID_AVD (default AVD),
EMU_GUARD_WORDS (extra comma-separated guard words). adb itself honours ANDROID_SERIAL.

Exit codes: 0 ok, 1 error, 2 ambiguous match, 3 blocked by the guard (needs --confirm).
"""
import argparse, os, re, subprocess, sys, time
import xml.etree.ElementTree as ET
from pathlib import Path
from _common import out, fail

EXE = ".exe" if os.name == "nt" else ""
SDK = Path(os.environ.get("ANDROID_SDK_ROOT") or os.environ.get("ANDROID_HOME") or "")
ADB = SDK / "platform-tools" / f"adb{EXE}"
EMU = SDK / "emulator" / f"emulator{EXE}"
GUARD = ["share", "post", "send", "delete", "remove", "pay", "buy", "purchase", "follow", "publish",
         "공유", "게시", "보내기", "전송", "삭제", "결제", "구매", "팔로우", "올리기"]
GUARD += [w.strip().lower() for w in os.environ.get("EMU_GUARD_WORDS", "").split(",") if w.strip()]
BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")


# ---- pure functions (unit tested, no device needed) ----

def parse_nodes(xml):
    """uiautomator XML -> list of labelled elements with their centre point."""
    root = ET.fromstring(xml)
    res = []
    for n in root.iter("node"):
        label = n.get("text") or n.get("content-desc") or ""
        m = BOUNDS.match(n.get("bounds", ""))
        if label and m:
            x1, y1, x2, y2 = map(int, m.groups())
            res.append({"label": label.replace("\n", " "), "click": n.get("clickable") == "true",
                        "xy": ((x1 + x2) // 2, (y1 + y2) // 2), "cls": n.get("class", "").split(".")[-1]})
    return res


def match(nodes, text):
    """Return (candidates, exact). An exact label match wins over substring matches."""
    t = text.lower()
    sub = [n for n in nodes if t in n["label"].lower()]
    exact = [n for n in sub if n["label"].lower() == t]
    return (exact or sub), bool(exact)


def guarded(label, words=None):
    """The guard word found in the label, or None."""
    low = label.lower()
    for w in (GUARD if words is None else words):
        if w in low:
            return w
    return None


# ---- adb ----

def adb(*a, timeout=60, binary=False):
    if not ADB.is_file():
        fail(f"adb not found at {ADB}", "set ANDROID_SDK_ROOT (or ANDROID_HOME) to your Android SDK folder")
    r = subprocess.run([str(ADB), *a], capture_output=True, timeout=timeout)
    if binary:
        return r.stdout
    return (r.stdout + r.stderr).decode("utf-8", "ignore").strip()


def booted():
    """None = no device attached, False = still booting, True = ready."""
    devs = [l for l in adb("devices").splitlines()[1:] if "\tdevice" in l]
    if not devs:
        return None
    return adb("shell", "getprop", "sys.boot_completed") == "1"


def need_boot():
    b = booted()
    if b is None:
        fail("no emulator or device attached", "python emu.py boot --avd NAME")
    if not b:
        fail("device is still booting", "wait 30 s, then python emu.py status")


def nodes():
    need_boot()
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
    xml = adb("exec-out", "cat", "/sdcard/ui.xml", binary=True).decode("utf-8", "ignore")
    try:
        return parse_nodes(xml)
    except ET.ParseError:
        fail("could not read the UI tree (video playing or screen mid-transition)",
             "retry in 1-2 s; if it keeps failing, look at python emu.py shot")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("status")
    a = s.add_parser("boot"); a.add_argument("--avd", default=os.environ.get("ANDROID_AVD"))
    a.add_argument("--wait", type=int, default=180)
    a = s.add_parser("push"); a.add_argument("files", nargs="+")
    a = s.add_parser("shot"); a.add_argument("path", nargs="?", default="emu_shot.png")
    a = s.add_parser("ui"); a.add_argument("--find")
    a = s.add_parser("tap"); a.add_argument("text"); a.add_argument("--confirm", action="store_true")
    a = s.add_parser("type"); a.add_argument("text")
    a = s.add_parser("key"); a.add_argument("name", choices=["back", "home", "enter"])
    a = s.add_parser("open"); a.add_argument("package")
    args = p.parse_args()

    if args.cmd == "status":
        b = booted()
        out(["off -> python emu.py boot --avd NAME" if b is None else ("on, boot complete" if b else "on, still booting")])
    elif args.cmd == "boot":
        if booted() is None:
            if not EMU.is_file():
                fail(f"emulator not found at {EMU}", "set ANDROID_SDK_ROOT (or ANDROID_HOME) to your Android SDK folder")
            if not args.avd:
                avds = subprocess.run([str(EMU), "-list-avds"], capture_output=True, text=True, timeout=60).stdout.split()
                fail("no AVD name given", f"pass --avd NAME or set ANDROID_AVD (available: {', '.join(avds) or 'none'})")
            chk = subprocess.run([str(EMU), "-accel-check"], capture_output=True, timeout=60)
            if chk.returncode != 0:
                fail("hardware acceleration is not available, the emulator cannot boot",
                     "enable the hypervisor for your OS (see `emulator -accel-check`); this needs a human and usually a reboot")
            flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
            subprocess.Popen([str(EMU), "-avd", args.avd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=flags, start_new_session=(os.name != "nt"))
        t0 = time.time()
        while time.time() - t0 < args.wait:
            if booted():
                out([f"boot complete ({int(time.time() - t0)} s)"]); return
            time.sleep(5)
        fail(f"boot did not finish within {args.wait} s", "python emu.py status; if still booting, retry with --wait 300")
    elif args.cmd == "push":
        need_boot()
        rows = []
        for f in args.files:
            if not Path(f).is_file():
                fail(f"file not found: {f}", "check the path (quote paths that contain spaces)")
            r = adb("push", f, "/sdcard/Pictures/", timeout=180)
            rows.append(f"{Path(f).name}: {r.splitlines()[-1] if r else '?'}")
        adb("shell", "content", "call", "--method", "scan_volume", "--uri", "content://media", "--arg", "external_primary")
        out(rows + ["media rescan requested"])
    elif args.cmd == "shot":
        need_boot()
        png = adb("exec-out", "screencap", "-p", binary=True)
        if not png.startswith(b"\x89PNG"):
            fail("screenshot failed", "python emu.py status, then retry")
        Path(args.path).write_bytes(png)
        out([f"saved: {Path(args.path).resolve()} ({len(png) // 1024} KB)"])
    elif args.cmd == "ui":
        ns = nodes()
        if args.find:
            ns = [n for n in ns if args.find.lower() in n["label"].lower()]
        out([f"{'*' if n['click'] else '-'} {n['label'][:50]} [{n['cls']}]" for n in ns] or ["no matching element"])
    elif args.cmd == "tap":
        ns, exact = match(nodes(), args.text)
        if not ns:
            fail(f"no element labelled '{args.text}' on screen", "python emu.py ui to list what is on screen")
        if len(ns) > 1 and not exact:
            out([f"'{args.text}' matches {len(ns)} elements, be more specific:"] + [f"  {n['label'][:50]}" for n in ns])
            sys.exit(2)
        n = ns[0]
        word = guarded(n["label"])
        if word and not args.confirm:
            out([f"PLAN ONLY: would tap '{n['label']}' (guard word: {word}, hard to undo)",
                 "-> get human approval, then repeat the same command with --confirm"])
            sys.exit(3)
        adb("shell", "input", "tap", str(n["xy"][0]), str(n["xy"][1]))
        out([f"tapped: {n['label'][:50]} -> verify with python emu.py ui"])
    elif args.cmd == "type":
        need_boot()
        if not args.text.isascii():
            fail("`adb shell input text` cannot enter non-ASCII text", "ASCII only; enter other scripts through the app UI or an IME helper")
        adb("shell", "input", "text", args.text.replace(" ", "%s"))
        out(["typed"])
    elif args.cmd == "key":
        need_boot()
        adb("shell", "input", "keyevent", {"back": "4", "home": "3", "enter": "66"}[args.name])
        out([f"key: {args.name}"])
    elif args.cmd == "open":
        need_boot()
        r = adb("shell", "monkey", "-p", args.package, "-c", "android.intent.category.LAUNCHER", "1")
        if "No activities found" in r:
            fail(f"app not installed: {args.package}", "install it first (adb install, or the store on the device)")
        out([f"opened: {args.package}"])


if __name__ == "__main__":
    try:
        main()
    except subprocess.TimeoutExpired:
        fail("adb did not answer (timeout)", "python emu.py status; if stuck, close the emulator and boot again")
