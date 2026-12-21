# SPDX-License-Identifier: MIT
# Copyright (c) 2026, Valve Corporation
# Copyright (c) 2026 The Leptron contributors
# Valve's licence notice: LICENSES/Valve-MIT.txt
"""Steam shortcuts for Library apps: add, remove and list (decision 2e.7 §3.9).

Derived from Lepton's own shortcut writer and reader; PROVENANCE.md names
the files and the revision.

A shortcut's target is the app's Library APK, and its Steam compatibility
tool is the app's Lepton Runtime. The Runtime gives a Library APK its one App
Profile, so Steam, Gaming Mode and 'leptron run' share the app's data.

Steam rewrites shortcuts.vdf and config.vdf from memory when it exits, so
they are changed only while Steam is not running, atomically, with a
.leptron-backup copy of the previous file. Unknown file shapes are refused
rather than rewritten.
"""
import os
from pathlib import Path
import re
import struct
import tempfile
import zlib

SHORTCUT_APPID = 0x80000000
STEAM_ID64_BASE = 76561197960265728
STEAM_SECTION = ("installconfigstore", "software", "valve", "steam")
MAX_FILE = 64 << 20


class SteamError(ValueError):
    def __init__(self, reason, message, **details):
        super().__init__(message)
        self.reason, self.details = reason, details


# ---------------------------------------------------------------- Steam state

def proc_root():
    return Path(os.environ.get("LEPTRON_PROC_ROOT") or "/proc")


def steam_running():
    """True while this user's Steam client runs."""
    uid = os.getuid()
    root = proc_root()
    try:
        entries = list(root.iterdir())
    except OSError:
        return False
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != uid:
                continue
            comm = (entry / "comm").read_text().strip()
        except (OSError, UnicodeError):
            continue
        if comm in {"steam", "steam.sh", "steamwebhelper"}:
            return True
    return False


def vdf_text_value(block, key):
    match = re.search(r'"%s"\s*"((?:[^"\\\n]|\\.)*)"' % re.escape(key), block, re.I)
    if not match:
        return ""
    value = re.sub(r"\\(.)", lambda m: {"n": " ", "t": " "}.get(m.group(1), m.group(1)), match.group(1))
    return " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", value).split())


def users(steam):
    """[(userdata folder, profile name)] of this Steam's accounts."""
    userdata = Path(steam) / "userdata"
    found = sorted((p for p in userdata.iterdir() if p.is_dir() and p.name.isdigit() and p.name != "0"),
                   key=lambda p: int(p.name)) if userdata.is_dir() else []
    names = {}
    try:
        text = (Path(steam) / "config/loginusers.vdf").read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    for match in re.finditer(r'"(\d{17})"\s*\{([^{}]*)\}', text):
        label = vdf_text_value(match.group(2), "PersonaName") or vdf_text_value(match.group(2), "AccountName")
        if label:
            names[str(int(match.group(1)) - STEAM_ID64_BASE)] = label
    return [(user, names.get(user.name, "")) for user in found]


def account_text(user, name):
    return "{} (account ID {})".format(name, user.name) if name else "Steam account ID {}".format(user.name)


def select_user(steam, requested=None, ask=None):
    """The account to change: --steam-account (ID or name), the only one, or
    the person's choice. Several accounts and no way to ask: refuse."""
    accounts = users(steam)
    if not accounts:
        raise SteamError("steam-no-account", "No Steam account was found. Start Steam, sign in, exit Steam, then "
                         "try again.")
    if requested:
        matches = [(user, name) for user, name in accounts
                   if requested in (user.name, name) or os.path.realpath(requested) == str(user.resolve())]
        if len(matches) != 1:
            raise SteamError("steam-account", "Choose one of these Steam accounts with --steam-account: {}.".format(
                "; ".join(account_text(u, n) for u, n in accounts)), accounts=[u.name for u, _ in accounts],
                account_labels=[account_text(u, n) for u, n in accounts])
        return matches[0]
    if len(accounts) == 1:
        return accounts[0]
    if ask is not None:
        index = ask("Which Steam account?", [account_text(u, n) for u, n in accounts])
        if index is not None:
            return accounts[index]
    raise SteamError("steam-account", "This Steam has several accounts. Choose one with --steam-account: {}.".format(
        "; ".join(account_text(u, n) for u, n in accounts)), accounts=[u.name for u, _ in accounts],
        account_labels=[account_text(u, n) for u, n in accounts])


