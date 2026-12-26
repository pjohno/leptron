# Provenance

Every file in this repository, and where it came from.

- "Original" means it was written for Leptron and is under the MIT licence in
  [LICENSE](LICENSE), Copyright (c) 2026 The Leptron contributors.
- A file derived from another project keeps that project's copyright and
  licence notice in its header. Its row names the source file and revision.

The test suite (`tests/test_self_contained.py`) fails if a file is missing
from this list.

| Path | Origin | Licence |
|---|---|---|
| `.github/workflows/ci.yml` | Original | MIT, The Leptron contributors |
| `.gitignore` | Original | MIT, The Leptron contributors |
| `CHANGELOG.md` | Original | MIT, The Leptron contributors |
| `INSTALL.md` | Original | MIT, The Leptron contributors |
| `LICENSE` | MIT licence text | n/a |
| `LICENSES/Valve-MIT.txt` | Valve's MIT notice, copied unchanged from Lepton's `LICENSES/compat_tool.md` (lepton-x86_64, commit 9f12237). It applies to the files derived from Valve's Lepton | n/a (licence text) |
| `PROVENANCE.md` | Original | MIT, The Leptron contributors |
| `README.md` | Original | MIT, The Leptron contributors |
| `VERSION` | Original | MIT, The Leptron contributors |
| `bin/leptron` | Original | MIT, The Leptron contributors |
| `docs/cli.md` | Original | MIT, The Leptron contributors |
| `docs/launcher.md` | Original | MIT, The Leptron contributors |
| `docs/layout.md` | Original | MIT, The Leptron contributors |
| `docs/runtime-interface.md` | Original | MIT, The Leptron contributors |
| `docs/steam-deck.md` | Original | MIT, The Leptron contributors |
| `docs/images/steam-deck-touchscreen-native-support.jpg` | Screenshot of Steam's controller settings on a Steam Deck, taken by the maintainer for Lepton's Steam Deck guide (Lepton 5e30e8b, `extra/screenshots/20261110095340_1.jpg`). It shows Valve's Steam interface. | MIT, The Leptron contributors (the screenshot); the Steam interface shown is Valve's |
| `keys/allowed_signers` | The Lepton release public key, copied unchanged from Lepton's `compat_tool/release-keys/allowed_signers` (lepton-x86_64, commit 9f12237); the comment lines are new | n/a (public key); comments MIT, The Leptron contributors |
| `keys/leptron_allowed_signers` | Leptron's release key list. Its one key is the Lepton release public key, copied unchanged from Lepton's `compat_tool/release-keys/allowed_signers`. | MIT, The Leptron contributors |
| `lib/leptron/__init__.py` | Original | MIT, The Leptron contributors |
| `lib/leptron/__main__.py` | Original | MIT, The Leptron contributors |
| `lib/leptron/cli.py` | Original | MIT, The Leptron contributors |
| `lib/leptron/discovery.py` | Original | MIT, The Leptron contributors |
| `lib/leptron/installer.py` | Original | MIT, The Leptron contributors |
| `lib/leptron/installation.py` | Original | MIT, The Leptron contributors |
| `lib/leptron/runtime.py` | Original. Implements the client side of the `lepton-runtime` interface 1.0 specified in Lepton's `lepton-runtime.md` (lepton-x86_64, MIT) | MIT, The Leptron contributors |
| `lib/leptron/runtime_install.py` | Original. Runs a Lepton bundle's own installer through its `--runtime-only` contract, specified in Lepton's `lepton-runtime.md` (lepton-x86_64, MIT) | MIT, The Leptron contributors |
| `lib/leptron/settings.py` | Original | MIT, The Leptron contributors |
| `lib/leptron/paths.py` | Original | MIT, The Leptron contributors |
| `lib/leptron/self_releases.py` | Original local installation inventory and standalone release discovery. | MIT, The Leptron contributors |
| `lib/leptron/self_update.py` | Original checked self-update and rollback orchestration. | MIT, The Leptron contributors |
| `lib/leptron/release_version.py` | SemVer comparison extracted from releases.py for use by the installer. | MIT, Valve Corporation and The Leptron contributors |
| `lib/leptron/self_auth.py` | Original private staging and Leptron release authentication. | MIT, The Leptron contributors |
| `lib/leptron/self_trust.py` | Original standalone trust policy and signed history verification. | MIT, The Leptron contributors |
| `lib/leptron/release_signature.py` | Shared OpenSSH verification extracted from releases.py. | MIT, Valve Corporation and The Leptron contributors |
| `lib/leptron/releases.py` | Derived from Lepton (lepton-x86_64, commit 9f12237): release listing, version ordering, the download transport with its host allowlist and redirect check, manifest parsing, signature verification and verified download from `compat_tool/tools/lepton-release-manager`. Changed: no user interface or installing; stable `reason` codes; an invalid signature is always refused and a release without a signature is reported as unsigned for the caller to confirm; downloads go to a private folder; bundles given as files are verified the same way | MIT, Copyright (c) 2026 Valve Corporation (`LICENSES/Valve-MIT.txt`); changes MIT, The Leptron contributors |
| `lib/leptron/status.py` | Original | MIT, The Leptron contributors |
| `lib/leptron/steam.py` | Derived from Lepton (lepton-x86_64, commit 9f12237): Steam folder resolution (`steam_candidates`, `looks_like_steam`, `inside`, `untrusted`, `_resolve_steam_root`, `compat_tools_dir`) and `registration_root` from `compat_tool/tools/lepton-manage-installs`; the text VDF parser `text_vdf` from `compat_tool/tools/lepton_steam.py`. Changed: returns results instead of raising, reads only, `LEPTRON_STEAM_ROOT` replaces `LEPTON_STEAM_ROOT`, the parser keeps no edit spans | MIT, Copyright (c) 2026 Valve Corporation (`LICENSES/Valve-MIT.txt`); changes MIT, The Leptron contributors |
| `scripts/build-dist.py` | Original | MIT, The Leptron contributors |
| `scripts/build-dist.sh` | Original | MIT, The Leptron contributors |
| `scripts/install-preamble.sh` | Original | MIT, The Leptron contributors |
| `tests/fake-runtime/lepton-runtime` | Original | MIT, The Leptron contributors |
| `tests/fixtures/interface/` | Output of `lepton-runtime --json describe` and `verify`, captured from Lepton v0.5.0-separation-storage.1 (lepton-x86_64 commit 2f8de12); the tool folder replaced by a neutral path. Factual interface data, no code | n/a (captured data) |
| `tests/run-tests.py` | Original | MIT, The Leptron contributors |
| `tests/steam_cases.py` | Original | MIT, The Leptron contributors |
| `tests/support.py` | Original | MIT, The Leptron contributors |
| `tests/test_discovery.py` | Original | MIT, The Leptron contributors |
| `tests/test_cli.py` | Original | MIT, The Leptron contributors |
| `tests/test_status.py` | Original | MIT, The Leptron contributors |
| `tests/test_install.py` | Original | MIT, The Leptron contributors |
| `tests/test_self_releases.py` | Original standalone release discovery fixtures and CLI tests. | MIT, The Leptron contributors |
| `tests/test_self_auth.py` | Original ephemeral release signing and trust fixtures. | MIT, The Leptron contributors |
| `tests/test_launcher_notices.py` | Original consistency checks for Leptron Launcher's notices and source manifest. | MIT, The Leptron contributors |
| `tests/test_self_lifecycle.py` | Original portable HTTPS fixture and installed CLI lifecycle tests. | MIT, The Leptron contributors |
| `tests/test_releases.py` | Original | MIT, The Leptron contributors |
| `tests/test_runtime_client.py` | Original | MIT, The Leptron contributors |
| `tests/test_runtime_install.py` | Original | MIT, The Leptron contributors |
| `gui/` | Original optional Qt Widgets frontend and development launcher. | MIT, The Leptron contributors |
| `gui/appimage/notices/` | Third-party licence texts and notices shipped in Leptron Launcher's `licenses/`: copied unchanged, or for the Qt and CPython acknowledgements assembled verbatim, from the archives pinned in `gui/appimage/sources.json` by `gui/appimage/sources.py`. `libfuse-3.15.0-CHANGES.txt` is written by `sources.py` from the upstream facts recorded in `sources.json`. | Each file's own licence (see `gui/appimage/LICENSING.md`); the change notice MIT |
| `tests/gui/` | Original isolated frontend and CLI adapter tests. | MIT, The Leptron contributors |
| `tests/test_self_contained.py` | Original | MIT, The Leptron contributors |
| `tests/test_terms.py` | Original | MIT, The Leptron contributors |
| `LICENSES/Lepton-x86_64-MIT.txt` | Unmodified port contributors’ notice from Lepton at f3b16af. Its reference to compat_tool.md corresponds to Valve-MIT.txt here. | MIT notice |
| `LICENSES/asc-rs-Apache-2.0.txt` | Apache licence text from the Rust toolchain, for asc-arsc and asc-axml, which declare Apache-2.0. | Apache-2.0 |
| `docs/library-format.md` | Original | MIT, The Leptron contributors |
| `lib/leptron/application.py` | Original management client for Runtime application and session operations. | MIT, The Leptron contributors |
| `lib/leptron/catalogue.py` | Original read-only catalogue and receipt presentation. Uses checked format readers from the projection below. | MIT, The Leptron contributors |
| `lib/leptron/transactions.py` | Original independent Library transaction planning and publication. Uses shared format helpers from the projection below. | MIT, The Leptron contributors |
| `tests/test_application.py` | Original disposable Library lifecycle fixtures. | MIT, The Leptron contributors |
| `tests/test_transactions.py` | Original signature policy fixtures. | MIT, The Leptron contributors |
| `tests/test_catalogue.py` | Original read-only catalogue and lock tests. | MIT, The Leptron contributors |
| `tests/test_steam_integration.py` | Original Steam shortcut integration tests. | MIT, The Leptron contributors |
| `tests/steam_home.py` | Original shared Steam test home. | MIT, The Leptron contributors |
| `lib/leptron/menu.py` | Original desktop menu integration. The legacy receipt format, identity and Desktop Entry quoting follow Lepton's `compat_tool/tools/lepton_menu.py` at 6e54b77. | MIT, The Leptron contributors |
| `tests/test_menu.py` | Original desktop menu and adoption tests. | MIT, The Leptron contributors |
| `tests/test_artwork.py` | Original artwork renderer and Steam artwork tests. | MIT, The Leptron contributors |
| `lib/leptron/artwork_phone.py` | Original: places the phone and the app's icon on generated Steam covers. | MIT, The Leptron contributors |
| `scripts/make-phone-art.py` | Original maintainer tool that draws `phone.png`. Not shipped. | MIT, The Leptron contributors |
| `scripts/make-hero-art.py` | Original maintainer tool that draws `hero-back.png` and `hero-front.png`. Not shipped. | MIT, The Leptron contributors |
| `lib/leptron/hero-back.png` | Drawn by `scripts/make-hero-art.py`: the phone of `phone.png` and a lit screen. | MIT, The Leptron contributors |
| `lib/leptron/hero-front.png` | Drawn by `scripts/make-hero-art.py`: original computer, keyboard and mouse, and the lines from the phone. | MIT, The Leptron contributors |
| `lib/leptron/phone.png` | Drawn by `scripts/make-phone-art.py`: original phone and generic app icons, with the Lepton x86_64, Leptron and Leptronator project icons. | MIT, The Leptron contributors |
| `tests/fixtures/artwork/` | Synthetic resources (solid colours, simple shapes), their generator and build script, and the unsigned APKs aapt2 compiled from them. | MIT, The Leptron contributors |
| `tests/test_usability.py` | Original completion, output, confirmation and Steam shortcut tests. | MIT, The Leptron contributors |
| `lib/leptron/library.py` | Original selection logic; uses the pinned format subset below | MIT, The Leptron contributors |
| `lib/leptron/library_format.py` | Generated projection of Lepton's Library format module at 6f4e4d3030df731780063f2e842e5b94582f3afc. See docs/library-format.md. | MIT, Valve Corporation and The Leptron contributors |
| `lib/leptron/apk.py` | Archive envelope checks derived from Lepton's Android Library importer at f3b16af38f15249ce151409c364c4f968c96f8c0. Inspection and resource selection are new. | MIT, Valve Corporation and The Leptron contributors |
| `scripts/sync-library-format.py` | Original | MIT, The Leptron contributors |
| `tests/library_cases.py` | Original shared fixture runner | MIT, The Leptron contributors |
| `tests/test_library.py` | Original | MIT, The Leptron contributors |
| `tests/fixtures/library/` | Synthetic and reusable Library fixture data | MIT, The Leptron contributors |
| `tests/fixtures/labels/` | Synthetic manifests/resources and compiled APK fixtures. No application data from existing Libraries. | MIT, The Leptron contributors |
| `vendor/apk-info-extractor/` | Rust source and original dependency pins from Lepton's APK metadata reader at 163ac1fd346154d59fede6a40bf206655975cc37. Resource lookup, manifest label selection, additive JSON fields and the `--artwork` renderer (`src/art.rs`, `src/pathdata.rs`: icon and banner selection, PNG/WebP decoding, adaptive, vector and shape drawables, generated covers) are Leptron changes. The renderer uses the pinned `png` 0.18.1, `image-webp` 0.2.5 and `tiny-skia` 0.12.0 crates (decision G3); their notices are collected by the build. The new asc-arsc 0.1.1 source records Git 33f192967f30edb6d3fd626f9455755716506096. Cargo.lock records crate checksums. See docs/library-format.md. | MIT (port notice and Leptron changes); separately licensed dependencies |

