# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Local installation fixtures and metadata-only Leptron release checks."""
import contextlib
import io
import json
import os
import shutil
from unittest import mock

from support import HomeTestCase, ROOT, inventory
import leptron
from leptron import cli, releases, self_releases as own


def published(version):
    base = f"https://github.com/pjohno/leptron/releases/download/v{version}/"
    return {"tag_name": "v" + version, "draft": False, "prerelease": "-" in version,
            "published_at": "2026-12-19T00:00:00Z",
            "assets": [{"name": name, "state": "uploaded", "size": 123, "browser_download_url": base + name}
                       for name in (f"leptron-{version}.tar.gz", f"leptron-{version}.tar.gz.sha256",
                                    f"leptron-{version}.tar.gz.sha256.sig", f"leptron-{version}.install.sh",
                                    f"Leptron-Launcher-{version}-x86_64.AppImage",
                                    f"leptron-{version}-sources.tar.xz")]}


class SelfReleases(HomeTestCase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, self.env, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.root = self.home / ".local/share/leptron"

    def install(self, version, link="current"):
        folder = self.root / "versions" / version
        (folder / "bin").mkdir(parents=True)
        shutil.copy(ROOT / "bin/leptron", folder / "bin")
        (folder / "VERSION").write_text(version)
        (folder / "INSTALL-RECORD.json").write_text(json.dumps({"version": version}))
        (self.root / link).symlink_to("versions/" + version)
        return folder

    def invoke(self, *args, pages=(), code=0):
        out = io.StringIO()
        transport = mock.Mock(spec_set=["get_json"])
        transport.get_json.side_effect = pages
        with mock.patch.object(releases, "Transport", return_value=transport), contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["self", *args, "--json"]), code, out.getvalue())
        if args[0] == "status":
            transport.get_json.assert_not_called()
        else:
            self.assertEqual(transport.get_json.call_args_list[0], mock.call(
                "https://api.github.com/repos/pjohno/leptron/releases?per_page=100"))
        return json.loads(out.getvalue())

    def test_local_source_status_writes_nothing(self):
        before = inventory(self.home)
        result = self.invoke("status")
        self.assertEqual(result, self.leptron_json("--json", "self", "status"))
        self.assertEqual(result["mode"], "source")
        self.assertFalse(result["managed"])
        self.assertIsNone(result["active_version"])
        self.assertEqual(inventory(self.home), before)
        self.leptron("self", "status", "--prereleases", check=2)

    def test_managed_and_inactive_commands(self):
        folder = self.install("0.1.0-dev.24")
        previous = self.install("0.1.0-dev.23", "previous")
        for tree in (folder, previous):
            shutil.copytree(ROOT / "lib", tree / "lib", ignore=shutil.ignore_patterns("__pycache__"))
        before = inventory(self.home)
        active = self.leptron_json("self", "status", "--json", program=folder / "bin/leptron")
        self.assertTrue(active["managed"])
        # Minimal records identify the versions but cannot pass installer verification.
        self.assertFalse(active["rollback_available"])
        self.assertEqual(active["rollback_reason"], "command-owner")
        self.assertEqual(active["previous_version"], "0.1.0-dev.23")
        for program in (previous, ROOT):
            status = self.leptron_json("self", "status", "--json", program=program / "bin/leptron")
            self.assertEqual(status["active_version"], "0.1.0-dev.24")
            self.assertFalse(status["managed"])
        self.assertEqual(inventory(self.home), before)
        (folder / "INSTALL-RECORD.json").write_text("{}")
        self.assertFalse(self.leptron_json("self", "status", "--json",
                                          program=folder / "bin/leptron")["managed"])

    def test_empty_drafts_and_prerelease_only(self):
        for items in ([], [{"draft": True}]):
            result = self.invoke("available", pages=[(items, None)])
            self.assertEqual(result["state"], "no-releases")
            self.assertEqual(result["releases"], [])
        only = [published("0.1.0-dev.25")]
        self.assertEqual(self.invoke("available", pages=[(only, None)])["state"], "no-stable-releases")
        result = self.invoke("check", "--prereleases", pages=[(only, None)])
        self.assertEqual(result["state"], "unmanaged-installation")
        self.assertEqual(result["latest_version"], "0.1.0-dev.25")
        self.assertEqual(result["authentication"], "not-checked")

    def test_order_and_channel_across_pages(self):
        second = own.ENDPOINT + "?page=2&per_page=100"
        pages = [([published(v) for v in ("0.1.0-dev.2", "0.1.0", "0.2.0-rc.1")], second),
                 ([published(v) for v in ("0.1.0-rc.1", "0.1.0-dev.10", "0.0.9")], None)]
        stable = self.invoke("available", pages=pages)
        self.assertEqual([r["version"] for r in stable["releases"]], ["0.1.0", "0.0.9"])
        result = self.invoke("available", "--prereleases", pages=pages)
        self.assertEqual([r["version"] for r in result["releases"]],
                         ["0.2.0-rc.1", "0.1.0", "0.1.0-rc.1", "0.1.0-dev.10", "0.1.0-dev.2", "0.0.9"])
        self.assertEqual(result["authentication"], "not-checked")

    def test_development_installation_needs_no_matching_release(self):
        version = "0.1.0-dev.24"
        folder = self.install(version)
        with mock.patch.object(leptron, "PROGRAM", folder), mock.patch.object(leptron, "__version__", version):
            for offered, expected in [(None, "no-releases"), ("0.1.0-dev.23", "installed-ahead"),
                                      (version, "up-to-date"), ("0.1.0-dev.25", "update-available"),
                                      ("0.1.0-rc.1", "update-available"), ("0.1.0", "update-available")]:
                result = self.invoke("check", "--prereleases", pages=[([published(offered)] if offered else [], None)])
                self.assertEqual(result["state"], expected)
            result = self.invoke("check", pages=[([published("0.1.0-rc.1")], None)])
            self.assertEqual(result["state"], "no-stable-releases")
            self.assertIsNone(result["latest_version"])

    def test_malformed_never_empty_or_up_to_date(self):
        item = published("1.0.0")
        assets = item["assets"]
        wrong = [None, {}, dict(item, tag_name="v01.0.0"), dict(item, prerelease=True),
                 dict(item, published_at="yesterday"), dict(item, assets=None),
                 dict(item, assets=assets[:-1]), dict(item, assets=assets[:-2] + assets[-1:]),
                 dict(item, assets=assets + assets[:1]),
                 dict(item, assets=assets + [dict(assets[-1], name="leptron-1.0.0-sources.tar.gz")]),
                 dict(item, assets=[dict(assets[0], browser_download_url=releases.API)] + assets[1:]),
                 dict(item, assets=[dict(assets[0], size=0)] + assets[1:]),
                 dict(item, assets=[dict(assets[0], state="new")] + assets[1:])]
        for value in wrong:
            result = self.invoke("check", pages=[([published("0.1.0"), value], None)], code=1)
            self.assertEqual(result["reason"], "malformed-response")
            self.assertNotIn("latest_version", result)

    def test_discovery_errors(self):
        for response, reason in [(({}, None), "malformed-response"), (ValueError(), "malformed-response"),
                                 (OSError("offline"), "network"), (releases.ReleaseError("network", "DNS"), "network"),
                                 (releases.RateLimitError("network", "limit"), "rate-limit"),
                                 (([], releases.API), "incomplete-discovery"),
                                 (([published("0.1.0")] * 2, None), "incomplete-discovery")]:
            result = self.invoke("available", pages=[response], code=1)
            self.assertEqual(result["reason"], reason)
            self.assertEqual(result["status"], "error")
        pages = [([published(f"0.1.{i}")], own.API + f"&page={i+2}") for i in range(5)]
        self.assertEqual(self.invoke("check", pages=pages, code=1)["reason"], "incomplete-discovery")
        pages[1] = OSError("connection lost")
        self.assertEqual(self.invoke("check", pages=pages, code=1)["reason"], "network")

    def test_http_pagination_and_truncated_json(self):
        transport = releases.Transport(strict_pages=True)
        for link, data, reason in [('bad; rel="next"', b'[]', "incomplete-discovery"),
                                   ('', b'[', "malformed-response")]:
            response = mock.MagicMock()
            response.__enter__.return_value = response
            response.status = 200
            response.geturl.return_value = own.API
            response.headers = {"Link": link}
            response.read.return_value = data
            with mock.patch.object(transport, "_open", return_value=response), self.assertRaises(releases.ReleaseError) as caught:
                own.discover(transport)
            self.assertEqual(caught.exception.reason, reason)