# ---------------------------------------------------------------- binary VDF (shortcuts.vdf)

def cstr(data, index):
    end = data.find(b"\x00", index)
    if end < 0:
        raise ValueError("Malformed Steam binary VDF: unterminated string")
    return data[index:end].decode("utf-8"), end + 1


def read_binary(data, entries=None):
    """(shortcuts, data, offset of the root's closing byte). ENTRIES, if
    given, receives [(name, start, value start, end)] of each shortcut."""
    if not data:
        return {}, b"", 0
    if data[:11] != b"\x00shortcuts\x00":
        raise ValueError("Unrecognised shortcuts.vdf; Leptron does not change it")

    def node(pos, depth=0):
        fields = {}
        while pos < len(data):
            start = pos
            kind = data[pos]
            pos += 1
            if kind == 8:
                return fields, pos
            key, pos = cstr(data, pos)
            if kind == 0:
                value_start = pos
                value, pos = node(pos, depth + 1)
                if entries is not None and depth == 0:
                    entries.append((key, start, value_start, pos))
            elif kind == 1:
                value, pos = cstr(data, pos)
            elif kind == 2:
                if pos + 4 > len(data):
                    raise ValueError("Truncated VDF integer")
                value = struct.unpack_from("<I", data, pos)[0]
                pos += 4
            elif kind == 7:
                if pos + 8 > len(data):
                    raise ValueError("Truncated VDF integer")
                value = struct.unpack_from("<Q", data, pos)[0]
                pos += 8
            else:
                raise ValueError("Unsupported field type {} in shortcuts.vdf; Leptron does not change it".format(kind))
            fields[key] = value
        raise ValueError("Truncated shortcuts.vdf")

    root, end = node(11)
    if data[end:] not in (b"", b"\x08"):
        raise ValueError("Unexpected bytes after the shortcuts in shortcuts.vdf")
    return root, data, end - 1


def string(key, value):
    return b"\x01" + key.encode() + b"\x00" + value.encode() + b"\x00"


def integer(key, value):
    return b"\x02" + key.encode() + b"\x00" + struct.pack("<I", value)


def shortcut_entry(slot, appid, name, target, options="", icon=""):
    content = b"\x00" + str(slot).encode() + b"\x00"
    content += integer("appid", appid)
    for key, value in (("AppName", name), ("Exe", '"{}"'.format(target)), ("StartDir", '"{}"'.format(target.parent)),
                       ("icon", icon), ("ShortcutPath", ""), ("LaunchOptions", options)):
        content += string(key, value)
    for key, value in (("IsHidden", 0), ("AllowDesktopConfig", 1), ("AllowOverlay", 1), ("OpenVR", 0), ("Devkit", 0)):
        content += integer(key, value)
    content += string("DevkitGameID", "")
    content += integer("DevkitOverrideAppID", 0)
    content += integer("LastPlayTime", 0)
    content += b"\x00tags\x00\x08\x08"
    return content


def appid(target, name):
    """The AppID Steam gives a shortcut to TARGET named NAME."""
    return zlib.crc32(('"{}"{}'.format(target, name)).encode("utf-8")) | SHORTCUT_APPID


def target_of(entry):
    return str(entry.get("Exe", "")).strip('"')


# ---------------------------------------------------------------- text VDF with positions (config.vdf)

