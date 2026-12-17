# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""What a person sees and answers: prompts in a terminal, sizes, and
readable text for results that have no layout of their own."""
import os
import shutil
import sys

# Bookkeeping that helps programs, not people. --json keeps all of it.
HIDDEN = {"digest", "identity", "profile_id", "receipts", "schema_version", "status", "source", "expect",
          "revision", "candidate", "previous", "retained", "id", "library_id", "fingerprint",
          "legacy_fingerprint", "keymint", "platform_certificate", "image_id", "base_id", "apks",
          "display_metadata", "signature_evidence", "signers", "size_complete", "device", "inode"}


def interactive(args=None):
    """True when a person can answer questions: a terminal, and no --json."""
    if args is not None and getattr(args, "json", False):
        return False
    try:
        return sys.stdin.isatty() and sys.stderr.isatty()
    except (AttributeError, ValueError):
        return False


def say(text):
    sys.stderr.write(text + "\n")
    sys.stderr.flush()


def ask(question):
    """y/N on the terminal. End of input or Ctrl-C mean no."""
    sys.stderr.write(question + " [y/N] ")
    sys.stderr.flush()
    try:
        answer = sys.stdin.readline()
    except KeyboardInterrupt:
        sys.stderr.write("\n")
        return False
    return answer.strip().casefold() in ("y", "yes")


def wait(message):
    """Show MESSAGE and wait for Enter. False on end of input or Ctrl-C."""
    sys.stderr.write(message + " ")
    sys.stderr.flush()
    try:
        return bool(sys.stdin.readline())
    except KeyboardInterrupt:
        sys.stderr.write("\n")
        return False


def choose(question, options):
    """A numbered choice; the index, or None for no answer."""
    say(question)
    for number, option in enumerate(options, 1):
        say("  {}. {}".format(number, option))
    sys.stderr.write("Choose 1-{} (Enter to cancel): ".format(len(options)))
    sys.stderr.flush()
    try:
        answer = sys.stdin.readline().strip()
    except KeyboardInterrupt:
        sys.stderr.write("\n")
        return None
    if answer.isdigit() and 1 <= int(answer) <= len(options):
        return int(answer) - 1
    return None


def size(value):
    if not isinstance(value, (int, float)) or value <= 0:
        return "0 MB"
    for unit, scale in (("GB", 1e9), ("MB", 1e6)):
        if value >= scale:
            return "{:.1f} {}".format(value / scale, unit) if value < 10 * scale else \
                "{:.0f} {}".format(value / scale, unit)
    return "less than 1 MB"


def label(key):
    return key.replace("_", " ").capitalize()


def scalar(value):
    if value is None:
        return "none"
    if value is True:
        return "yes"
    if value is False:
        return "no"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return "".join(char if char.isprintable() else " " for char in str(value))


def render(value, indent=0):
    """Readable lines for any result: names and values, nested by indent,
    without the bookkeeping in HIDDEN."""
    pad = "  " * indent
    lines = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in HIDDEN or item in (None, [], {}, ""):
                continue
            if key.endswith("bytes") and isinstance(item, int):
                lines.append("{}{}: {}".format(pad, label(key[:-6] or "size"), size(item)))
            elif isinstance(item, (dict, list)):
                lines.append("{}{}:".format(pad, label(key)))
                lines += render(item, indent + 1)
            else:
                lines.append("{}{}: {}".format(pad, label(key), scalar(item)))
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, (dict, list)):
                inner = render(item, indent + 1)
                if inner:
                    lines.append(pad + "- " + inner[0].strip())
                    lines += inner[1:]
            else:
                lines.append("{}- {}".format(pad, scalar(item)))
    else:
        lines.append(pad + scalar(value))
    return lines


def columns(rows, width=None, whole=(1,)):
    """A table sized to the terminal; tab-separated when not a terminal.
    Columns in WHOLE (by default the second, a package ID that people copy)
    are never shortened."""
    if not rows:
        return []
    if width is None and not sys.stdout.isatty():
        return ["\t".join(row) for row in rows]
    if width is None:
        width = shutil.get_terminal_size((100, 24)).columns
        width = width if width >= 40 else 100
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    # Shorten the widest other columns until the table fits.
    while sum(widths) + 3 * (len(widths) - 1) > width:
        shrinkable = [i for i in range(len(widths)) if i not in whole and widths[i] > 12]
        if not shrinkable:
            break
        widest = max(shrinkable, key=lambda i: widths[i])
        widths[widest] -= 1
    lines = []
    for row in rows:
        cells = [cell if len(cell) <= w else cell[:max(w - 1, 1)] + "…" for cell, w in zip(row, widths)]
        lines.append("   ".join(cell.ljust(w) for cell, w in zip(cells, widths)).rstrip())
    return lines
