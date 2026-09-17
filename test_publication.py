"""Synthetic offline publication regressions; no Git index or refs are written."""

import json
from pathlib import Path
import shlex
import subprocess
import sys
from types import SimpleNamespace

import pytest

import publication
from publication import (
    FALLBACK_TITLE, STATUS_END, STATUS_START, classify_staged, commit_title,
    is_heartbeat_change,
)
from test_frontend_snapshot import tmp_tracker


OLD_ISO = "2026-09-13T02:35:37.963814"
NEW_ISO = "2026-09-16T22:46:36.591000"
OLD_CHECKED = "2026-09-13 02:35 UTC"
NEW_CHECKED = "2026-09-16 22:46 UTC"
README = f"""# BGTracker Release Tracker

Synthetic first-party documentation.

{STATUS_START}
## 📊 Status

| Metric | Value |
|--------|-------|
| **Total Releases Tracked** | 1 |
| **Latest Version** | [v1.0.0](releases/v1.0.0/) |
| **Latest Release Date** | 2026-09-01 |
| **Last Checked** | {OLD_CHECKED} |

👉 See [INDEX.md](INDEX.md) for the full release list and diffs.
{STATUS_END}

## Usage

Keep this text.
""".encode()
INDEX = f"""# BGTracker Release Tracker

**Repository:** [synthetic/upstream](https://github.com/synthetic/upstream)

**Last Updated:** {OLD_ISO}

**Total Releases Tracked:** 1

## Releases

| Version | Published |
|---|---|
| [v1.0.0](releases/v1.0.0/) | 2026-09-01 |
""".encode()
STATE = json.dumps({
    "releases": [{"tag": "v1.0.0", "last_check": "nested evidence timestamp",
                  "architectures": {"mac-arm64": {"code_extracted": True}}}],
    "last_check": OLD_ISO,
}).encode()
FILES = {"README.md": README, "INDEX.md": INDEX, "tracked_releases.json": STATE}


def heartbeat(data):
    return data.replace(OLD_ISO.encode(), NEW_ISO.encode()).replace(
        OLD_CHECKED.encode(), NEW_CHECKED.encode(),
    )


def entry(path, before, after, **metadata):
    return {"path": path, "before": before, "after": after, **metadata}


@pytest.fixture
def staged_git(monkeypatch, tmp_path):
    """Model the exact read-only raw-diff/blob protocol, not the working files."""
    def configure(entries):
        blobs = {}
        raw = b""
        calls = []
        for change in entries:
            oids = []
            for content in (change["before"], change["after"]):
                oid = "0" * 40 if content is None else f"{len(blobs) + 1:040x}"
                if content is not None:
                    blobs[oid] = content
                oids.append(oid)
            old_mode = change.get("old_mode", "100644")
            new_mode = change.get("new_mode", "100644")
            status = change.get("status", "M")
            raw += (
                f":{old_mode} {new_mode} {oids[0]} {oids[1]} {status}\0".encode()
                + change["path"].encode("utf-8", errors="surrogateescape") + b"\0"
            )

        def run(command, **kwargs):
            calls.append(command)
            assert kwargs == {"cwd": tmp_path, "check": True, "capture_output": True}
            if command == [
                "git", "diff", "--cached", "--raw", "-z", "--no-abbrev",
                "--no-renames", "--no-ext-diff", "--no-textconv",
                "--ignore-submodules=none", "HEAD", "--",
            ]:
                return SimpleNamespace(stdout=raw)
            assert command[:3] == ["git", "cat-file", "blob"]
            assert len(command) == 4
            return SimpleNamespace(stdout=blobs[command[3]])

        monkeypatch.setattr(publication.subprocess, "run", run)
        return calls
    return configure


@pytest.mark.parametrize("path", FILES)
def test_only_recognized_timestamp_is_a_heartbeat(path):
    assert is_heartbeat_change(path, FILES[path], heartbeat(FILES[path]))
    assert not is_heartbeat_change(path, FILES[path], FILES[path])


def test_all_three_heartbeats_skip_publication(staged_git, tmp_path):
    calls = staged_git([entry(path, data, heartbeat(data)) for path, data in FILES.items()])
    decision = classify_staged(tmp_path)
    assert decision.kind == "heartbeat-only"
    assert not decision.publish
    assert set(decision.paths) == set(FILES)
    assert len(calls) == 7


