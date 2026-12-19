"""Unity Editor without the window: list projects, see what is open, read compile errors, run batch methods.

  python unity.py projects                    projects registered in Unity Hub
  python unity.py status [--project PATH]     is Unity running, which projects are open
  python unity.py log [--all] [--file PATH]   compile errors (error CS....) and exceptions from Editor.log
  python unity.py run --project PATH --method Class.Method [--confirm] [--timeout 900] [extra args]
        runs  Unity -batchmode -quit -executeMethod Class.Method  (builds, exports, checks)

Safety: `run` can change the project, so without --confirm it only prints the exact
command line and exits with code 3. Unity refuses batch mode on a project that is
open in the Editor; `run` detects that first and tells you instead of hanging.

Works without any MCP server or Editor plugin: it only reads files Unity already
writes (Hub project list, Editor.log, Temp/UnityLockfile) and the process list.

Environment: UNITY_EDITOR_ROOT (folder that holds one sub-folder per Editor version),
UNITY_EDITOR_LOG (path to Editor.log). Windows defaults are used when unset.

Exit codes: 0 ok, 1 error, 3 plan only (needs --confirm).
"""
import argparse, json, os, re, subprocess, sys, tempfile
from pathlib import Path
from _common import out, fail

HUB = Path(os.environ.get("APPDATA", "")) / "UnityHub" / "projects-v1.json"
EDITORS = Path(os.environ.get("UNITY_EDITOR_ROOT") or
               Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Unity" / "Hub" / "Editor")
EDITOR_LOG = Path(os.environ.get("UNITY_EDITOR_LOG") or
                  Path(os.environ.get("LOCALAPPDATA", "")) / "Unity" / "Editor" / "Editor.log")
ERR = re.compile(r"error CS\d+|Exception:|^Error:|Scripts have compiler errors|Aborting batchmode", re.M)
COMPILE = re.compile(r"error CS\d+|Scripts have compiler errors")
NOISE = re.compile(r"\[[\d:]+\]|[0-9a-f]{8}-[0-9a-f-]{27}|<[^>]+>")
PROJECT_ARG = re.compile(r'-projectpath\s+(?:"([^"]+)"|(\S+))', re.I)


# ---- pure functions (unit tested, no Unity needed) ----

def summarize_log(text, whole=False):
    """Editor.log text -> (compile error lines, {other error line: count}).

    By default only the part after the last script reload / import is read,
    so errors that were already fixed do not show up again.
    """
    if not whole:
        text = text[max(text.rfind("Reloading assemblies"), text.rfind("Start importing"), 0):]
    lines = [NOISE.sub("", l).strip()[:200] for l in text.splitlines()]
    comp = list(dict.fromkeys(l for l in lines if COMPILE.search(l)))
    other = {}
    for l in lines:
        if ERR.search(l) and not COMPILE.search(l):
            other[l] = other.get(l, 0) + 1
    return comp, other


def error_lines(text):
    return list(dict.fromkeys(l.strip()[:200] for l in text.splitlines() if ERR.search(l)))


def project_paths(cmdlines):
    """-projectPath values found in Unity process command lines, in order, de-duplicated."""
    return list(dict.fromkeys(m.group(1) or m.group(2) for m in PROJECT_ARG.finditer(cmdlines)))


def editor_version(project):
    v = Path(project) / "ProjectSettings" / "ProjectVersion.txt"
    if not v.is_file():
        return None
    m = re.search(r"m_EditorVersion:\s*(\S+)", v.read_text(encoding="utf-8", errors="ignore"))
    return m.group(1) if m else None


# ---- system ----

def projects():
    if not HUB.is_file():
        fail("Unity Hub project list not found", "open Unity Hub once and add a project, or pass --project PATH")
    data = json.loads(HUB.read_text(encoding="utf-8")).get("data", {})
    return sorted(data.values(), key=lambda v: -(v.get("lastModified") or 0))


def unity_cmdlines():
    """Command lines of running Unity.exe processes (Windows)."""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-CimInstance Win32_Process -Filter \"Name='Unity.exe'\" | ForEach-Object { $_.CommandLine }"],
                           capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [l for l in r.stdout.splitlines() if l.strip()]