def text_vdf(text):
    """(data, spans): nested dictionaries and each case-folded key path's
    (start, end) in TEXT, so a change keeps every other byte."""
    token = re.compile(r'\s+|//[^\n]*|"(?:[^"\\]|\\.)*"|[{}]|[^\s{}"]+')
    tokens = []
    end = 0
    for match in token.finditer(text):
        if match.start() != end:
            raise ValueError("Malformed text VDF")
        end = match.end()
        value = match.group()
        if value.isspace() or value.startswith("//"):
            continue
        if value.startswith('"'):
            value = re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t", "r": "\r"}.get(m.group(1), m.group(1)),
                           value[1:-1])
        tokens.append((value, match.start(), match.end(), match.group() in ("{", "}")))
    if end != len(text):
        raise ValueError("Malformed text VDF string")
    spans, index = {}, 0

    def node(path=(), nested=False):
        nonlocal index
        data, keys = {}, set()
        while index < len(tokens):
            key, start, stop, brace = tokens[index]
            index += 1
            if brace:
                if key == "}" and nested:
                    return data, stop
                raise ValueError("Unexpected VDF brace")
            folded = key.casefold()
            if folded in keys or index >= len(tokens):
                raise ValueError("Duplicate key or missing value in text VDF: " + key)
            keys.add(folded)
            value, vstart, vend, brace = tokens[index]
            index += 1
            if brace:
                if value != "{":
                    raise ValueError("Missing VDF value")
                value, vend = node(path + (folded,), True)
            data[key] = value
            spans[path + (folded,)] = (start, vend)
        if nested:
            raise ValueError("Unterminated text VDF object")
        return data, len(text)

    data, _ = node()
    return data, spans


def mapping(text):
    """[(path, mappings)] of CompatToolMapping sections, and the spans."""
    data, spans = text_vdf(text)
    found = []

    def visit(value, path=()):
        for key, item in value.items():
            here = path + (key.casefold(),)
            if key.casefold() == "compattoolmapping":
                if not isinstance(item, dict):
                    raise ValueError("Unexpected Steam compatibility tool mapping in Steam's config.vdf")
                found.append((here, item))
            elif isinstance(item, dict):
                visit(item, here)
    visit(data)
    if len(found) > 1:
        raise ValueError("Steam's config.vdf has more than one Steam compatibility tool mapping; Leptron does not "
                         "change it")
    return found, spans


def with_mapping_block(text):
    found, spans = mapping(text)
    if found:
        return text
    span = spans.get(STEAM_SECTION)
    if span is None or text[span[1] - 1] != "}":
        raise SteamError("steam-config", "Steam's config.vdf has no Software/Valve/Steam section. Start Steam once, "
                         "exit it, then try again.")
    end = span[1] - 1
    indent = "\t" * len(STEAM_SECTION)
    block = indent + '"CompatToolMapping"\n' + indent + "{\n" + indent + "}\n"
    line = text.rfind("\n", 0, end) + 1
    if text[line:end].strip():
        return text[:end] + "\n" + block + text[end:]
    return text[:line] + block + text[line:]


def without_mapping(text, app):
    found, spans = mapping(text)
    if not found:
        return text
    path, mappings = found[0]
    key = next((name for name in mappings if name == str(app)), None)
    if key is None:
        return text
    first, last = spans[path + (key,)]
    return text[:first] + text[last:]


def with_mapping(text, app, tool_id):
    """TEXT with the shortcut APP mapped to the Steam compatibility tool TOOL_ID."""
    text = without_mapping(with_mapping_block(text), app)
    found, spans = mapping(text)
    path, _ = found[0]
    start, end = spans[path]
    closing = text.rfind("}", start, end)
    entry = ('\t\t\t\t\t\t"{}"\n\t\t\t\t\t\t{{\n\t\t\t\t\t\t\t"name"\t\t"{}"\n\t\t\t\t\t\t\t"config"\t\t""\n'
             '\t\t\t\t\t\t\t"priority"\t\t"250"\n\t\t\t\t\t\t}}\n').format(app, tool_id)
    line = text.rfind("\n", 0, closing) + 1
    if text[line:closing].strip():
        return text[:closing] + "\n" + entry + text[closing:]
    return text[:line] + entry + text[line:]


def assignments(steam):
    """{AppID: Steam compatibility tool ID} from Steam's config.vdf."""
    path = Path(steam) / "config/config.vdf"
    if not path.is_file():
        return {}
    found, _ = mapping(path.read_text(encoding="utf-8"))
    result = {}
    for app, value in (found[0][1].items() if found else ()):
        if app.isdigit() and isinstance(value, dict):
            fields = {key.casefold(): item for key, item in value.items()}
            result[int(app)] = fields.get("name", "")
    return result