@pytest.fixture
def rendered_heartbeats(tmp_tracker, monkeypatch):
    from datetime import datetime
    import tracker

    tmp_tracker.architectures.extend([
        {"name": "windows", "pattern": "synthetic.exe", "required": True},
        {"name": "linux", "pattern": "synthetic.deb", "required": False},
    ])
    tmp_tracker.tracked_releases["releases"] = [{"tag": "v1.0.0", "published_at": "2026-09-01T00:00:00Z"}]
    (tmp_tracker.base_dir / "README.md").write_bytes(README)
    (tmp_tracker.base_dir / "capture-status.json").write_text(json.dumps({
        "latest_observed": {"version": "v1.0.0"}, "latest_captured": {"version": "v1.0.0"},
    }))

    def render(timestamp):
        moment = datetime.fromisoformat(timestamp)
        monkeypatch.setattr(tracker, "datetime", SimpleNamespace(now=lambda: moment))
        tmp_tracker.tracked_releases["last_check"] = timestamp
        tmp_tracker._save_tracked_releases()
        tmp_tracker.update_master_index()
        tmp_tracker.update_readme()
        return {path: (tmp_tracker.base_dir / path).read_bytes() for path in FILES}

    return render(OLD_ISO), render(NEW_ISO)


def test_actual_current_renderers_produce_heartbeat_only_changes(rendered_heartbeats, staged_git, tmp_path):
    before, after = rendered_heartbeats
    assert b"Latest Observed Stable" in before["README.md"]
    assert b"Required capture platforms" in before["INDEX.md"]
    for path in FILES:
        assert is_heartbeat_change(path, before[path], after[path])
    staged_git([entry(path, before[path], after[path]) for path in FILES])
    assert classify_staged(tmp_path).kind == "heartbeat-only"


@pytest.mark.parametrize("path,old,new", [
    ("README.md", b"Observed Stable** | v1.0.0", b"Observed Stable** | v1.0.1"),
    ("README.md", b"Capture Complete** | v1.0.0", b"Capture Complete** | v1.0.1"),
    ("README.md", b"External app-owned ledger; not asserted here", b"v1.0.0 adopted"),
    ("README.md", b"Compatibility** | Unverified", b"Compatibility** | Verified"),
    ("INDEX.md", b"platforms:** mac-arm64, windows", b"platforms:** mac-arm64"),
    ("INDEX.md", b"observations:** linux", b"observations:** none"),
])
def test_current_renderer_substantive_fields_are_never_heartbeats(rendered_heartbeats, path, old, new):
    before, after = rendered_heartbeats
    assert old in after[path]
    assert not is_heartbeat_change(path, before[path], after[path].replace(old, new))


@pytest.mark.parametrize("path,old,new", [
    ("README.md", b"Latest Observed Stable", b"Unknown Observed Stable"),
    ("INDEX.md", b"Capture availability is not application compatibility.", b"Unknown policy wording."),
])
def test_unknown_current_layout_is_not_heartbeat_even_if_only_time_changes(rendered_heartbeats, path, old, new):
    before, after = rendered_heartbeats
    assert not is_heartbeat_change(path, before[path].replace(old, new), after[path].replace(old, new))


def test_no_staged_changes_is_distinct_from_heartbeat(staged_git, tmp_path):
    calls = staged_git([])
    decision = classify_staged(tmp_path)
    assert decision.kind == "no-changes"
    assert not decision.publish
    assert decision.paths == ()
    assert len(calls) == 1


@pytest.mark.parametrize("staged_meaningful", [False, True])
def test_decision_uses_staged_blobs_not_worktree(staged_git, tmp_path, staged_meaningful):
    updated = heartbeat(STATE)
    substantive = updated.replace(b"v1.0.0", b"v1.0.1")
    staged_git([entry("tracked_releases.json", STATE, substantive if staged_meaningful else updated)])
    (tmp_path / "tracked_releases.json").write_bytes(updated if staged_meaningful else substantive)
    assert classify_staged(tmp_path).publish is staged_meaningful