| `lib/leptron/storage.py` | Original allocated storage reporting. | MIT, The Leptron contributors |
| `extra/artwork/` | Leptron's icons, wordmarks and social preview, from the Lepton family themes (17 December 2026). Not shipped in the package. | MIT, The Leptron contributors |
| `lib/leptron/ui.py` | Original prompts and text layout for the command line. | MIT, The Leptron contributors |
| `lib/leptron/artwork.py` | Original artwork cache and Steam grid handling. The artwork kinds, grid file names and image checks follow Lepton's `compat_tool/tools/lepton-add-game` at 68621aa. | MIT, The Leptron contributors |
| `lib/leptron/artwork_text.py` | Original title layout for Steam artwork using system Pango and Cairo libraries. | MIT, The Leptron contributors |
| `lib/leptron/completion.py` | Original completion walker over Leptron's own parser. It keeps the word protocol of Lepton's `leptron __complete` at 68621aa so either program serves either script. | MIT, The Leptron contributors |
| `lib/leptron/completions/` | The bash, zsh and fish scripts, unmodified from Lepton's `compat_tool/tools/completions/` at 68621aa (written for the earlier leptron command in that repository). | MIT, The Leptron contributors |
| `lib/leptron/steam_shortcuts.py` | Shortcut AppID, binary `shortcuts.vdf` and `config.vdf` mapping code derived from Lepton's `compat_tool/tools/lepton-add-game` and `lepton_steam.py` at 68621aa; account choice, the plan/write split, backups and rollback are new. The Google Play launch file text is Lepton's, byte for byte, so existing shortcuts keep their AppID. | MIT, Valve Corporation and The Leptron contributors |

## Background

Leptron was developed in the `leptron/` folder of
`github.com/pjohno/lepton-x86_64`, the x86_64 port of Valve's Lepton, before
moving to its own repository. Files written there for Leptron are original
Leptron code. When management code moves here from Lepton, it is listed here
with its source path and commit, and keeps Valve's notice (MIT, Copyright (c)
2026 Valve Corporation) or the port contributors' notice, as its source file
carries it.