# ---------------------------------------------------------------- writing

def read_file(path):
    path = Path(path)
    if path.is_symlink():
        raise ValueError("{} is a link; Leptron does not change it".format(path))
    if not path.exists():
        return b""
    if not path.is_file() or path.stat().st_size > MAX_FILE:
        raise ValueError("{} is not a regular Steam file".format(path))
    return path.read_bytes()


def atomic_replace(path, payload):
    path = Path(path)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".leptron-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(temp, mode)
        os.replace(temp, str(path))
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def write(changes):
    """Write CHANGES [(path, original bytes, new bytes)]: each file is
    checked unchanged, backed up, then replaced; a failure puts back the
    files already written."""
    if steam_running():
        raise SteamError("steam-running", "Steam started while Leptron was preparing the change. Exit Steam and try "
                         "again. Nothing was changed.")
    for path, original, _ in changes:
        if read_file(path) != original:
            raise SteamError("steam-changed", "Steam's files changed while Leptron was preparing the change. Try "
                             "again. Nothing was changed.")
    for path, original, _ in changes:
        if original:
            atomic_replace(Path(str(path) + ".leptron-backup"), original)
    done = []
    try:
        for path, original, new in changes:
            atomic_replace(path, new)
            done.append((path, original))
    except Exception:
        for path, original in reversed(done):
            if original:
                atomic_replace(path, original)
            else:
                Path(path).unlink()
        raise


# The Google Play shortcut opens the Play Store in the shortcut's own Android
# data. Its target is fixed under HOME (not XDG_DATA_HOME) so the AppID, and
# with it the installed games and sign-in, never change. The file is the one
# Lepton's own shortcut writer made, byte for byte.
GOOGLE_PLAY_NAME = "Google Play (Lepton)"
GOOGLE_PLAY_PACKAGE = "com.android.vending"
GOOGLE_PLAY_LAUNCH = (
    "# Lepton launch file (written by lepton-add-game --google-play).\n"
    "# The Steam shortcut \"" + GOOGLE_PLAY_NAME + "\" points here: Lepton then opens\n"
    "# this package in the shortcut's own Android data. Do not edit or move.\n"
    "package=" + GOOGLE_PLAY_PACKAGE + "\n"
)
APK_SUFFIXES = (".apk", ".apkm", ".xapk")


def google_play_target():
    return Path.home() / ".local/share/lepton-google-play/google-play.lepton-launch"


def plan_launch_file():
    """(path, original bytes, new bytes) for the Google Play launch file, or
    None when it is already right. Refuses a folder holding APKs: Lepton
    would treat Google Play as that game."""
    path = google_play_target()
    try:
        current = path.read_bytes()
    except OSError:
        current = b""
    wanted = GOOGLE_PLAY_LAUNCH.encode("utf-8")
    if current == wanted:
        return None
    if path.parent.is_dir() and any(item.suffix.lower() in APK_SUFFIXES for item in path.parent.iterdir()):
        raise SteamError("google-play-folder", "{} holds APK files; move them elsewhere and try again. Nothing was "
                         "changed.".format(path.parent))
    return path, current, wanted


CLOSE_STEAM = ("Exit Steam completely (Steam menu > Exit; on a Steam Deck, switch to Desktop Mode and exit Steam "
               "there). Leptron never closes or starts Steam itself.")


def require_closed(ask=None):
    """Refuse while Steam runs. ASK (a terminal prompt) lets the person exit
    Steam and continue; Steam is checked again afterwards (decision G1)."""
    if not steam_running():
        return
    if ask is not None:
        if not ask("Steam is running. " + CLOSE_STEAM + " Then press Enter to continue (Ctrl+C stops)."):
            raise SteamError("cancelled", "Nothing was changed.")
        if not steam_running():
            return
        raise SteamError("steam-running", "Steam is still running. Nothing was changed.")
    raise SteamError("steam-running", "Steam is running. " + CLOSE_STEAM + " Then try again. Nothing was changed.")