@pytest.mark.parametrize("path,before,after", [
    ("README.md", README, heartbeat(README).replace(b"v1.0.0", b"v1.0.1")),
    ("README.md", README, heartbeat(README).replace(b"Tracked** | 1", b"Tracked** | 2")),
    ("README.md", README, heartbeat(README).replace(b"2026-09-01", b"2026-09-02")),
    ("README.md", README, heartbeat(README).replace(b"Keep this text.", b"New source documentation.")),
    ("INDEX.md", INDEX, heartbeat(INDEX).replace(b"v1.0.0", b"v1.0.1")),
    ("INDEX.md", INDEX, heartbeat(INDEX).replace(b"Tracked:** 1", b"Tracked:** 2")),
    ("tracked_releases.json", STATE, heartbeat(STATE).replace(b"v1.0.0", b"v1.0.1")),
    ("tracked_releases.json", STATE, heartbeat(STATE).replace(b"true", b"false")),
    ("tracked_releases.json", STATE, heartbeat(STATE).replace(b"nested evidence", b"repaired evidence")),
])
def test_substantive_change_in_heartbeat_file_is_publishable(path, before, after, staged_git, tmp_path):
    assert not is_heartbeat_change(path, before, after)
    staged_git([entry(path, before, after)])
    assert classify_staged(tmp_path).publish


@pytest.mark.parametrize("path", [
    "releases/v1.0.0/metadata.json",
    "diffs/v0.9.0_to_v1.0.0/app_code.diff",
    "current_frontend/assets/index.js",
    "current_frontend_beautified/version.json",
    f"manifests/v1.0.0/{'a' * 64}.json",
    "capture-index.json",
    "isolated-capture-index.json",
    "isolated-capture-index.schema.json",
    "manifest.schema.json",
    "diff_chain.json",
    "tracker.py",
    "history-provenance.json",
    "recovered-evidence.json",
    "recovered-evidence/synthetic/baseline.js",
    "docs/README.md",
    "odd\nfile\tname",
    "non-utf8-\udcff",
])
@pytest.mark.parametrize("with_heartbeats", [False, True])
def test_capture_source_manifest_schema_and_recovery_changes_are_never_ignored(
    path, with_heartbeats, staged_git, tmp_path,
):
    changes = [entry(path, None, b"synthetic new evidence", status="A", old_mode="000000")]
    if with_heartbeats:
        changes += [entry(name, data, heartbeat(data)) for name, data in FILES.items()]
    calls = staged_git(changes)
    assert classify_staged(tmp_path).publish
    assert len(calls) == 1


def test_state_comparison_ignores_json_layout_but_only_top_level_last_check():
    changed = json.loads(STATE)
    changed["last_check"] = NEW_ISO
    assert is_heartbeat_change(
        "tracked_releases.json", STATE, json.dumps(changed, sort_keys=True, indent=4).encode(),
    )
    changed["releases"][0]["last_check"] = NEW_ISO
    assert not is_heartbeat_change("tracked_releases.json", STATE, json.dumps(changed).encode())
    assert not is_heartbeat_change(
        "tracked_releases.json", STATE, json.dumps(json.loads(STATE), indent=4).encode(),
    )


@pytest.mark.parametrize("old,new", [
    ("true", "1"),
    ("1", "1.0"),
    ("1", '"1"'),
    ("0.123456789012345678901", "0.123456789012345678902"),
    ("9007199254740992", "9007199254740993"),
    ("1e400", "2e400"),
])
def test_json_comparison_does_not_coerce_meaningful_values(old, new):
    before = f'{{"releases":[],"last_check":"{OLD_ISO}","schema_value":{old}}}'.encode()
    after = f'{{"releases":[],"last_check":"{NEW_ISO}","schema_value":{new}}}'.encode()
    assert not is_heartbeat_change("tracked_releases.json", before, after)


@pytest.mark.parametrize("malformed", [
    b"{",
    b"[]",
    b"null",
    b'{"last_check": "2026-09-13T02:35:37.963814"}',
    b'{"releases": [], "last_check": null}',
    b'{"releases": []}',
    b'{"releases": {}}',
    b'{"releases": [null], "last_check": "2026-09-13T02:35:37.963814"}',
    b'{"releases": [{}], "last_check": "2026-09-13T02:35:37.963814"}',
    STATE.replace(OLD_ISO.encode(), b"not-a-timestamp"),
    STATE.replace(OLD_ISO.encode(), b"2026-02-30T02:35:37.963814"),
    STATE.replace(b'"releases":', b'"releases": [], "releases":'),
    STATE.replace(b'"code_extracted": true', b'"code_extracted": false, "code_extracted": true'),
    STATE.replace(b"true", b"NaN"),
    STATE.replace(b"true", b"Infinity"),
    STATE.replace(b"true", b"-Infinity"),
    STATE + b"\xff",
])
@pytest.mark.parametrize("malformed_before", [False, True])
def test_malformed_or_unknown_state_never_suppresses_publication(
    malformed, malformed_before, staged_git, tmp_path,
):
    before, after = (malformed, heartbeat(STATE)) if malformed_before else (STATE, malformed)
    assert not is_heartbeat_change("tracked_releases.json", before, after)
    staged_git([entry("tracked_releases.json", before, after)])
    assert classify_staged(tmp_path).publish


