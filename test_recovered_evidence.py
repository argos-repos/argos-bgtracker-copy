"""Offline byte/metadata checks; never apply patches or execute their contents."""

import hashlib
import json
import re
from pathlib import Path, PurePosixPath

import pytest


ROOT = Path(__file__).resolve().parent
RECOVERY_ROOT = "recovered-evidence/backfill-20260419"
HEADER_ROOT = "Q:/personal projects/buyingaio-bgtracker-copy/releases"
HEAD = "1b22adf5eb17f852de7cd6480bd88819df789f5d"
FIRST_COMMIT = "6d03ac9e253f20459c767af38bd0d7382acbcf8c"
TRANSITIONS = {
    "v1.9.0_to_v1.9.1": HEAD,
    "v1.9.3_to_v1.10.0": HEAD,
    "v1.41.1_to_v1.50.0": FIRST_COMMIT,
}
PATCHES = {
    "app_code.diff": "mac-arm64",
    "app_code_mac-x64.diff": "mac-x64",
    "app_code_windows.diff": "windows",
}
PATCH_CHECKS = [
    "utf8", "nonempty_unified_diff", "nonpackage_changes", "hunk_lengths",
    "version_headers", "safe_relative_file_paths",
]
HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?")


@pytest.fixture(scope="module")
def registry():
    return json.loads((ROOT / "recovered-evidence.json").read_text(encoding="utf-8"))


def safe_relative_path(value):
    if (
        not isinstance(value, str)
        or not value
        or "\\" in value
        or ":" in value
        or any(ord(character) < 32 for character in value)
        or any(part in ("", ".", "..") for part in value.split("/"))
    ):
        raise ValueError("unsafe relative path")
    return PurePosixPath(value)


def artifact_bytes(artifact):
    relative = safe_relative_path(artifact["recovery_path"])
    if relative.parts[:2] != tuple(RECOVERY_ROOT.split("/")):
        raise ValueError("artifact outside quarantine")
    path = ROOT.joinpath(*relative.parts)
    for candidate in (path, *path.parents):
        if candidate == ROOT:
            break
        if candidate.is_symlink():
            raise ValueError("symlink in quarantine path")
    if not path.resolve().is_relative_to(ROOT / RECOVERY_ROOT):
        raise ValueError("artifact escaped quarantine")
    return path.read_bytes()


def header_path(line, version, platform):
    raw = line[4:].split("\t", 1)[0]
    decoded = json.loads(raw) if raw.startswith('"') else raw
    if not isinstance(decoded, str):
        raise ValueError("invalid header path")
    normalized = decoded.replace("\\", "/")
    prefix = f"{HEADER_ROOT}/{version}/{platform}_code/"
    if not normalized.startswith(prefix):
        raise ValueError("unexpected header root, version, or platform")
    return safe_relative_path(normalized[len(prefix):]).as_posix()


def inspect_patch(data, old_version, new_version, platform):
    lines = [line.removesuffix("\r") for line in data.decode("utf-8").split("\n")]
    files = []
    file_hunks = []
    counts = {"files_changed": 0, "hunks": 0, "lines_added": 0, "lines_removed": 0}
    nonpackage_changes = False
    previous_body_line = False
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line and index == len(lines) - 1:
            break
        if (
            not line and files and all(file_hunks)
            and index + 1 < len(lines) and lines[index + 1].startswith("--- ")
        ):
            previous_body_line = False
            index += 1
            continue
        if line.startswith("diff "):
            # Legacy command preambles are data, not shell commands.
            previous_body_line = False
            index += 1
            continue
        if line.startswith("--- "):
            if index + 1 >= len(lines) or not lines[index + 1].startswith("+++ "):
                raise ValueError(f"unpaired file header at line {index + 1}")
            old_path = header_path(line, old_version, platform)
            new_path = header_path(lines[index + 1], new_version, platform)
            if old_path != new_path or old_path in files:
                raise ValueError(f"mismatched or duplicate file paths at line {index + 1}")
            files.append(old_path)
            file_hunks.append(0)
            previous_body_line = False
            index += 2
            continue
        match = HUNK.fullmatch(line)
        if match:
            if not files:
                raise ValueError(f"hunk without file headers at line {index + 1}")
            old_remaining = int(match[2]) if match[2] is not None else 1
            new_remaining = int(match[4]) if match[4] is not None else 1
            hunk_line = index + 1
            counts["hunks"] += 1
            file_hunks[-1] += 1
            previous_body_line = False
            index += 1
            while old_remaining or new_remaining:
                if index >= len(lines):
                    raise ValueError(f"truncated hunk at line {hunk_line}")
                body = lines[index]
                if body == "\\ No newline at end of file" and previous_body_line:
                    previous_body_line = False
                    index += 1
                    continue
                if not body or body[0] not in " +-":
                    raise ValueError(f"invalid hunk body at line {index + 1}")
                prefix = body[0]
                old_remaining -= int(prefix in " -")
                new_remaining -= int(prefix in " +")
                if old_remaining < 0 or new_remaining < 0:
                    raise ValueError(f"hunk count overflow at line {hunk_line}")
                counts["lines_added"] += int(prefix == "+")
                counts["lines_removed"] += int(prefix == "-")
                if prefix in "+-" and files[-1] != "package.json":
                    nonpackage_changes = True
                previous_body_line = True
                index += 1
            continue
        if line == "\\ No newline at end of file" and previous_body_line:
            previous_body_line = False
            index += 1
            continue
        raise ValueError(f"unexpected unified-diff structure at line {index + 1}")
    if not files or not all(file_hunks) or not counts["hunks"]:
        raise ValueError("empty or header-only diff")
    if not nonpackage_changes:
        raise ValueError("no non-package changes")
    counts["files_changed"] = len(files)
    return {"counts": counts, "files": files}


