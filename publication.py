"""Read-only HEAD/index publication gate; unknown changes are never heartbeats."""

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys


HEARTBEAT_PATHS = {"README.md", "INDEX.md", "tracked_releases.json"}
STATUS_START = "<!-- STATUS:START - Do not remove or modify this section -->"
STATUS_END = "<!-- STATUS:END -->"
ISO_TIMESTAMP = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?"
README_TIMESTAMP = re.compile(
    rf"(?m)^{re.escape(STATUS_START)}\n"
    r"## 📊 Status\n\n"
    r"\| Metric \| Value \|\n"
    r"\|--------\|-------\|\n"
    r"\| \*\*Total Releases Tracked\*\* \| [0-9]+ \|\n"
    r"\| \*\*Latest Version\*\* \| [^|\r\n]+ \|\n"
    r"\| \*\*Latest Release Date\*\* \| [^|\r\n]+ \|\n"
    r"(?:\| \*\*Latest Observed Stable\*\* \| [^|\r\n]+ \|\n"
    r"\| \*\*Latest Required Capture Complete\*\* \| [^|\r\n]+ \|\n"
    r"\| \*\*Latest Adopted by Application\*\* \| [^|\r\n]+ \|\n"
    r"\| \*\*Application Compatibility\*\* \| [^|\r\n]+ \|\n)?"
    r"\| \*\*Last Checked\*\* \| (?P<timestamp>[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2} UTC) \|\n\n"
    r"👉 See \[INDEX\.md\]\(INDEX\.md\) for the full release list and diffs\.\n"
    rf"{re.escape(STATUS_END)}$"
)
INDEX_TIMESTAMP = re.compile(
    r"\A# BGTracker Release Tracker\n\n"
    r"\*\*Repository:\*\* \[[^\r\n]+\]\(https://github\.com/[^\r\n]+\)\n\n"
    rf"\*\*Last Updated:\*\* (?P<timestamp>{ISO_TIMESTAMP})\n\n"
    r"\*\*Total Releases Tracked:\*\* [0-9]+\n\n"
    r"(?:\*\*Required capture platforms:\*\* [a-z0-9-]+(?:, [a-z0-9-]+)*\. "
    r"\*\*Optional observations:\*\* [a-z0-9-]+(?:, [a-z0-9-]+)*\. "
    r"Capture availability is not application compatibility\.\n\n)?"
    r"## Releases\n\n"
)
VERSION = r"v[0-9]+(?:\.[0-9]+)+(?:-[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?(?:\+[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?"
VERSION_PATHS = (
    re.compile(rf"releases/(?P<version>{VERSION})/.+"),
    re.compile(rf"diffs/{VERSION}_to_(?P<version>{VERSION})/.+"),
    re.compile(rf"manifests/(?P<version>{VERSION})/[0-9a-f]{{64}}\.json"),
)
FALLBACK_TITLE = "chore: refresh upstream capture evidence"
RAW_CHANGE = re.compile(
    rb":([0-7]{6}) ([0-7]{6}) ([0-9a-f]{40}|[0-9a-f]{64}) "
    rb"([0-9a-f]{40}|[0-9a-f]{64}) ([A-Z][0-9]*)"
)


@dataclass(frozen=True)
class JsonNumber:
    # Preserve number spelling: float rounding and Python's True == 1 are unsafe.
    spelling: str


@dataclass(frozen=True)
class StagedChange:
    path: str
    old_mode: str
    new_mode: str
    old_oid: str
    new_oid: str
    status: str


@dataclass(frozen=True)
class Decision:
    kind: str
    paths: tuple

    @property
    def publish(self):
        return self.kind == "publish"

    @property
    def title(self):
        return commit_title(self.paths)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("Non-JSON numeric constant")


def _valid_iso_timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(ISO_TIMESTAMP, value):
        raise ValueError("Unknown generated timestamp format")
    datetime.fromisoformat(value)


def _state_without_heartbeat(data):
    state = json.loads(
        data.decode("utf-8"), object_pairs_hook=_unique_object,
        parse_int=JsonNumber, parse_float=JsonNumber, parse_constant=_reject_constant,
    )
    if not isinstance(state, dict) or not isinstance(state.get("releases"), list):
        raise ValueError("Unknown tracker state shape")
    if any(not isinstance(item, dict) or not isinstance(item.get("tag"), str)
           or not item["tag"] for item in state["releases"]):
        raise ValueError("Unknown release record shape")
    timestamp = state.pop("last_check", None)
    _valid_iso_timestamp(timestamp)
    return state, timestamp


