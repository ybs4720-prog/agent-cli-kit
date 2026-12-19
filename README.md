# agent-cli-kit

Two small command-line tools that let an AI coding agent (or a shell script) work with
apps that have no API or MCP server, without clicking on screenshots:

| Tool | What it does |
|---|---|
| `emu.py` | Drives an Android emulator/device through `adb`: lists on-screen elements by their text, taps by label, pushes files, takes screenshots. |
| `unity.py` | Reads Unity state without the Editor window: Hub projects, which project is open, compile errors from `Editor.log`, and runs `-batchmode -executeMethod`. |

Plain Python 3.9+, standard library only, one file per tool plus `_common.py`.

## Why

Screen-control agents are slow and guess coordinates. A text CLI gives the agent
something it is good at: short commands with short, structured answers. Three rules
are shared by both tools:

1. **Capped output.** At most 20 lines, then `... N more lines (truncated)`, so a huge
   UI tree or log does not flood the context window.
2. **Every error names the next step.** Errors are two lines: `ERROR: ...` and `fix: ...`.
3. **Plan-only by default for risky actions.** Tapping a label such as *Share*, *Send*,
   *Delete*, *Buy*, or running a Unity batch method, prints the plan and exits with
   code 3. It only happens with `--confirm`, which the agent should add after a human said yes.

## emu.py (Android)

Needs the Android SDK (`platform-tools`, and `emulator` for `boot`). Point
`ANDROID_SDK_ROOT` or `ANDROID_HOME` at it.

```
python emu.py status                       # off / still booting / boot complete
python emu.py boot --avd Pixel_8           # start an AVD, wait for boot (or set ANDROID_AVD)
python emu.py ui                           # labelled elements, * = clickable
python emu.py ui --find wifi
python emu.py tap "Next"                   # tap by label (exact match wins over substring)
python emu.py tap "Share" --confirm        # guarded words need --confirm
python emu.py shot screen.png
python emu.py push a.jpg b.jpg             # to /sdcard/Pictures + media rescan
python emu.py type "hello world"           # ASCII only (adb limitation)
python emu.py key back
python emu.py open com.android.settings
```

Example output (`ui`, labels changed):

```
- Welcome [TextView]
* Show password [CheckBox]
* TRY ANOTHER WAY [Button]
* NEXT [Button]
```

Guarded tap:

```
$ python emu.py tap "Share"
PLAN ONLY: would tap 'Share' (guard word: share, hard to undo)
-> get human approval, then repeat the same command with --confirm
$ echo $?
3
```

Exit codes: `0` ok, `1` error, `2` the text matches several elements, `3` blocked by the guard.
Extra guard words: `EMU_GUARD_WORDS="unsubscribe,checkout"`. The built-in list has English
and Korean words; it is a substring match on the label, so it is a seat belt, not a
security boundary (an icon-only button with no label is not caught).

## unity.py (Unity Editor, Windows)

```
python unity.py projects                   # Unity Hub project list: title | version | path
python unity.py status                     # running? which projects are open?
python unity.py log                        # compile errors since the last script reload
python unity.py log --all                  # whole Editor.log
python unity.py run --project D:\Game --method BuildTools.ExportAll            # prints the command only
python unity.py run --project D:\Game --method BuildTools.ExportAll --confirm  # runs it
```

`log` exits with `1` when there are compile errors, so it can gate a script. `run` picks
the Editor version from `ProjectSettings/ProjectVersion.txt`, refuses early if the project
is open in the Editor (Unity cannot batch an open project), and on failure prints the error
lines from the batch log instead of the whole log:

```
$ python unity.py run --project D:\probe --method Probe.Boom --confirm
FAILED (exit code 1), 1 error line(s):
InvalidOperationException: probe failure
fix: start with the first error above; full log: ...\agent_cli_unity_batch.log
```

Settings: `UNITY_EDITOR_ROOT` (folder with one sub-folder per Editor version, default
`%ProgramFiles%\Unity\Hub\Editor`), `UNITY_EDITOR_LOG`.

## Using it from an agent

Put the folder somewhere the agent can run it and add a few lines to its instructions, e.g.:

```
For Android use `python <kit>/emu.py`, for Unity use `python <kit>/unity.py` (see --help).
Never add --confirm unless the user approved that exact action in this conversation.
After a tap, run `emu.py ui` again to verify the result.
```

## What has actually been run

Tested on Windows 10, Python 3.10.

- `unity.py projects / status / log` against Unity 2022.3 with a project open.
- `unity.py run`: plan-only, a succeeding method and a throwing method, on a throwaway project.
- `emu.py status / boot (already running) / ui / shot` and the error paths against a running SDK emulator.
- The `tap` decision path (exact vs. substring match, guard, exit codes, tap coordinates) is
  covered by unit tests with `adb` replaced by a recorder.
- **Not yet verified on a device in this release:** `push`, `type`, `key`, `open`, a cold `boot`,
  and a real `tap`. macOS/Linux are untested; `unity.py status/run` use Windows-only checks.

```
python -m unittest discover -s tests
```

## Limits

- `emu.py` reads the accessibility tree (`uiautomator dump`); screens that expose no text
  (games, some WebViews, video) return little or nothing. Use `shot` there.
- `type` cannot enter non-ASCII text.
- `unity.py log` is a line filter (`error CS####`, `Exception:` ...), not a parser.

## 한국어 요약

API나 MCP가 없는 앱을 AI 에이전트가 화면 클릭 없이 다루도록 만든 명령줄 도구 2개입니다.

- `emu.py`: 안드로이드 에뮬레이터를 adb로 조작합니다. 화면에 보이는 글자로 요소를 찾아 누르고, 파일 넣기와 캡처를 합니다.
- `unity.py`: Unity 창 없이 프로젝트 목록, 열림 여부, 컴파일 오류를 읽고 배치 메서드를 실행합니다.
- 공통 규칙: 출력은 20줄까지, 오류에는 `fix:` 한 줄, 공유·삭제·결제 같은 동작과 Unity 배치 실행은 `--confirm`이 없으면 계획만 출력합니다.
- Windows 10에서 확인했습니다. 실제로 돌려 본 범위는 위 "What has actually been run"에 적었습니다.

## License

MIT