def get_transition(registry, name):
    return next(
        item for item in registry["transitions"]
        if f'{item["from_version"]}_to_{item["to_version"]}' == name
    )


def get_artifact(transition, name):
    return next(
        item for item in transition["artifacts"]
        if PurePosixPath(item["source_path"]).name == name
    )


def test_registry_pins_original_source_and_archive_identity(registry):
    assert registry["registry_version"] == 1
    assert registry["recovery_id"] == "backfill-20260419"
    assert registry["recovery_root"] == RECOVERY_ROOT
    source = registry["source"]
    assert source["repository"] == "buyingaioorg/buyingaio-bgtracker-copy"
    assert source["branch"] == "feat/backfill-v1.41.1-v1.50.0-diff"
    assert source["head"] == HEAD
    assert source["unmerged_commits"] == [FIRST_COMMIT, HEAD]
    assert source["merge_base"] == "2a2999291c874b09f36dd71665acceec0a337ee0"
    assert source["original_published_main"] == "2312486135cda5c168e1f25495ed0f4183c5cfa8"
    assert source["archive"]["file"] == "buyingaio-bgtracker-copy-original.bundle"
    assert source["archive"]["sha256"] == (
        "3cadba051ba0e7719c995e3e7f49e48e3d2d078e6397a6ceb1a7ceea143f4b02"
    )
    assert source["archive"]["storage"] == "private-maintainer-managed-offline-bundle"
    assert registry["verification"]["historical_header_root"] == HEADER_ROOT
    assert len(registry["transitions"]) == 3
    assert {
        f'{item["from_version"]}_to_{item["to_version"]}'
        for item in registry["transitions"]
    } == set(TRANSITIONS)


@pytest.mark.parametrize("name", TRANSITIONS)
def test_recovered_file_identity_and_mapping(registry, name):
    transition = get_transition(registry, name)
    assert transition["source_commit"] == TRANSITIONS[name]
    assert len(transition["artifacts"]) == 4
    assert {
        PurePosixPath(item["source_path"]).name for item in transition["artifacts"]
    } == {*PATCHES, "summary.md"}
    for artifact in transition["artifacts"]:
        filename = PurePosixPath(artifact["source_path"]).name
        assert artifact["source_path"] == f"diffs/{name}/{filename}"
        assert artifact["recovery_path"] == f"{RECOVERY_ROOT}/{name}/{filename}"
        safe_relative_path(artifact["source_path"])
        assert artifact["kind"] == ("summary" if filename == "summary.md" else "unified_diff")
        assert artifact["source_change"] == ("M" if filename == "summary.md" else "A")
        raw = artifact_bytes(artifact)
        assert len(raw) == artifact["bytes"] > 0
        assert hashlib.sha256(raw).hexdigest() == artifact["sha256"], artifact["recovery_path"]
        blob = b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw
        assert hashlib.sha1(blob).hexdigest() == artifact["git_blob_sha1"]
        raw.decode("utf-8")