def _markdown_without_heartbeat(path, data):
    text = data.decode("utf-8")
    if path == "README.md":
        if text.count("<!-- STATUS:START") != 1 or text.count("<!-- STATUS:END") != 1:
            raise ValueError("Missing or ambiguous generated status section")
        match = README_TIMESTAMP.search(text)
    else:
        match = INDEX_TIMESTAMP.search(text)
    if match is None:
        raise ValueError("Unknown generated Markdown layout")
    timestamp = match["timestamp"]
    if path == "README.md":
        datetime.strptime(timestamp, "%Y-%m-%d %H:%M UTC")
    else:
        _valid_iso_timestamp(timestamp)
    start, end = match.span("timestamp")
    return text[:start] + text[end:], timestamp


def is_heartbeat_change(path, before, after):
    """Only existing, valid generated fields may disappear from comparison."""
    if path not in HEARTBEAT_PATHS or before is None or after is None:
        return False
    try:
        if path == "tracked_releases.json":
            old, old_time = _state_without_heartbeat(before)
            new, new_time = _state_without_heartbeat(after)
        else:
            old, old_time = _markdown_without_heartbeat(path, before)
            new, new_time = _markdown_without_heartbeat(path, after)
        return old_time != new_time and old == new
    except (ValueError, UnicodeError, RecursionError):
        return False


def commit_title(paths):
    versions = set()
    for path in paths:
        for pattern in VERSION_PATHS:
            match = pattern.fullmatch(path)
            if match:
                versions.add(match["version"])
                break
    if not versions:
        return FALLBACK_TITLE

    def version_key(version):
        base = re.match(r"v([0-9]+(?:\.[0-9]+)+)", version)[1]
        return tuple(int(part) for part in base.split(".")), version

    return f"{FALLBACK_TITLE} - {', '.join(sorted(versions, key=version_key))}"


def _git(root, *arguments):
    return subprocess.run(
        ["git", *arguments], cwd=root, check=True, capture_output=True,
    ).stdout


def staged_changes(root):
    raw = _git(
        root, "diff", "--cached", "--raw", "-z", "--no-abbrev",
        "--no-renames", "--no-ext-diff", "--no-textconv",
        "--ignore-submodules=none", "HEAD", "--",
    )
    if not raw:
        return []
    fields = raw.split(b"\0")
    if fields.pop() != b"" or len(fields) % 2:
        raise ValueError("Malformed Git raw diff")
    changes = []
    for header, path in zip(fields[::2], fields[1::2]):
        match = RAW_CHANGE.fullmatch(header)
        if match is None or not path:
            raise ValueError("Malformed Git raw change")
        changes.append(StagedChange(
            path.decode("utf-8", errors="surrogateescape"),
            *(field.decode("ascii") for field in match.groups()),
        ))
    return changes


def classify_staged(root=Path(".")):
    changes = staged_changes(root)
    paths = tuple(change.path for change in changes)
    if not changes:
        return Decision("no-changes", paths)
    for change in changes:
        if (change.path not in HEARTBEAT_PATHS or change.status != "M"
                or change.old_mode != change.new_mode
                or change.old_mode not in {"100644", "100755"}):
            return Decision("publish", paths)
    for change in changes:
        if not is_heartbeat_change(
            change.path, _git(root, "cat-file", "blob", change.old_oid),
            _git(root, "cat-file", "blob", change.new_oid),
        ):
            return Decision("publish", paths)
    return Decision("heartbeat-only", paths)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--github-output", type=Path)
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args(argv)
    try:
        decision = classify_staged(args.repo)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Cannot classify staged changes; publication stopped: {error}", file=sys.stderr)
        return 1
    message = {
        "no-changes": "No staged changes; no commit needed.",
        "heartbeat-only": "Only generated heartbeat timestamps changed; no commit needed.",
        "publish": "Substantive or unrecognized changes remain eligible for publication.",
    }[decision.kind]
    summary = (
        "## Tracker publication decision\n\n"
        f"Run observed at (UTC): {datetime.now(timezone.utc).isoformat()}\n\n"
        f"{message}\n\n"
        f"Staged paths: {len(decision.paths)}. Decision: `{decision.kind}`.\n"
    )
    print(summary)
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as stream:
            stream.write(summary + "\n")
    if args.github_output:
        with args.github_output.open("a", encoding="utf-8") as stream:
            stream.write(f"publish={str(decision.publish).lower()}\n")
            stream.write(f"reason={decision.kind}\n")
            stream.write(f"title={decision.title}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
