# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Local installation inventory and GitHub metadata only. No artifact access."""
import datetime
import http.client
import os
import urllib.parse

import leptron
from leptron import installation, paths, releases
from leptron.releases import ReleaseError

REPOSITORY = "pjohno/leptron"
ENDPOINT = "https://api.github.com/repos/" + REPOSITORY + "/releases"
API = ENDPOINT + "?per_page=100"


def linked_version(link):
    """Only recognise installer-style links with matching local version records."""
    try:
        if not link.is_symlink():
            return None
        target = os.readlink(link)
        version = target.split("/")[-1]
        if target != "versions/" + version or not releases.TAG.fullmatch("v" + version):
            return None
        folder = paths.versions_dir() / version
        if folder.is_symlink() or not (folder / "bin/leptron").is_file():
            return None
        record = installation.read_record(folder)
        if record and record.get("version") == version and (folder / "VERSION").read_text().strip() == version:
            return version
    except (OSError, ValueError, RecursionError):
        pass
    return None


def inventory():
    program = installation.program_state()
    current = linked_version(paths.current_link())
    previous = linked_version(paths.previous_link())
    managed = bool(program["active"] and current == leptron.__version__)
    return {"running_version": leptron.__version__, "program": program["program"],
            "mode": program["mode"], "managed": managed, "active_version": current,
            "previous_version": previous, "command_state": installation.command_state()["state"]}


def status():
    from leptron import installer
    result = inventory()
    layout = installer.Layout()
    pending = installer.recovery_required(layout)
    reason = None
    if pending:
        reason = "recovery-required"
    elif not result["managed"]:
        reason = "unmanaged-installation"
    elif result["previous_version"] in (None, result["active_version"]):
        reason = "no-rollback"
    else:
        try:
            plan = installer.review(layout, "rollback", None, None)
            if (plan["target"] != result["previous_version"]
                    or plan["installation"]["current"] != result["active_version"]):
                reason = "plan-changed"
        except ReleaseError as exc:
            reason = exc.reason
        except (installer.Refused, OSError, ValueError, KeyError, TypeError, RecursionError):
            reason = "installation"
    return dict(result, rollback_available=reason is None, rollback_reason=reason, recovery_required=pending)


def malformed(message):
    return ReleaseError("malformed-response", "Invalid Leptron release information. " + message)


def asset_names(version):
    if not isinstance(version, str) or len(version) > 127 or not releases.TAG.fullmatch("v" + version):
        raise ReleaseError("version", "Invalid Leptron release version.")
    base = "leptron-" + version
    return {"archive": base + ".tar.gz", "installer": base + ".install.sh",
            "manifest": base + ".tar.gz.sha256", "signature": base + ".tar.gz.sha256.sig",
            "launcher": launcher_name(version), "sources": sources_name(version)}


def launcher_name(version):
    """Leptron Launcher's AppImage, published beside the CLI and listed in its signed checksums."""
    return f"Leptron-Launcher-{version}-x86_64.AppImage"


def sources_name(version):
    """The corresponding source of the Launcher's bundled components, listed in the signed checksums."""
    return f"leptron-{version}-sources.tar.xz"


# Every published release carries all six assets. The CLI never downloads the Launcher or the sources;
# it only requires them to be present and listed in the signed checksums.
NOT_DOWNLOADED = ("launcher", "sources")