@pytest.mark.parametrize("name", TRANSITIONS)
@pytest.mark.parametrize("filename,platform", PATCHES.items())
def test_meaningful_patch_structure_and_versions(registry, name, filename, platform):
    transition = get_transition(registry, name)
    artifact = get_artifact(transition, filename)
    assert artifact["platform"] == platform
    observed = inspect_patch(
        artifact_bytes(artifact), transition["from_version"], transition["to_version"], platform
    )
    assert observed["counts"] == artifact["counts"]
    assert observed["counts"]["files_changed"] >= 2
    assert "package.json" in observed["files"]
    assert any(path.startswith("dist-electron/") for path in observed["files"])
    assert artifact["checks_passed"] == PATCH_CHECKS
    assert artifact["issues"] == []


@pytest.mark.parametrize("name", TRANSITIONS)
def test_original_summary_discrepancies_are_retained(registry, name):
    transition = get_transition(registry, name)
    summary = artifact_bytes(get_artifact(transition, "summary.md")).decode("utf-8").replace("\r", "")
    assert summary.split("\n", 1)[0] == (
        f'# Diff Summary: {transition["from_version"]} → {transition["to_version"]}'
    )
    claimed = {}
    for label in ("Files Changed", "Lines Added", "Lines Removed"):
        values = re.findall(rf"^- \*\*{label}:\*\* (\d+)$", summary, re.MULTILINE)
        assert len(values) == 1
        claimed[label.lower().replace(" ", "_")] = int(values[0])
    patch = inspect_patch(
        artifact_bytes(get_artifact(transition, "app_code.diff")),
        transition["from_version"], transition["to_version"], "mac-arm64",
    )
    observed = {key: patch["counts"][key] for key in claimed}
    assert "package.json" in patch["files"]
    assert claimed["lines_added"] == observed["lines_added"]
    assert claimed["lines_removed"] == observed["lines_removed"]
    assert claimed["files_changed"] + 1 == observed["files_changed"]
    labels = re.findall(r"^- `([^`]+)`$", summary, re.MULTILINE)
    assert len(labels) == claimed["files_changed"]
    assert all(label.endswith('"') for label in labels)
    assert transition["summary_verification"] == {
        "reference_artifact": "app_code.diff",
        "claimed_counts": claimed,
        "observed_counts": observed,
        "checks_passed": ["utf8", "from_to_title", "lines_added", "lines_removed"],
        "issues": [
            f'files_changed: summary claims {claimed["files_changed"]}; '
            f'app_code.diff contains {observed["files_changed"]} file header pairs, including package.json.',
            "Changed Files labels retain a trailing double quote from legacy path parsing.",
        ],
    }


def test_all_22_branch_paths_have_an_explicit_disposition(registry):
    recovered = [
        artifact["source_path"] for transition in registry["transitions"]
        for artifact in transition["artifacts"]
    ]
    skipped = [
        item["source_path"] for group in registry["not_recovered"]
        for item in group["files"]
    ]
    expected_skipped = {
        f"diffs/{transition}/{filename}"
        for transition in ("v1.7.1_to_v1.7.2", "v1.41.0_to_v1.41.1")
        for filename in (*PATCHES, "summary.md")
    } | {"tracker.py", ".github/workflows/track-releases.yml"}
    assert len(recovered) == len(set(recovered)) == 12
    assert len(skipped) == len(set(skipped)) == 10
    assert set(skipped) == expected_skipped
    assert not set(recovered) & set(skipped)
    assert {group["classification"] for group in registry["not_recovered"]} == {
        "header-and-newline-metadata-only", "header-only",
        "header-and-context-encoding-change", "summary-timestamp-and-line-endings-only",
        "obsolete-runtime-not-imported",
    }
    for group in registry["not_recovered"]:
        assert group["reason"]
        for item in group["files"]:
            safe_relative_path(item["source_path"])
            assert re.fullmatch(r"[0-9a-f]{64}", item["original_main_sha256"])
            assert re.fullmatch(r"[0-9a-f]{64}", item["source_head_sha256"])
            assert "recovery_path" not in item