def is_open(project):
    """True if an Editor holds Temp/UnityLockfile (Windows: a held file cannot be renamed)."""
    lock = Path(project) / "Temp" / "UnityLockfile"
    if not lock.exists():
        return False
    try:
        os.rename(lock, lock)
        return False
    except OSError:
        return True


def editor_for(project):
    ver = editor_version(project)
    if not ver:
        fail(f"not a Unity project: {project}", "pass the folder that contains Assets and ProjectSettings (python unity.py projects)")
    exe = EDITORS / ver / "Editor" / "Unity.exe"
    if not exe.is_file():
        have = [d.name for d in EDITORS.iterdir()] if EDITORS.is_dir() else []
        fail(f"Editor {ver} for this project is not installed (found: {', '.join(have) or 'none'})",
             "install that version in Unity Hub, or set UNITY_EDITOR_ROOT")
    return exe, ver


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("projects")
    a = s.add_parser("status"); a.add_argument("--project")
    a = s.add_parser("log"); a.add_argument("--all", action="store_true"); a.add_argument("--file")
    a = s.add_parser("run"); a.add_argument("--project", required=True); a.add_argument("--method", required=True)
    a.add_argument("--confirm", action="store_true"); a.add_argument("--timeout", type=int, default=900)
    a.add_argument("extra", nargs="*")
    args = p.parse_args()

    if args.cmd == "projects":
        out([f"{v.get('title')} | {v.get('version')} | {v.get('path')}" for v in projects()] or ["no projects registered"])
    elif args.cmd == "status":
        cl = unity_cmdlines()
        rows = [f"Unity running: {len(cl)} process(es)" if cl else "Unity is not running"]
        rows += [f"[open] {x}  (from process command line)" for x in project_paths("\n".join(cl))]
        for v in ([{"path": args.project, "title": Path(args.project).name}] if args.project else projects()):
            rows.append(f"{'[open]  ' if is_open(v['path']) else '[closed]'} {v.get('title')} | {v['path']}")
        out(rows)
    elif args.cmd == "log":
        log = Path(args.file) if args.file else EDITOR_LOG
        if not log.is_file():
            fail(f"log not found: {log}", "start Unity once, or pass --file PATH / set UNITY_EDITOR_LOG")
        comp, other = summarize_log(log.read_text(encoding="utf-8", errors="ignore"), args.all)
        rows = [f"compile errors: {len(comp)} line(s) ({'whole log' if args.all else 'since last reload'})"]
        rows += comp[:12] or ["no compile errors"]
        if other:
            rows.append(f"other errors: {len(other)} kind(s), most frequent first:")
            rows += [f"  x{c} {l[:150]}" for l, c in sorted(other.items(), key=lambda x: -x[1])[:5]]
        out(rows)
        sys.exit(1 if comp else 0)
    elif args.cmd == "run":
        proj = str(Path(args.project))
        exe, ver = editor_for(proj)
        if is_open(proj):
            fail("the project is open in the Unity Editor, batch mode cannot run on it",
                 "close the Editor and retry (or drive the open Editor another way)")
        log = Path(tempfile.gettempdir()) / "agent_cli_unity_batch.log"
        cmd = [str(exe), "-batchmode", "-quit", "-projectPath", proj, "-executeMethod", args.method,
               "-logFile", str(log), *args.extra]
        if not args.confirm:
            out([f"PLAN ONLY (Unity {ver}):", " ".join(f'"{c}"' if " " in c else c for c in cmd),
                 "-> this can change the project; repeat with --confirm to run it"])
            sys.exit(3)
        if log.exists():
            log.unlink()
        try:
            r = subprocess.run(cmd, timeout=args.timeout)
        except subprocess.TimeoutExpired:
            fail(f"no result after {args.timeout} s", f"raise --timeout; log: {log}")
        es = error_lines(log.read_text(encoding="utf-8", errors="ignore") if log.exists() else "")
        if r.returncode != 0:
            out([f"FAILED (exit code {r.returncode}), {len(es)} error line(s):"] + es[:15] +
                [f"fix: start with the first error above; full log: {log}"])
            sys.exit(1)
        out([f"OK: {args.method} ({len(es)} error-looking line(s) in the log)"] + es[:10] + [f"log: {log}"])


if __name__ == "__main__":
    main()