def candidate(item):
    if not isinstance(item, dict) or type(item.get("draft")) is not bool:
        raise malformed("Expected a release with a draft flag.")
    if item["draft"]:
        return None
    tag = item.get("tag_name")
    if not isinstance(tag, str) or len(tag) > 128 or not releases.TAG.fullmatch(tag):
        raise malformed("Expected a vMAJOR.MINOR.PATCH tag with an optional prerelease suffix.")
    version = releases.Version(tag)
    if item.get("prerelease") is not version.is_prerelease:
        raise malformed(f"{tag} has a missing or inconsistent prerelease flag.")
    published = item.get("published_at")
    if not isinstance(published, str):
        raise malformed(f"{tag} has no publication date.")
    try:
        datetime.datetime.strptime(published, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise malformed(f"{tag} has an invalid publication date.") from None

    names = asset_names(tag[1:])
    expected = allowed = set(names.values())
    assets = item.get("assets")
    if not isinstance(assets, list):
        raise malformed(f"{tag} has no asset list.")
    seen = set()
    for asset in assets:
        if not isinstance(asset, dict) or not isinstance(asset.get("name"), str):
            raise malformed(f"{tag} has a malformed asset.")
        name = asset["name"]
        if name in seen or name not in allowed:
            raise malformed(f"{tag} has duplicate or unexpected assets.")
        if (asset.get("state") != "uploaded" or type(asset.get("size")) is not int
                or asset["size"] <= 0):
            raise malformed(f"{tag} has incomplete assets.")
        expected_url = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{name}"
        if asset.get("browser_download_url") != expected_url:
            raise malformed(f"{tag} has an unexpected asset location.")
        seen.add(name)
    if not expected <= seen:
        raise malformed(f"{tag} is missing required assets: {', '.join(sorted(expected - seen))}.")
    return version


def discover_items(transport=None, pages=5):
    transport = transport or releases.Transport(strict_pages=True)
    url = API
    versions = {}
    for page in range(1, pages + 1):
        try:
            items, url = transport.get_json(url)
        except releases.RateLimitError as exc:
            raise ReleaseError("rate-limit", str(exc)) from None
        except (ValueError, RecursionError):
            raise malformed("Expected valid JSON.") from None
        except (OSError, http.client.HTTPException) as exc:
            raise ReleaseError("network", f"Could not read GitHub's response ({exc}).") from None
        if items == [] and (page > 1 or url is not None):
            raise ReleaseError("incomplete-discovery", "GitHub returned an empty page during pagination.")
        if not isinstance(items, list):
            raise malformed("Expected a list of releases.")
        for item in items:
            version = candidate(item)
            if version is None:
                continue
            if version in versions:
                raise ReleaseError("incomplete-discovery", f"GitHub returned {version} more than once.")
            versions[version] = item
        if url is None:
            return versions
        # Only follow consecutive pages from this product's release list.
        if (not isinstance(url, str) or not url.startswith(ENDPOINT + "?")
                or urllib.parse.parse_qs(url.split("?", 1)[1], keep_blank_values=True)
                != {"page": [str(page + 1)], "per_page": ["100"]}):
            raise ReleaseError("incomplete-discovery", "Unexpected next page in GitHub's release list.")
    raise ReleaseError("incomplete-discovery", "The GitHub release list exceeded the page limit.")


def discover(transport=None, pages=5):
    return sorted(discover_items(transport, pages), reverse=True)


def query(command, prereleases=False, transport=None):
    result = {"status": "ok", "product": "leptron"}
    if command != "available":
        result.update(status())
    if command == "status":
        return result
    versions = discover(transport)
    offered = [v for v in versions if prereleases or not v.is_prerelease]
    result.update(repository=REPOSITORY, prereleases=prereleases, authentication="not-checked")
    state = "no-releases" if not versions else "no-stable-releases"
    if command == "available":
        result.update(state="available" if offered else state,
                      releases=[{"tag": v.tag, "version": v.tag[1:], "prerelease": v.is_prerelease}
                                for v in offered])
    else:
        latest = offered[0] if offered else None
        running = releases.parse_version(result["running_version"])
        if latest and running:
            state = ("update-available" if latest > running else
                     "installed-ahead" if latest < running else "up-to-date")
        elif latest:
            state = "unknown-version"
        result.update(latest_version=latest.tag[1:] if latest else None, comparison=state,
                      state=state if result["managed"] else "unmanaged-installation")
    return result


def text(result):
    lines = []
    if "running_version" in result:
        lines.append("Running Leptron {} ({})".format(result["running_version"], result["program"]))
        lines.append("Active installation: {}".format(result["active_version"] or "none recognised"))
        if not result["managed"]:
            lines.append("This command is not running from the active managed installation.")
        if result["rollback_available"]:
            lines.append("Previous installation: " + result["previous_version"])
    if "repository" in result:
        lines.append("Leptron releases ({}). Only GitHub metadata was checked. "
                     "Artifacts have not been authenticated.".format(
                         "including prereleases" if result["prereleases"] else "stable only"))
        for release in result.get("releases", []):
            lines.append(release["tag"] + (" (prerelease)" if release["prerelease"] else ""))
        latest = result.get("latest_version")
        messages = {"no-releases": "No published Leptron releases.",
                    "no-stable-releases": "No stable releases. Use --prereleases to include prereleases.",
                    "update-available": f"A newer release is available: {latest}.",
                    "installed-ahead": f"The running version is ahead of the latest eligible release ({latest}).",
                    "up-to-date": "The running version is up to date.",
                    "unknown-version": f"Cannot compare the running version with {latest}."}
        state = result.get("comparison", result["state"])
        if state in messages:
            lines.append(messages[state])
    return "\n".join(lines)