def test_quarantine_is_unverified_and_not_active_capture_input(registry):
    for record in (registry, *registry["transitions"]):
        assert record["status"] == "legacy-unverified"
        assert record["requires_baseline_verification"] is True
    assert registry["quarantine_policy"] == {
        "active_capture_evidence": False,
        "runtime_application_allowed": False,
        "immutable_manifest_updates": False,
        "patch_chain_updates": False,
        "baseline_verification": "not_performed",
        "upstream_reconstruction": "not_verified",
        "compatibility": "not_assessed",
        "completeness": "not_assessed",
    }
    expected_files = {
        artifact["recovery_path"] for transition in registry["transitions"]
        for artifact in transition["artifacts"]
    } | {"recovered-evidence/README.md", "recovered-evidence/.gitattributes"}
    assert (ROOT / "recovered-evidence/.gitattributes").read_text(encoding="utf-8") == (
        "backfill-20260419/** -text -whitespace\n"
    )
    assert not (ROOT / "recovered-evidence").is_symlink()
    actual_files = set()
    for path in (ROOT / "recovered-evidence").rglob("*"):
        assert not path.is_symlink(), path
        if path.is_file():
            assert not path.stat().st_mode & 0o111, path
            actual_files.add(path.relative_to(ROOT).as_posix())
    assert actual_files == expected_files
    active_metadata = [
        ROOT / "tracked_releases.json", ROOT / "diff_chain.json",
        *ROOT.glob("releases/**/*manifest*.json"),
    ]
    for path in active_metadata:
        assert "recovered-evidence" not in path.read_text(encoding="utf-8"), path


@pytest.mark.parametrize("path", [
    "", "/absolute", "../escape", "a/../escape", "./file", "a/./file",
    "a//file", "a/", r"a\..\escape", "C:/escape", "a/\0file", "a/\nfile",
])
def test_path_validation_rejects_escapes(path):
    with pytest.raises(ValueError, match="unsafe relative path"):
        safe_relative_path(path)


def test_artifact_reader_rejects_active_diff_path():
    with pytest.raises(ValueError, match="outside quarantine"):
        artifact_bytes({"recovery_path": "diffs/v1.9.0_to_v1.9.1/app_code.diff"})


def synthetic_patch(path="dist-electron/example.js"):
    old = f"{HEADER_ROOT}/v1.0.0/mac-arm64_code/{path}"
    new = f"{HEADER_ROOT}/v1.0.1/mac-arm64_code/{path}"
    return (
        f"--- {json.dumps(old)}\told timestamp\n"
        f"+++ {json.dumps(new)}\tnew timestamp\n"
        "@@ -1 +1 @@\n-old synthetic text\n+new synthetic text\n"
    ).encode("utf-8")


def test_parser_checks_synthetic_metadata_without_executing_preambles():
    data = b"diff opaque historical command, not executed\n" + synthetic_patch()
    result = inspect_patch(data, "v1.0.0", "v1.0.1", "mac-arm64")
    assert result["counts"] == {
        "files_changed": 1, "hunks": 1, "lines_added": 1, "lines_removed": 1,
    }
    assert result["files"] == ["dist-electron/example.js"]


def test_parser_accepts_legacy_separator_before_package_diff():
    data = synthetic_patch() + b"\n" + synthetic_patch("package.json")
    result = inspect_patch(data, "v1.0.0", "v1.0.1", "mac-arm64")
    assert result["counts"] == {
        "files_changed": 2, "hunks": 2, "lines_added": 2, "lines_removed": 2,
    }
    assert result["files"] == ["dist-electron/example.js", "package.json"]


@pytest.mark.parametrize("data", [
    b"",
    b"\xff",
    b"@@ -1 +1 @@\n-old\n+new\n",
    synthetic_patch().replace(b"+new synthetic text\n", b""),
    synthetic_patch().replace(b"@@ -1 +1 @@", b"@@ -1,0 +1 @@"),
    synthetic_patch().replace(b"+++ ", b"invalid ", 1),
    synthetic_patch("package.json"),
])
def test_parser_rejects_malformed_or_nonmeaningful_patches(data):
    with pytest.raises(ValueError):
        inspect_patch(data, "v1.0.0", "v1.0.1", "mac-arm64")


@pytest.mark.parametrize("old,new", [
    (b"/v1.0.0/", b"/v9.0.0/"),
    (b"/v1.0.1/", b"/v9.0.1/"),
    (b"/mac-arm64_code/", b"/windows_code/"),
    (b"Q:/personal projects", b"R:/unexpected root"),
    (b"/dist-electron/example.js", b"/../escape.js"),
    (b"/dist-electron/example.js", b"//absolute.js"),
])
def test_parser_rejects_wrong_versions_platforms_and_header_escapes(old, new):
    with pytest.raises(ValueError):
        inspect_patch(synthetic_patch().replace(old, new), "v1.0.0", "v1.0.1", "mac-arm64")