@pytest.mark.parametrize("path,data", [
    ("README.md", README.replace(STATUS_START.encode(), b"")),
    ("README.md", README.replace(STATUS_END.encode(), b"")),
    ("README.md", README + STATUS_START.encode()),
    ("README.md", README + STATUS_END.encode()),
    ("README.md", README.replace(b"**Last Checked**", b"**Recorded Check**")),
    ("README.md", README.replace(b"## \xf0\x9f\x93\x8a Status", b"## Unknown status")),
    ("README.md", README.replace(OLD_CHECKED.encode(), b"2026-02-30 02:35 UTC")),
    ("README.md", README.replace(b"\n", b"\r\n")),
    ("INDEX.md", INDEX.replace(b"**Last Updated:**", b"**Modified:**")),
    ("INDEX.md", INDEX.replace(b"**Total Releases Tracked:** 1\n\n", b"")),
    ("INDEX.md", b"Example header:\n\n" + INDEX),
    ("INDEX.md", INDEX.replace(OLD_ISO.encode(), b"unknown")),
    ("INDEX.md", INDEX.replace(OLD_ISO.encode(), b"2026-09-13T29:35:37")),
    ("INDEX.md", INDEX.replace(b"\n", b"\r\n")),
])
def test_unknown_markdown_layout_or_timestamp_is_not_a_heartbeat(path, data):
    assert not is_heartbeat_change(path, data, heartbeat(FILES[path]))
    assert not is_heartbeat_change(path, FILES[path], heartbeat(data))


@pytest.mark.parametrize("path,extra", [
    ("README.md", f"\nExample outside the status section:\n| **Last Checked** | {OLD_CHECKED} |\n".encode()),
    ("INDEX.md", f"\n## Notes\n\n**Last Updated:** {OLD_ISO}\n".encode()),
])
@pytest.mark.parametrize("also_update_generated", [False, True])
def test_timestamp_shaped_text_outside_generated_location_is_preserved(
    path, extra, also_update_generated,
):
    before = FILES[path] + extra
    after = (heartbeat(FILES[path]) if also_update_generated else FILES[path]) + heartbeat(extra)
    assert not is_heartbeat_change(path, before, after)


@pytest.mark.parametrize("path", FILES)
@pytest.mark.parametrize("operation", ["add", "delete", "mode", "symlink", "rename", "unmerged"])
def test_file_addition_deletion_or_metadata_change_is_publishable(path, operation, staged_git, tmp_path):
    change = entry(path, FILES[path], heartbeat(FILES[path]))
    if operation == "add":
        change.update(before=None, status="A", old_mode="000000")
    elif operation == "delete":
        change.update(after=None, status="D", new_mode="000000")
    elif operation == "mode":
        change.update(new_mode="100755")
    elif operation == "symlink":
        change.update(old_mode="120000", new_mode="120000")
    elif operation == "rename":
        change.update(status="R100")
    else:
        change.update(status="U")
    if operation in {"add", "delete"}:
        assert not is_heartbeat_change(path, change["before"], change["after"])
    calls = staged_git([change])
    assert classify_staged(tmp_path).publish
    assert len(calls) == 1


