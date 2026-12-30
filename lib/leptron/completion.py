# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Shell completion: `leptron completion bash|zsh|fish` prints a script, and
the hidden `leptron __complete [--shell=bash] WORD...` prints one candidate
per line for the last word. The protocol and the scripts in completions/ are
the ones the Lepton Runtime's own leptron command used, so whichever copy of a
script is installed works with either program.

Folders are offered with a trailing slash. Values that need a look at the
system (apps, Runtimes, Steam accounts) come from the Library and Leptron's
cache only. Completion never fails and gives up after 0.75 seconds: a problem
gives no candidates."""
import argparse
import contextlib
import io
import os
import shlex
import signal
from pathlib import Path

SHELLS = ("bash", "zsh", "fish")
HERE = Path(__file__).resolve().parent / "completions"
SCRIPT_NAMES = {"bash": "leptron.bash", "zsh": "_leptron", "fish": "leptron.fish"}
APK_TYPES = (".apk", ".apkm", ".xapk", ".zip")
BUNDLE_TYPES = (".tar.gz",)
DEADLINE = 0.75
HIDDEN = {"__complete"}


def script(shell):
    return (HERE / SCRIPT_NAMES[shell]).read_text(encoding="utf-8")


def apps():
    from . import catalogue
    try:
        return sorted(entry["package"] for entry in catalogue.read()["apps"] if entry.get("package"))
    except Exception:  # noqa: BLE001 - completion never fails
        return []


def runtimes():
    from . import discovery
    try:
        found = discovery.discover(run=False, write_cache=False)["runtimes"]
    except Exception:  # noqa: BLE001
        return []
    names = set()
    for entry in found:
        version = str(entry.get("version") or "")
        if version and entry.get("form_factor") == "tv":
            names.add(discovery.short_name(entry))
            continue
        if "-" in version:
            names.add(version.split("-", 1)[1])
        if version:
            names.add(version.lstrip("v"))
    return sorted(names)


def accounts():
    from . import steam_shortcuts
    try:
        from . import steam
        found = steam.resolve()
        if found.state != "found":
            return []
        return sorted(user.name for user, _ in steam_shortcuts.users(found.root))
    except Exception:  # noqa: BLE001
        return []


def values(metavar, dest, current=""):
    """Candidates for an argument, by its metavar or destination."""
    key = (metavar or dest or "").upper()
    if key == "KIND=FILE":
        kind, sep, file = current.partition("=")
        if not sep:
            return [name + "=" for name in ("portrait", "horizontal", "hero", "logo", "icon")]
        return [kind + "=" + item for item in paths(file, (".png", ".jpg", ".jpeg", ".ico"))]
    if key == "VERSION|FILE":
        # A Lepton Runtime: a published version, or a bundle file.
        return paths(current, BUNDLE_TYPES)
    if "|" in key:
        return [item for part in key.split("|") for item in values(part, dest, current)]
    if key in ("APP", "TARGET_APP", "APPS"):
        return apps()
    if key == "R":
        return runtimes()
    if key == "ACCOUNT":
        return accounts()
    if key in ("PATH", "FOLDER", "DIRECTORY", "LIBRARY", "PREVIOUS"):
        return paths(current, ())
    if key in ("FILE", "APK", "ARCHIVE"):
        return paths(current, APK_TYPES if dest != "obb" else (".obb",))
    return []


def paths(prefix, extensions=None):
    """Folders (with a trailing slash) and files with one of EXTENSIONS (all
    files when None; none when empty) that start with PREFIX."""
    shown_parent, _, base = prefix.rpartition("/")
    shown = shown_parent + "/" if "/" in prefix else ""
    folder = Path(os.path.expanduser(shown or "."))
    found = []
    try:
        items = sorted(folder.iterdir())
    except OSError:
        return []
    for item in items:
        if not item.name.startswith(base) or (item.name.startswith(".") and not base.startswith(".")):
            continue
        if item.is_dir():
            found.append(shown + item.name + "/")
        elif extensions is None or item.name.lower().endswith(tuple(extensions)):
            found.append(shown + item.name)
    return found


def subcommands(parser):
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action
    return None


def options(parser):
    found = {}
    for action in parser._actions:
        if action.help == argparse.SUPPRESS:
            continue
        for flag in action.option_strings:
            found[flag] = action
    return found


def positionals(parser):
    return [action for action in parser._actions
            if not action.option_strings and not isinstance(action, argparse._SubParsersAction)]


def candidates(parser, words):
    """WORDS: everything after `leptron`, the last being the word to complete."""
    words = list(words) or [""]
    if words[0] == "help":
        # help takes command names: complete them as commands, without options.
        return [item for item in candidates(parser, words[1:]) if not item.startswith("-")]
    current, before = words[-1], words[:-1]
    expecting = None   # an option that still needs its value
    used = 0           # positionals filled in the current parser
    index = 0
    while index < len(before):
        word = before[index]
        index += 1
        if expecting is not None:
            expecting = None
            continue
        if word.startswith("-"):
            action = options(parser).get(word.split("=", 1)[0])
            if action is not None and action.nargs != 0 and "=" not in word:
                expecting = action
            continue
        group = subcommands(parser)
        if group is not None and word in group.choices:
            parser, used = group.choices[word], 0
            continue
        used += 1
    equals = ""
    if expecting is None and current.startswith("-") and "=" in current:
        flag, current = current.split("=", 1)
        expecting, equals = options(parser).get(flag), flag + "="
        if expecting is None:
            return []
    if expecting is not None:
        found = list(expecting.choices) if expecting.choices else values(expecting.metavar, expecting.dest, current)
        return clean(found, current, equals)
    if current.startswith("-"):
        return sorted(flag for flag in options(parser) if flag.startswith(current))
    found = []
    group = subcommands(parser)
    if group is not None and used == 0:
        found = [name for name in group.choices if name not in HIDDEN]
    else:
        rest = positionals(parser)
        if rest:
            action = rest[min(used, len(rest) - 1)]
            if used < len(rest) or action.nargs in ("*", "+"):
                found = list(action.choices) if action.choices else values(action.metavar, action.dest, current)
    return clean(found, current)


def clean(found, current, equals=""):
    return sorted({equals + item for item in found if isinstance(item, str) and item.startswith(current)
                   and all(ord(char) >= 32 and ord(char) != 127 for char in item)})


def complete(parser, words):
    """Print the candidates for WORDS (after `__complete`). Never fails."""
    def expired(*_):
        raise TimeoutError("completion deadline")
    old = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, DEADLINE)
    try:
        words = list(words)
        if words[:1] == ["--"]:
            words = words[1:]
        if words[:1] and words[0].startswith("--shell="):
            shell, words = words[0], words[1:]
            if shell == "--shell=bash":
                # bash passes words as typed: remove one level of quoting.
                cleaned = []
                for word in words:
                    try:
                        parsed = shlex.split(word, comments=False, posix=True)
                        cleaned.append(parsed[0] if len(parsed) == 1 else word)
                    except ValueError:
                        cleaned.append(word[1:] if word[:1] in ("\"", "'") else word)
                words = cleaned
        with contextlib.redirect_stderr(io.StringIO()):
            result = candidates(parser, words)
        if result:
            print("\n".join(result))
    except (Exception, SystemExit):  # noqa: BLE001 - completion never fails
        pass
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)
    return 0
