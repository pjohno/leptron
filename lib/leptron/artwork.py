# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Steam artwork for Lepton shortcuts.

The bundled APK reader renders the app's icon and generated covers (the icon
on a two-colour gradient); Leptron adds the app's name, a phone and a computer. Results are cached by the APK's and the
reader's sha256. Leptron records the sha256 of every file it puts in Steam's
grid folder and only ever replaces or removes those: artwork that someone
else put there is left alone and reported.
"""
import hashlib
import json
import os
import shutil
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path

from leptron import paths

# kind: (grid file suffix, rendered file, description, formats people may give)
KINDS = {
    "portrait": ("p", "portrait.png", "portrait cover (600 x 900)", ("png", "jpg")),
    "horizontal": ("", "horizontal.png", "horizontal cover (920 x 430)", ("png", "jpg")),
    "hero": ("_hero", "hero.png", "hero image (1920 x 620)", ("png", "jpg")),
    "logo": ("_logo", "logo.png", "logo (transparent PNG)", ("png",)),
    "icon": ("_icon", "icon.png", "icon (PNG or ICO)", ("png", "ico")),
}
SIZES = {"portrait.png": (600, 900), "horizontal.png": (920, 430), "hero.png": (1920, 620),
         "logo.png": (400, 400), "icon.png": (512, 512)}
EXTENSIONS = ("png", "jpg", "jpeg", "ico")
MAX_IMAGE = 50 << 20
MAX_SPLIT_APK = 512 << 20
RENDER_TIMEOUT = 60


class ArtworkError(ValueError):
    pass


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(str(path), "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def image_format(path):
    """(format, width, height) of a PNG, JPEG or ICO file, by its content."""
    path = Path(path)
    if not path.is_file():
        raise ArtworkError("Not a file: {}".format(path))
    size = path.stat().st_size
    if size == 0 or size > MAX_IMAGE:
        raise ArtworkError("{} is empty or larger than {} MB.".format(path, MAX_IMAGE >> 20))
    data = path.read_bytes()
    if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        width, height = struct.unpack(">II", data[16:24])
        if width and height:
            return "png", width, height
    elif data[:3] == b"\xff\xd8\xff":
        pos = 2
        while pos + 9 < len(data):
            if data[pos] != 0xFF:
                break
            marker = data[pos + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                pos += 2
                continue
            length = struct.unpack(">H", data[pos + 2:pos + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                height, width = struct.unpack(">HH", data[pos + 5:pos + 9])
                if width and height:
                    return "jpg", width, height
                break
            pos += 2 + length
    elif data[:4] == b"\x00\x00\x01\x00" and len(data) >= 22 and struct.unpack("<H", data[4:6])[0] > 0:
        return "ico", data[6] or 256, data[7] or 256
    raise ArtworkError("{} is not a PNG, JPEG or ICO image.".format(path))


def choices(values):
    """{kind: (path, format)} from KIND=FILE arguments, all checked."""
    chosen = {}
    for value in values or ():
        kind, sep, file = value.partition("=")
        if not sep or kind not in KINDS or not file:
            raise ArtworkError("--artwork expects KIND=FILE, with KIND one of: {}.".format(", ".join(KINDS)))
        if kind in chosen:
            raise ArtworkError("--artwork {} is given twice.".format(kind))
        path = Path(os.path.abspath(os.path.expanduser(file)))
        fmt = image_format(path)[0]
        if fmt not in KINDS[kind][3]:
            raise ArtworkError("{}: the {} must be {}, not {}.".format(
                path, KINDS[kind][2], " or ".join(f.upper() for f in KINDS[kind][3]), fmt.upper()))
        chosen[kind] = (path, fmt)
    return chosen


def helper():
    path = Path(__file__).with_name("apk-info-extractor")
    if not path.is_file() or not os.access(str(path), os.X_OK):
        raise ArtworkError("The bundled APK reader is missing. Reinstall Leptron.")
    return path


def cache_root():
    return paths.cache_dir() / "artwork"


def complete(folder):
    return (folder / "report.json").is_file() and all((folder / name).is_file() for name in SIZES)


def png_size(path):
    with open(str(path), "rb") as handle:
        head = handle.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", head[16:24])


def render(source, refresh=False, title=None):
    """(folder, report) of the artwork rendered from SOURCE (.apk or .apkm),
    from the cache when it has it."""
    source = Path(source)
    tool = helper()
    key = "{}-{}".format(sha256_file(source), sha256_file(tool)[:16])
    from leptron import artwork_text
    title = artwork_text.display_title(title)
    if title:
        key += "-title3-" + sha256_bytes(title.encode("utf-8"))[:24]
    folder = cache_root() / key
    if refresh and folder.is_dir():
        shutil.rmtree(str(folder))
    if not complete(folder):
        folder.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".render-", dir=str(folder.parent)) as scratch:
            scratch = Path(scratch)
            out = scratch / "out"
            out.mkdir()
            command = [str(tool), "--artwork", str(out)]
            base = source
            if source.suffix.lower() == ".apkm":
                base, splits = unpack_apkm(source, scratch / "in")
                for split in splits:
                    command += ["--split-apk", str(split)]
            command.append(str(base))
            try:
                result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                        errors="replace", timeout=RENDER_TIMEOUT)
            except subprocess.TimeoutExpired:
                raise ArtworkError("Rendering the artwork took too long.") from None
            except OSError as exc:
                raise ArtworkError("The bundled APK reader could not start: {}".format(exc)) from None
            if result.returncode:
                message = (result.stderr or result.stdout).strip()[:500]
                raise ArtworkError("The artwork could not be rendered: {}".format(message or "unknown error"))
            try:
                report = json.loads(result.stdout)
            except ValueError:
                raise ArtworkError("The APK reader returned an unexpected artwork report.") from None
            if not isinstance(report, dict):
                raise ArtworkError("The APK reader returned an unexpected artwork report.")
            for name, size in SIZES.items():
                if png_size(out / name) != size:
                    raise ArtworkError("The rendered {} is not a {}x{} PNG.".format(name, *size))
            if title:
                if not artwork_text.label(out, title, report["colors"], report.get("banner")):
                    report.setdefault("notes", []).append("Pango/Cairo unavailable, generated artwork without names.")
            (out / "report.json").write_text(json.dumps(report, sort_keys=True) + "\n", encoding="utf-8")
            try:
                os.replace(str(out), str(folder))
            except OSError:
                if not complete(folder):
                    raise
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    return folder, report


def unpack_apkm(source, folder):
    """base.apk and its split_*.apk from a Library .apkm, into FOLDER."""
    folder.mkdir()
    base, splits = None, []
    with zipfile.ZipFile(str(source)) as archive:
        for index, info in enumerate(archive.infolist()):
            name = info.filename
            if "/" in name or not name.lower().endswith(".apk"):
                continue
            if info.file_size > MAX_SPLIT_APK:
                # Large game asset packs need not block the base icon or
                # artwork in smaller density splits. Never unpack them.
                if name != "base.apk":
                    continue
                raise ArtworkError("{} in {} is too large to read artwork from.".format(name, source.name))
            target = folder / ("base.apk" if name == "base.apk" else "split-{}.apk".format(index))
            with archive.open(info) as data, target.open("xb") as out:
                shutil.copyfileobj(data, out, 1 << 20)
            if name == "base.apk":
                base = target
            else:
                splits.append(target)
    if base is None:
        raise ArtworkError("{} has no base.apk.".format(source.name))
    return base, splits


# Recorded artwork: data/leptron/steam-artwork.json
# {"<userdata folder>:<appid>": {"<kind>": {"name": file name, "sha256": ..., "source": generated|user}}}

def state_file():
    return paths.data_dir() / "steam-artwork.json"


def load_state():
    try:
        value = json.loads(state_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise ArtworkError("Leptron's artwork record {} is unreadable. Move it away to start a new one."
                           .format(state_file())) from None
    return value if isinstance(value, dict) else {}


def save_state(state):
    path = state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".steam-artwork-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(state, out, indent=1, sort_keys=True)
            out.write("\n")
        os.replace(temp, str(path))
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def key(user, appid):
    return "{}:{}".format(os.path.realpath(str(user)), int(appid))


def grid_folder(user):
    return Path(user) / "config/grid"


def grid_files(user, appid, kind):
    base = "{}{}".format(int(appid), KINDS[kind][0])
    grid = grid_folder(user)
    return [grid / "{}.{}".format(base, ext) for ext in EXTENSIONS if (grid / "{}.{}".format(base, ext)).is_file()]


def ours(path, recorded):
    try:
        return bool(recorded) and path.name == recorded.get("name") and sha256_file(path) == recorded.get("sha256")
    except OSError:
        return False


def plan(user, appid, rendered=None, chosen=None):
    """What putting artwork in Steam does for one shortcut:
    {"writes": [(path, bytes, kind, source)], "removes": [path],
     "kept": [(kind, path)], "icon": icon path or None}. RENDERED is the
    folder of generated artwork (or None), CHOSEN {kind: (path, format)}."""
    chosen = chosen or {}
    recorded = load_state().get(key(user, appid), {})
    result = {"writes": [], "removes": [], "kept": [], "unchanged": [], "icon": None}
    for kind, (suffix, rendered_name, _, _) in KINDS.items():
        if kind in chosen:
            data, ext, source = chosen[kind][0].read_bytes(), chosen[kind][1], "user"
        elif rendered is not None:
            data, ext, source = (Path(rendered) / rendered_name).read_bytes(), "png", "generated"
        else:
            continue
        existing = grid_files(user, appid, kind)
        mine = [path for path in existing if ours(path, recorded.get(kind))]
        foreign = [path for path in existing if path not in mine]
        if foreign:
            result["kept"].append((kind, foreign[0]))
            continue
        if kind not in chosen and mine and recorded[kind].get("source") == "user":
            # The person's own image stays until they choose another.
            result["unchanged"].append(kind)
            if kind == "icon":
                result["icon"] = mine[0]
            continue
        target = grid_folder(user) / "{}{}.{}".format(int(appid), suffix, ext)
        if mine == [target] and recorded[kind].get("sha256") == sha256_bytes(data):
            result["unchanged"].append(kind)
        else:
            result["writes"].append((target, data, kind, source))
            result["removes"] += [path for path in mine if path != target]
        if kind == "icon":
            result["icon"] = target
    return result


def apply(user, appid, planned):
    """Write a plan from plan(): only files it names; records each one."""
    from leptron import steam_shortcuts as shortcuts
    state = load_state()
    record = state.setdefault(key(user, appid), {})
    try:
        for target, data, kind, source in planned["writes"]:
            shortcuts.atomic_replace(target, data)
            record[kind] = {"name": target.name, "sha256": sha256_bytes(data), "source": source}
        for path in planned["removes"]:
            path.unlink()
    finally:
        save_state(state)
    return [kind for _, _, kind, _ in planned["writes"]]


def forget(user, appid):
    """Remove the artwork Leptron put in Steam for a shortcut that is gone:
    (removed paths, kept paths). Files that changed since are kept."""
    state = load_state()
    recorded = state.pop(key(user, appid), {})
    removed, kept = [], []
    for kind in KINDS:
        for path in grid_files(user, appid, kind):
            if ours(path, recorded.get(kind)):
                path.unlink()
                removed.append(path)
            else:
                kept.append(path)
    save_state(state)
    return removed, kept
