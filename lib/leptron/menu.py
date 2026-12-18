# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Desktop launchers and the Runtime's original lepton-menu receipts."""
import hashlib
import json
import os
import tempfile
from pathlib import Path

from leptron import artwork, library_format as fmt, paths


def identity(library_id, package):
    return hashlib.sha256((library_id + "\0" + package).encode()).hexdigest()


def files(key, legacy):
    folder = paths.menu_dir(legacy)
    stem = ("leptron-game-" if legacy else "leptron-app-") + key
    return (folder / (key + ".json"), paths.applications_dir() / (stem + ".desktop"),
            (folder if legacy else paths.icons_dir()) / (key + ".png"))


def text(value):
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("Control character in desktop entry.")
    return value.replace("\\", "\\\\")


def argument(value):
    # Exec arguments are unescaped twice, first as strings, then as arguments.
    value = text(text(value)).replace("%", "%%")
    for char in ('"', '`', '$'):
        value = value.replace(char, "\\\\" + char)
    return '"' + value + '"'


def desktop(name, package, icon):
    program = paths.current_link() / "bin/leptron"
    return ("[Desktop Entry]\nType=Application\nName={}\nExec={} run {}\nIcon={}\n"
            "Terminal=false\nCategories=Game;\nX-Leptron-Managed=1\n".format(
                text(name), argument(str(program)), package, text(icon))).encode()


def checked(path, limit):
    fmt.real_dir(path.parent)
    fmt.regular(path)
    if path.stat().st_size > limit:
        raise ValueError("Oversized menu file: {}".format(path))
    return path.read_bytes()


def read(key, legacy, library_id=None):
    receipt, entry, image = files(key, legacy)
    if not fmt.exists(receipt):
        return None
    record = json.loads(checked(receipt, 65536))
    if (not isinstance(record, dict) or record.get("schema_version") != 1 or record.get("id") != key
            or not isinstance(record.get("library"), dict) or not isinstance(record["library"].get("id"), str)
            or not isinstance(record.get("package"), str) or not fmt.PACKAGE.fullmatch(record["package"])
            or identity(record["library"]["id"], record["package"]) != key):
        raise ValueError("Invalid menu receipt: {}".format(receipt))
    if library_id is not None and record["library"]["id"] != library_id:
        return None
    icon = record.get("icon")
    if (icon not in ("applications-games", str(image))
            or not fmt.DIGEST.fullmatch(str(record.get("desktop_sha256")))
            or (icon == str(image) and not fmt.DIGEST.fullmatch(str(record.get("icon_sha256"))))):
        raise ValueError("Invalid menu receipt: {}".format(receipt))
    if fmt.exists(image) and (icon != str(image) or
                              artwork.sha256_bytes(checked(image, artwork.MAX_IMAGE)) != record.get("icon_sha256")):
        raise ValueError("Menu icon changed. Preserved {}".format(image))
    if fmt.exists(entry):
        data = checked(entry, 65536)
        if (artwork.sha256_bytes(data) != record.get("desktop_sha256")
                or b"X-Leptron-Managed=1" not in data.splitlines()):
            raise ValueError("Menu entry changed. Preserved {}".format(entry))
    return record


def records(library_id, package=None, legacy=None):
    result = []
    for old in ([False, True] if legacy is None else [legacy]):
        folder = paths.menu_dir(old)
        if not fmt.exists(folder):
            continue
        fmt.real_dir(folder)
        keys = [identity(library_id, package)] if package else sorted(
            file.stem for file in folder.glob("*.json") if fmt.DIGEST.fullmatch(file.stem))
        for key in keys:
            record = read(key, old, library_id)
            if record:
                result.append((old, record))
    return result


def describe(old, record):
    _, entry, _ = files(record["id"], old)
    name = record["package"]
    if entry.exists():
        lines = checked(entry, 65536).decode().splitlines()
        name = next((line[5:].replace("\\\\", "\\") for line in lines if line.startswith("Name=")), name)
    return dict(package=record["package"], name=name, legacy=old, path=str(entry), present=entry.exists())


def publish(path, data, previous=None):
    """Create without clobbering, or replace an unchanged managed file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fmt.real_dir(path.parent)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            if previous is None:
                os.link(temp, path)
            else:
                if artwork.sha256_bytes(checked(path, artwork.MAX_IMAGE)) != previous:
                    raise ValueError("Menu file changed. Preserved {}".format(path))
                os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def remove(rows):
    for old, record in rows:
        key = record["id"]
        if read(key, old) != record:
            raise ValueError("Menu receipt changed. Review the menu again.")
        receipt, entry, image = files(key, old)
        entry.unlink(missing_ok=True)
        if record["icon"] == str(image):
            image.unlink(missing_ok=True)
        receipt.unlink()


def destination(key):
    """Check both reserved filenames, including during a bulk preview."""
    _, entry, image = files(key, False)
    current = read(key, False)
    for path in (entry, image):
        if not current and fmt.exists(path):
            raise ValueError("Preserved unrelated file: {}".format(path))
    return current


def install(chosen, package, name, folder, old):
    key = identity(chosen[1], package)
    receipt, entry, image = files(key, False)
    current = destination(key)
    icon = None
    if old:
        name = describe(True, old)["name"]
        source = files(key, True)[2]
        if old["icon"] == str(source):
            icon = checked(source, artwork.MAX_IMAGE)
            if artwork.sha256_bytes(icon) != old["icon_sha256"]:
                raise ValueError("The original icon changed.")
    elif folder:
        icon = checked(folder / "icon.png", artwork.MAX_IMAGE)
    elif current and image.exists():
        icon = checked(image, artwork.MAX_IMAGE)
    icon_name = str(image) if icon else "applications-games"
    data = desktop(name, package, icon_name)
    record = dict(schema_version=1, id=key, package=package, library=dict(id=chosen[1], path=str(chosen[0])),
                  desktop_sha256=artwork.sha256_bytes(data), icon=icon_name,
                  icon_sha256=artwork.sha256_bytes(icon) if icon else None)
    if read(key, False) != current:
        raise ValueError("Menu entry changed. Try again.")
    # Keep the old launcher usable until its replacement is complete.
    # Snapshot only files covered by the receipt for rollback on I/O errors.
    changes = [(image, icon), (entry, data), (receipt, (json.dumps(record, sort_keys=True) + "\n").encode())]
    undo = []
    try:
        for path, payload in changes:
            before = checked(path, artwork.MAX_IMAGE) if current and fmt.exists(path) else None
            if before is not None:
                if path == receipt:
                    owned = json.loads(before) == current
                else:
                    field = "icon_sha256" if path == image else "desktop_sha256"
                    owned = artwork.sha256_bytes(before) == current.get(field)
                if not owned:
                    raise ValueError("Menu file changed. Preserved {}".format(path))
            if before == payload:
                continue
            if payload is None:
                path.unlink()
            else:
                publish(path, payload, artwork.sha256_bytes(before) if before is not None else None)
            undo.append((path, before, payload))
    except (OSError, ValueError):
        for path, before, payload in reversed(undo):
            if before is None:
                if artwork.sha256_bytes(checked(path, artwork.MAX_IMAGE)) == artwork.sha256_bytes(payload):
                    path.unlink()
            else:
                publish(path, before, artwork.sha256_bytes(payload) if payload else None)
        raise
    if old:
        remove([(True, old)])