def shortcuts_of(user):
    path = Path(user) / "config/shortcuts.vdf"
    data = read_file(path)
    entries, _, _ = read_binary(data)
    return path, data, entries


def plan_add(steam, user, target, name, tool_id, icon=""):
    """What adding a shortcut does, without writing: (changes, details)."""
    target = Path(target)
    if not name or any(char in name for char in "\x00\r\n"):
        raise SteamError("invalid-name", "Choose a shortcut name with visible characters.")
    path, data, entries = shortcuts_of(user)
    existing = [entry for entry in entries.values()
                if isinstance(entry, dict) and os.path.realpath(target_of(entry)) == str(target)]
    if existing:
        raise SteamError("already-in-steam", "{} is already in Steam for this account as \"{}\". Nothing was "
                         "changed.".format(target.name, existing[0].get("AppName", "")),
                         appid=existing[0].get("appid"))
    app = appid(target, name)
    if any(isinstance(entry, dict) and entry.get("appid") == app for entry in entries.values()):
        raise SteamError("appid-collision", "Another shortcut has the same Steam AppID. Choose a different --name.")
    _, data, insertion = read_binary(data)
    slot = 0
    while str(slot) in entries:
        slot += 1
    new = data[:insertion] + shortcut_entry(slot, app, name, target, icon=str(icon or "")) + (data[insertion:] if data else b"\x08")
    if not data:
        new = b"\x00shortcuts\x00" + new + b"\x08"
    read_binary(new)  # never write what cannot be read back
    config = Path(steam) / "config/config.vdf"
    if not config.is_file():
        raise SteamError("steam-config", "Steam's config.vdf was not found. Start Steam once, exit it, then try again.")
    original_config = read_file(config)
    new_config = with_mapping(original_config.decode("utf-8"), app, tool_id).encode("utf-8")
    reused = (Path(steam) / "steamapps/compatdata" / str(app)).is_dir()
    return [(path, data, new), (config, original_config, new_config)], {"appid": app, "reused_compatdata": reused}


def field_spans(data, start, end):
    """{lower-case key: (type, value start, value end)} of the fields of the
    shortcut whose value runs from START to END."""
    spans = {}
    pos = start
    while pos < end - 1:
        kind = data[pos]
        name, value = cstr(data, pos + 1)
        if kind == 0:
            depth, pos = 1, value
            while depth and pos < end:  # skip a nested list such as tags
                if data[pos] == 8:
                    depth -= 1
                    pos += 1
                elif data[pos] == 0:
                    depth += 1
                    pos = cstr(data, pos + 1)[1]
                elif data[pos] == 1:
                    pos = cstr(data, cstr(data, pos + 1)[1])[1]
                elif data[pos] == 2:
                    pos = cstr(data, pos + 1)[1] + 4
                elif data[pos] == 7:
                    pos = cstr(data, pos + 1)[1] + 8
                else:
                    raise ValueError("Unexpected fields in shortcuts.vdf; Leptron does not change it")
            continue
        if kind == 1:
            after = cstr(data, value)[1]
        elif kind == 2:
            after = value + 4
        elif kind == 7:
            after = value + 8
        else:
            raise ValueError("Unexpected fields in shortcuts.vdf; Leptron does not change it")
        spans[name.lower()] = (kind, value, after)
        pos = after
    return spans


def plan_icon(user, appid, icon):
    """(path, original, new) setting the icon of shortcut APPID in USER's
    shortcuts.vdf to ICON, or None when it already is."""
    path, data, entries = shortcuts_of(user)
    spans = []
    read_binary(data, spans)
    for name, start, value_start, end in spans:
        entry = entries[name]
        if not isinstance(entry, dict) or entry.get("appid") != appid:
            continue
        if entry.get("icon", entry.get("Icon")) == str(icon):
            return None
        fields = field_spans(data, value_start, end)
        value = str(icon).encode("utf-8") + b"\x00"
        if "icon" in fields and fields["icon"][0] == 1:
            _, begin, after = fields["icon"]
            new = data[:begin] + value + data[after:]
        else:
            new = data[:end - 1] + b"\x01icon\x00" + value + data[end - 1:]
        read_binary(new)
        return path, data, new
    raise SteamError("not-in-steam", "The shortcut changed in Steam. Try again. Nothing was changed.")