@pytest.mark.parametrize("paths,expected", [
    ([], FALLBACK_TITLE),
    (["README.md", "INDEX.md", "tracked_releases.json"], FALLBACK_TITLE),
    (["tracker.py", "capture-index.json", "recovered-evidence.json"], FALLBACK_TITLE),
    (["current_frontend/assets/index.js"], FALLBACK_TITLE),
    (["releases/v1.0.0/metadata.json"], FALLBACK_TITLE + " - v1.0.0"),
    (["diffs/v0.9.0_to_v1.0.0/app_code.diff"], FALLBACK_TITLE + " - v1.0.0"),
    ([f"manifests/v1.0.0/{'a' * 64}.json"], FALLBACK_TITLE + " - v1.0.0"),
    (["releases/v1.0.0-rc.2+build.3/metadata.json"], FALLBACK_TITLE + " - v1.0.0-rc.2+build.3"),
    (["releases/v1.10.0/metadata.json", "diffs/v1.9.0_to_v1.10.0/summary.md",
      "releases/v1.9.0/metadata.json"], FALLBACK_TITLE + " - v1.9.0, v1.10.0"),
    (["docs/releases/v1.0.0/example", "releases/v1.0.0-not-a-directory",
      "diffs/unknown_to_v1.0.0/example", "manifests/v1.0.0/not-a-digest.json",
      "releases/v1.0.0\npublish=false/metadata.json"], FALLBACK_TITLE),
])
def test_commit_titles_have_trusted_versions_or_meaningful_fallback(paths, expected):
    title = commit_title(paths)
    assert title == expected
    assert "new release" not in title
    assert not title.endswith(" - ")
    assert "\n" not in title


@pytest.mark.parametrize("kind", ["no-changes", "heartbeat-only", "publish"])
def test_cli_reports_decision_and_current_run_in_actions_outputs(kind, staged_git, tmp_path, capsys):
    changes = []
    if kind == "heartbeat-only":
        changes = [entry("README.md", README, heartbeat(README))]
    elif kind == "publish":
        changes = [entry("tracker.py", b"old", b"repaired")]
    staged_git(changes)
    output = tmp_path / "github-output"
    summary = tmp_path / "github-summary"
    assert publication.main([
        "--repo", str(tmp_path), "--github-output", str(output), "--summary", str(summary),
    ]) == 0
    assert output.read_text() == (
        f"publish={str(kind == 'publish').lower()}\nreason={kind}\ntitle={FALLBACK_TITLE}\n"
    )
    text = summary.read_text()
    assert "Run observed at (UTC):" in text
    assert f"Decision: `{kind}`" in text
    assert text.strip() in capsys.readouterr().out
    if kind != "publish":
        assert "no commit needed" in text


@pytest.mark.parametrize("failure", [
    ValueError("Malformed Git raw diff"),
    subprocess.CalledProcessError(128, ["git", "diff"]),
    OSError("Cannot read Git object"),
])
def test_git_errors_stop_loudly_instead_of_reporting_a_heartbeat(failure, monkeypatch, tmp_path, capsys):
    def fail(*args):
        raise failure
    monkeypatch.setattr(publication, "_git", fail)
    output = tmp_path / "github-output"
    assert publication.main(["--github-output", str(output)]) == 1
    assert not output.exists()
    assert "publication stopped" in capsys.readouterr().err


@pytest.mark.parametrize("raw", [
    b"not-a-raw-diff", b"bad-header\0README.md\0",
    b":100644 100644 " + b"a" * 40 + b" " + b"b" * 40 + b" M\0\0",
])
def test_malformed_git_protocol_is_not_an_empty_diff(raw, monkeypatch):
    monkeypatch.setattr(publication, "_git", lambda *args: raw)
    with pytest.raises(ValueError):
        classify_staged()


def test_workflows_discover_all_offline_tests_and_use_the_publication_gate():
    root = Path(__file__).parent
    tracker = (root / ".github/workflows/track-releases.yml").read_text()
    ci = (root / ".github/workflows/tests.yml").read_text()
    for workflow in (tracker, ci):
        assert "python -m pytest -q --basetemp=.pytest-work" in workflow
    assert 'python publication.py --github-output "$GITHUB_OUTPUT" --summary "$GITHUB_STEP_SUMMARY"' in tracker
    assert "if: steps.publication.outputs.publish == 'true'" in tracker
    assert 'git commit -m "$COMMIT_TITLE"' in tracker
    assert "grep " not in tracker


def test_empty_version_selection_succeeds_with_bash_errexit_and_pipefail():
    root = Path(__file__).parent
    result = subprocess.run([
        "bash", "-e", "-o", "pipefail", "-c",
        f'TITLE=$({shlex.quote(sys.executable)} -c '
        '\'from publication import commit_title; print(commit_title(["tracker.py"]))\'); '
        'printf "%s\\n" "$TITLE"',
    ], cwd=root, check=True, capture_output=True, text=True)
    assert result.stdout.strip() == FALLBACK_TITLE