def plan_remove(steam, target):
    """(changes, removed [{user, appid, name}]) for every account's shortcuts
    to TARGET, and their Steam compatibility tool mappings."""
    target = os.path.realpath(str(target))
    changes, removed = [], []
    for user, _ in users(steam):
        path = Path(user) / "config/shortcuts.vdf"
        data = read_file(path)
        if not data:
            continue
        spans = []
        entries, _, _ = read_binary(data, spans)
        if len(spans) != len(entries):
            raise ValueError("Unexpected fields in {}; Leptron does not change it".format(path))
        kept, gone = [], []
        for name, start, value_start, end in spans:
            entry = entries[name]
            if isinstance(entry, dict) and os.path.realpath(target_of(entry)) == target:
                gone.append(entry)
            else:
                kept.append((value_start, end))
        if not gone:
            continue
        body = b"".join(b"\x00" + str(index).encode() + b"\x00" + data[value_start:end]
                        for index, (value_start, end) in enumerate(kept))
        new = b"\x00shortcuts\x00" + body + data[spans[-1][3]:]
        read_binary(new)
        changes.append((path, data, new))
        removed += [{"user": user.name, "appid": entry.get("appid"), "name": entry.get("AppName", "")}
                    for entry in gone]
    if removed:
        config = Path(steam) / "config/config.vdf"
        if config.is_file():
            original = read_file(config)
            text = original.decode("utf-8")
            for item in removed:
                text = without_mapping(text, item["appid"])
            if text.encode("utf-8") != original:
                changes.append((config, original, text.encode("utf-8")))
    return changes, removed


def plan_update(steam, appids, tool_id):
    """The config.vdf change that maps every AppID in APPIDS to TOOL_ID, or []
    when they already are. Shortcuts themselves are not changed."""
    config = Path(steam) / "config/config.vdf"
    if not config.is_file():
        raise SteamError("steam-config", "Steam's config.vdf was not found. Start Steam once, exit it, then try again.")
    original = read_file(config)
    text = original.decode("utf-8")
    for app in sorted(set(appids)):
        text = with_mapping(text, app, tool_id)
    new = text.encode("utf-8")
    return [] if new == original else [(config, original, new)]


def lepton_tool(tool_id):
    return isinstance(tool_id, str) and tool_id.startswith("lepton_")


def listing(steam, targets, everything=False):
    """Shortcuts whose target is one of TARGETS {path: package}, for every
    account: [{kind, package, user, account, appid, name, tool, target}],
    and whether every account's shortcuts could be read. EVERYTHING adds
    the Google Play shortcut and External Apps (an APK outside the Library,
    or any shortcut run by a Lepton Runtime): kind google-play or external."""
    wanted = {os.path.realpath(str(path)): package for path, package in targets.items()}
    google_play = os.path.realpath(str(google_play_target()))
    tools = {}
    try:
        tools = assignments(steam)
    except (OSError, ValueError, UnicodeError):
        pass
    rows, complete = [], True
    for user, name in users(steam):
        try:
            _, _, entries = shortcuts_of(user)
        except (OSError, ValueError, UnicodeError):
            complete = False
            continue
        for entry in entries.values():
            if not isinstance(entry, dict):
                continue
            target = os.path.realpath(target_of(entry))
            package, kind = wanted.get(target), "library"
            tool = tools.get(entry.get("appid"))
            if not package and everything:
                if target == google_play:
                    package, kind = GOOGLE_PLAY_PACKAGE, "google-play"
                elif target.lower().endswith(APK_SUFFIXES) or lepton_tool(tool):
                    kind = "external"
                else:
                    continue
            elif not package:
                continue
            rows.append({"kind": kind, "package": package, "user": user.name, "account": name,
                         "appid": entry.get("appid"), "name": entry.get("AppName", ""), "tool": tool,
                         "target": target})
    return rows, complete
