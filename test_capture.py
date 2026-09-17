import copy
import json
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from apply_diffs import apply_diff_manual, reconstruct_version, verify_diffs
from capture_manifest import (
    canonical_bytes, load_manifest, producer_info, publish_manifest, seal_artifact, sha256,
    tree_hash, validate_manifest, validate_schema, verify_repository,
)
from test_frontend_snapshot import tmp_tracker


def release(version):
    return {"tag_name": version, "id": int(version.split(".")[-1]),
            "published_at": "2026-01-01T00:00:00Z", "assets": [{
                "name": "BGTracker-mac-arm64.zip", "id": 1, "size": 4, "digest": "sha256:" + sha256(b"data"),
            }]}


def code(tracker, version, content="old"):
    directory = tracker.releases_dir / version / "mac-arm64_code"
    (directory / "dist-electron").mkdir(parents=True, exist_ok=True)
    (directory / "dist").mkdir(exist_ok=True)
    (directory / "dist-electron" / "main.js").write_text("// synthetic\n" * 120 + content + "\n")
    (directory / "dist" / "index.html").write_text(f"<html>{version}</html>")
    (directory / "package.json").write_text('{"synthetic":true}\n')
    return directory


def capture_setup(tracker, monkeypatch, versions=("v1.0.0", "v1.0.1")):
    calls = []
    tracker.tracked_releases["releases"] = [{"tag": versions[0], "published_at": "2026-01-01T00:00:00Z"}]
    monkeypatch.setattr(tracker, "fetch_releases", lambda: [release(v) for v in versions])

    def extract(active_tracker, item):
        calls.append(item["tag_name"])
        code(active_tracker, item["tag_name"], item["tag_name"])
        return {"mac-arm64": {"code_extracted": True, "status": "available", "reason": None,
                             "verification": {"asset_id": 1, "asset_name": "BGTracker-mac-arm64.zip",
                                              "size": 4, "sha256": sha256(b"data"),
                                              "size_verified": True, "digest_verified": True}}}

    def beautify(source, destination):
        shutil.copytree(source, destination)
        return True

    monkeypatch.setattr(type(tracker), "download_and_extract_all", extract)
    monkeypatch.setattr(tracker, "_beautify_directory", beautify)
    return calls


def latest_manifest(tracker):
    record = tracker.tracked_releases["releases"][-1]
    return load_manifest(tracker.base_dir, record["capture"])


def test_fresh_runner_recovers_predecessor_without_reprocessing(tmp_tracker, monkeypatch):
    calls = capture_setup(tmp_tracker, monkeypatch)
    processed = tmp_tracker.run_once()
    assert calls == ["v1.0.0", "v1.0.1"]
    assert [r["tag"] for r in processed] == ["v1.0.1"]
    assert len(tmp_tracker.tracked_releases["releases"]) == 2
    assert not (tmp_tracker.releases_dir / "v1.0.0" / "metadata.json").exists()
    manifest = latest_manifest(tmp_tracker)
    assert manifest["completeness"]["complete"] is True
    assert manifest["architectures"]["mac-arm64"]["comparison"]["status"] == "changed"
    assert manifest["snapshots"]["raw"]["version"] == "v1.0.1"
    assert manifest["compatibility"] == {"status": "unverified", "requires_review": True}
    assert manifest["last_usable_comparisons"]["mac-arm64"]["to_version"] == "v1.0.1"
    calls.clear()
    assert tmp_tracker.run_once() == []
    assert calls == []


def test_missing_predecessor_metadata_is_unavailable(tmp_tracker, monkeypatch):
    capture_setup(tmp_tracker, monkeypatch)
    monkeypatch.setattr(tmp_tracker, "fetch_releases", lambda: [release("v1.0.1")])
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    assert manifest["architectures"]["mac-arm64"]["comparison"]["status"] == "unavailable"
    assert manifest["completeness"]["complete"] is False
    assert tmp_tracker.tracked_releases["releases"][-1]["diff_generated"] is None


def test_unchanged_and_unavailable_are_distinct(tmp_tracker):
    code(tmp_tracker, "v1.0.0")
    code(tmp_tracker, "v1.0.1")
    tmp_tracker.generate_diff("v1.0.0", "v1.0.1")
    stage = tmp_tracker.comparison_results["mac-arm64"]
    assert stage["status"] == "unchanged"
    assert (tmp_tracker.base_dir / stage["artifact"]["path"]).read_bytes() == b""
    shutil.rmtree(tmp_tracker.releases_dir / "v1.0.0")
    tmp_tracker.generate_diff("v1.0.0", "v1.0.1")
    assert tmp_tracker.comparison_results["mac-arm64"]["status"] == "unavailable"
    assert tmp_tracker.comparison_results["mac-arm64"]["artifact"] is None


@pytest.mark.parametrize("returncode", [2, 127])
def test_diff_errors_are_not_unchanged(tmp_tracker, monkeypatch, returncode):
    code(tmp_tracker, "v1.0.0")
    code(tmp_tracker, "v1.0.1")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: MagicMock(
        returncode=returncode, stdout="", stderr="synthetic failure"))
    tmp_tracker.generate_diff("v1.0.0", "v1.0.1")
    assert tmp_tracker.comparison_results["mac-arm64"]["status"] == "failed"
    assert not (tmp_tracker.diffs_dir / "v1.0.0_to_v1.0.1" / "app_code.diff").exists()


def test_missing_required_subdirectory_is_unavailable(tmp_tracker):
    old = code(tmp_tracker, "v1.0.0")
    code(tmp_tracker, "v1.0.1")
    shutil.rmtree(old / "dist-electron")
    (old / "dist" / "padding.js").write_text("synthetic" * 200)
    tmp_tracker.generate_diff("v1.0.0", "v1.0.1")
    assert tmp_tracker.comparison_results["mac-arm64"]["status"] == "unavailable"


def test_failed_capture_retries_and_preserves_immutable_attempt(tmp_tracker, monkeypatch):
    calls = capture_setup(tmp_tracker, monkeypatch)
    original = tmp_tracker._beautify_directory

    def fallback(source, destination):
        shutil.copytree(source, destination)
        return False

    monkeypatch.setattr(tmp_tracker, "_beautify_directory", fallback)
    tmp_tracker.run_once()
    old_record = copy.deepcopy(tmp_tracker.tracked_releases["releases"][-1])
    old_bytes = (tmp_tracker.base_dir / old_record["capture"]["path"]).read_bytes()
    assert not old_record["capture_complete"]
    monkeypatch.setattr(tmp_tracker, "_beautify_directory", original)
    tmp_tracker.run_once()
    assert latest_manifest(tmp_tracker)["completeness"]["complete"]
    assert len(tmp_tracker.tracked_releases["releases"]) == 2
    assert (tmp_tracker.base_dir / old_record["capture"]["path"]).read_bytes() == old_bytes
    assert calls.count("v1.0.0") == 2  # Retry revalidates predecessor identity through the cache path.
    assert calls.count("v1.0.1") == 2


def test_last_usable_survives_later_unavailable_comparison(tmp_tracker, monkeypatch):
    capture_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    shutil.rmtree(tmp_tracker.releases_dir / "v1.0.1")
    monkeypatch.setattr(tmp_tracker, "fetch_releases", lambda: [release("v1.0.2")])
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    assert manifest["architectures"]["mac-arm64"]["comparison"]["status"] == "unavailable"
    assert manifest["last_usable_comparisons"]["mac-arm64"]["to_version"] == "v1.0.1"


def test_manifest_integrity_schema_and_determinism(tmp_tracker, monkeypatch):
    capture_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    reference = publish_manifest(tmp_tracker.base_dir, manifest)
    assert reference == publish_manifest(tmp_tracker.base_dir, copy.deepcopy(manifest))
    assert reference["sha256"] == sha256(canonical_bytes(manifest))
    verify_repository(tmp_tracker.base_dir)
    path = tmp_tracker.base_dir / reference["path"]
    path.write_text(path.read_text() + " ")
    with pytest.raises(ValueError, match="integrity"):
        load_manifest(tmp_tracker.base_dir, reference)


@pytest.mark.parametrize("mutation", ["missing-stage", "incorrect-complete", "wrong-version", "approval"])
def test_manifest_rejects_false_claims(tmp_tracker, monkeypatch, mutation):
    capture_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    if mutation == "missing-stage":
        manifest["completeness"]["required_stages"].pop()
    elif mutation == "incorrect-complete":
        manifest["completeness"]["complete"] = False
    elif mutation == "wrong-version":
        manifest["snapshots"]["raw"]["version"] = "v0.0.0"
    else:
        manifest["compatibility"]["status"] = "verified"
    with pytest.raises(ValueError):
        validate_manifest(manifest)


def test_tree_hash_includes_paths_and_bytes_not_timestamps(tmp_path):
    (tmp_path / "one.txt").write_text("synthetic")
    initial = tree_hash(tmp_path)
    (tmp_path / "one.txt").touch()
    assert tree_hash(tmp_path) == initial
    (tmp_path / "one.txt").rename(tmp_path / "two.txt")
    assert tree_hash(tmp_path) != initial


def test_diffs_have_no_machine_paths_or_timestamps(tmp_tracker):
    code(tmp_tracker, "v1.0.0")
    new = code(tmp_tracker, "v1.0.1", "new")
    tmp_tracker.generate_diff("v1.0.0", "v1.0.1")
    first = tmp_tracker.comparison_results["mac-arm64"]["artifact"]
    (new / "dist-electron" / "main.js").touch()
    tmp_tracker.generate_diff("v1.0.0", "v1.0.1")
    second = tmp_tracker.comparison_results["mac-arm64"]["artifact"]
    assert first == second
    data = (tmp_tracker.base_dir / first["path"]).read_text()
    assert str(tmp_tracker.base_dir) not in data
    assert data.startswith("--- dist-electron/main.js\n")


def reconstruction_setup(tracker, monkeypatch):
    capture_setup(tracker, monkeypatch)
    tracker.run_once()
    return json.loads((tracker.base_dir / "diff_chain.json").read_text())


def test_reconstruction_is_backend_only(tmp_tracker, monkeypatch, capsys):
    chain = reconstruction_setup(tmp_tracker, monkeypatch)
    output = tmp_tracker.base_dir / "output"
    assert reconstruct_version(tmp_tracker.base_dir, chain, "v1.0.1", output)
    assert not (output / "dist").exists()
    assert (output / "dist-electron" / "main.js").read_text().endswith("v1.0.1\n")
    assert "NOT a full application" in capsys.readouterr().out
    assert verify_diffs(tmp_tracker.base_dir, chain)


def test_reconstruction_missing_baseline_fails_even_dry_run(tmp_tracker, monkeypatch, capsys):
    chain = reconstruction_setup(tmp_tracker, monkeypatch)
    shutil.rmtree(tmp_tracker.releases_dir / "v1.0.0")
    output = tmp_tracker.base_dir / "output"
    assert not reconstruct_version(tmp_tracker.base_dir, chain, "v1.0.1", output, dry_run=True)
    assert not output.exists()
    assert "Required baseline" in capsys.readouterr().out


def test_reconstruction_unavailable_or_corrupt_patch_fails_before_copy(tmp_tracker, monkeypatch):
    chain = reconstruction_setup(tmp_tracker, monkeypatch)
    stage = chain["versions"][1]["comparisons"]["mac-arm64"]
    artifact = tmp_tracker.base_dir / stage["artifact"]["path"]
    artifact.write_text("corrupt")
    output = tmp_tracker.base_dir / "output"
    assert not reconstruct_version(tmp_tracker.base_dir, chain, "v1.0.1", output)
    assert not output.exists()
    stage["status"] = "unavailable"
    assert not reconstruct_version(tmp_tracker.base_dir, chain, "v1.0.1", output)


def test_generated_chain_matches_schema(tmp_tracker, monkeypatch):
    chain = reconstruction_setup(tmp_tracker, monkeypatch)
    schema = json.loads(Path(__file__).with_name("diff_chain.schema.json").read_text())
    validate_schema(chain, schema)


def test_snapshot_failure_preserves_both_versions(tmp_tracker, monkeypatch):
    first = code(tmp_tracker, "v1.0.0")
    monkeypatch.setattr(tmp_tracker, "_beautify_directory",
                        lambda source, dest: shutil.copytree(source, dest) and True)
    assert tmp_tracker.update_frontend_snapshot("v1.0.0", first)
    before = [tree_hash(p) for p in (tmp_tracker.frontend_snapshot_dir, tmp_tracker.frontend_beautified_dir)]

    def fail(*args):
        raise OSError("synthetic disk error")

    monkeypatch.setattr(tmp_tracker, "_beautify_directory", fail)
    assert not tmp_tracker.update_frontend_snapshot("v1.0.1", first)
    assert before == [tree_hash(p) for p in (tmp_tracker.frontend_snapshot_dir, tmp_tracker.frontend_beautified_dir)]


def test_platform_availability_is_independent(tmp_tracker):
    tmp_tracker.architectures.append({"name": "windows", "pattern": "synthetic.exe"})
    code(tmp_tracker, "v1.0.0")
    code(tmp_tracker, "v1.0.1")
    tmp_tracker.generate_diff("v1.0.0", "v1.0.1")
    assert tmp_tracker.comparison_results["mac-arm64"]["status"] == "unchanged"
    assert tmp_tracker.comparison_results["windows"]["status"] == "unavailable"


def test_failed_extraction_is_cleaned_and_retried(tmp_tracker, monkeypatch):
    import requests

    item = release("v1.0.1")
    item["assets"] = [{"name": "BGTracker-mac-arm64.zip", "id": 123,
                       "size": 4, "digest": "sha256:" + sha256(b"data"),
                       "browser_download_url": "https://example.invalid/synthetic"}]
    response = MagicMock()
    response.iter_content.return_value = [b"data"]
    network = MagicMock(return_value=response)
    monkeypatch.setattr(requests, "get", network)
    calls = []

    def extract(*args):
        directory = code(tmp_tracker, "v1.0.1")
        calls.append(True)
        if len(calls) == 1:
            raise OSError("synthetic partial extraction")
        return directory

    monkeypatch.setattr(tmp_tracker, "extract_mac_app", extract)
    assert tmp_tracker.download_and_extract_all(item)["mac-arm64"]["status"] == "failed"
    assert not (tmp_tracker.releases_dir / "v1.0.1" / "mac-arm64_code").exists()
    assert tmp_tracker.download_and_extract_all(item)["mac-arm64"]["status"] == "available"
    assert network.call_count == 1
    assert tmp_tracker.download_and_extract_all(item)["mac-arm64"]["status"] == "available"
    assert network.call_count == 1  # Verified binary then identity cache avoid redundant downloads.


def test_truncated_download_never_becomes_cached_binary(tmp_tracker, monkeypatch):
    import requests

    item = release("v1.0.1")
    item["assets"] = [{"name": "BGTracker-mac-arm64.zip", "size": 10,
                       "browser_download_url": "https://example.invalid/synthetic"}]
    response = MagicMock()
    response.iter_content.return_value = [b"short"]
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: response)
    extraction = MagicMock()
    monkeypatch.setattr(tmp_tracker, "extract_mac_app", extraction)
    stage = tmp_tracker.download_and_extract_all(item)["mac-arm64"]
    assert stage["status"] == "failed"
    assert stage["reason"] == "download_failed"
    assert not list((tmp_tracker.releases_dir / "v1.0.1").glob("*.zip*"))
    extraction.assert_not_called()


def test_network_failure_has_truthful_download_stage(tmp_tracker, monkeypatch):
    import requests

    item = release("v1.0.1")
    item["assets"] = [{"name": "BGTracker-mac-arm64.zip",
                       "browser_download_url": "https://example.invalid/synthetic"}]

    def fail(*args, **kwargs):
        raise OSError("synthetic unavailable host")

    monkeypatch.setattr(requests, "get", fail)
    assert tmp_tracker.download_and_extract_all(item)["mac-arm64"]["reason"] == "download_failed"


def test_updated_release_identity_triggers_new_capture(tmp_tracker, monkeypatch):
    calls = capture_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    original = tmp_tracker.tracked_releases["releases"][-1]["capture"]
    changed = release("v1.0.1")
    changed["id"] = 999
    monkeypatch.setattr(tmp_tracker, "fetch_releases", lambda: [release("v1.0.0"), changed])
    tmp_tracker.run_once()
    assert latest_manifest(tmp_tracker)["upstream"]["release_id"] == 999
    assert tmp_tracker.tracked_releases["releases"][-1]["capture"] != original
    assert calls.count("v1.0.1") == 2


def test_available_snapshot_cannot_reference_mismatched_hash(tmp_tracker, monkeypatch):
    capture_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    manifest["snapshots"]["raw"]["artifact"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="path/hash"):
        validate_manifest(manifest)


def test_reconstruction_applies_additions_deletions_and_package_change(tmp_tracker, monkeypatch):
    chain = reconstruction_setup(tmp_tracker, monkeypatch)
    old = tmp_tracker.releases_dir / "v1.0.0" / "mac-arm64_code"
    new = tmp_tracker.releases_dir / "v1.0.1" / "mac-arm64_code"
    (old / "dist-electron" / "removed.js").write_text("synthetic deletion\n")
    (new / "dist-electron" / "added.js").write_text("synthetic addition\n")
    (new / "package.json").write_text('{"synthetic":"changed"}\n')
    tmp_tracker.generate_diff("v1.0.0", "v1.0.1")
    chain["versions"][1]["comparisons"] = tmp_tracker.comparison_results
    output = tmp_tracker.base_dir / "output"
    assert reconstruct_version(tmp_tracker.base_dir, chain, "v1.0.1", output)
    assert not (output / "dist-electron" / "removed.js").exists()
    assert (output / "dist-electron" / "added.js").read_text() == "synthetic addition\n"
    assert (output / "package.json").read_text() == (new / "package.json").read_text()


def test_legacy_empty_patch_is_not_proof_of_unchanged(tmp_tracker, monkeypatch):
    chain = reconstruction_setup(tmp_tracker, monkeypatch)
    chain["versions"][1].pop("comparisons")
    diff_dir = tmp_tracker.base_dir / chain["versions"][1]["diff_path"]
    (diff_dir / "comparison.json").unlink()
    (diff_dir / "app_code.diff").write_text("")
    assert not reconstruct_version(tmp_tracker.base_dir, chain, "v1.0.1", tmp_tracker.base_dir / "output")


def test_patch_failure_leaves_no_partial_reconstruction(tmp_tracker, monkeypatch):
    chain = reconstruction_setup(tmp_tracker, monkeypatch)
    old = tmp_tracker.releases_dir / "v1.0.0" / "mac-arm64_code" / "dist-electron" / "main.js"
    old.write_text("wrong baseline\n")
    output = tmp_tracker.base_dir / "output"
    assert not reconstruct_version(tmp_tracker.base_dir, chain, "v1.0.1", output)
    assert not output.exists()


def test_reconstruction_restores_evidence_from_hash_matching_tracked_diff(tmp_tracker, monkeypatch):
    chain = reconstruction_setup(tmp_tracker, monkeypatch)
    shutil.rmtree(tmp_tracker.base_dir / "capture-artifacts")
    output = tmp_tracker.base_dir / "output"
    assert reconstruct_version(tmp_tracker.base_dir, chain, "v1.0.1", output)
    assert not (output / "dist").exists()


@pytest.mark.parametrize("frontend_state", ["missing", "empty", "unattempted"])
def test_same_tag_retry_never_reuses_stale_snapshots(tmp_tracker, monkeypatch, frontend_state):
    capture_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    previous = latest_manifest(tmp_tracker)
    assert previous["completeness"]["complete"]
    snapshot_hashes = [tree_hash(path) for path in (
        tmp_tracker.frontend_snapshot_dir, tmp_tracker.frontend_beautified_dir)]
    tmp_tracker.tracked_releases["releases"][-1]["capture_complete"] = False
    if frontend_state == "unattempted":
        monkeypatch.setattr(tmp_tracker, "update_frontend_snapshot", lambda *args: False)
    else:
        extract = tmp_tracker.download_and_extract_all

        def missing_frontend(item):
            result = extract(item)
            if item["tag_name"] == "v1.0.1":
                frontend = tmp_tracker.releases_dir / "v1.0.1" / "mac-arm64_code" / "dist"
                shutil.rmtree(frontend)
                if frontend_state == "empty":
                    frontend.mkdir()
            return result

        monkeypatch.setattr(tmp_tracker, "download_and_extract_all", missing_frontend)
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    assert manifest["completeness"]["complete"] is False
    assert manifest["architectures"]["mac-arm64"]["comparison"]["status"] in {"changed", "unchanged"}
    for snapshot in manifest["snapshots"].values():
        assert snapshot["status"] == "unavailable"
        assert snapshot["reason"] == "snapshot_not_captured"
        assert snapshot["artifact"] is None
    assert snapshot_hashes == [tree_hash(path) for path in (
        tmp_tracker.frontend_snapshot_dir, tmp_tracker.frontend_beautified_dir)]


@pytest.mark.parametrize("frontend_state", ["missing", "empty", "older-version"])
def test_snapshot_early_return_clears_previous_success(tmp_tracker, monkeypatch, frontend_state):
    capture_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    assert tmp_tracker.snapshot_status == {"raw": "available", "beautified": "available"}
    directory = tmp_tracker.releases_dir / "v1.0.1" / "mac-arm64_code"
    tag = "v1.0.1"
    if frontend_state == "older-version":
        tag = "v1.0.0"
    else:
        shutil.rmtree(directory / "dist")
        if frontend_state == "empty":
            (directory / "dist").mkdir()
    assert tmp_tracker.update_frontend_snapshot(tag, directory) is False
    assert tmp_tracker.snapshot_status == {"raw": "unavailable", "beautified": "unavailable"}


def test_predecessor_with_existing_code_still_validates_identity(tmp_tracker, monkeypatch):
    import requests

    old = code(tmp_tracker, "v1.0.0", "unverified legacy cache")
    code(tmp_tracker, "v1.0.1")
    item = release("v1.0.0")
    item["assets"] = [{"name": "BGTracker-mac-arm64.zip", "size": 4,
                       "browser_download_url": "https://example.invalid/synthetic"}]
    request = MagicMock(side_effect=OSError("synthetic unavailable download"))
    monkeypatch.setattr(requests, "get", request)
    recovery = tmp_tracker.recover_predecessor("v1.0.0", item)
    request.assert_called_once()
    assert recovery["mac-arm64"]["status"] == "failed"
    assert not old.exists()  # Unverified cache was rejected by the normal extraction path.
    tmp_tracker.generate_diff("v1.0.0", "v1.0.1", recovery)
    assert tmp_tracker.comparison_results["mac-arm64"]["status"] == "failed"
    assert tmp_tracker.comparison_results["mac-arm64"]["artifact"] is None


@pytest.mark.parametrize("failure", ["metadata-missing", "asset-missing", "recovery-error"])
def test_unvalidated_existing_predecessor_cannot_become_usable(tmp_tracker, monkeypatch, failure):
    capture_setup(tmp_tracker, monkeypatch)
    old = code(tmp_tracker, "v1.0.0", "unvalidated bytes")
    extract = tmp_tracker.download_and_extract_all
    if failure == "metadata-missing":
        monkeypatch.setattr(tmp_tracker, "fetch_releases", lambda: [release("v1.0.1")])
    else:
        def unavailable(item):
            if item["tag_name"] == "v1.0.0":
                if failure == "recovery-error":
                    raise OSError("synthetic recovery error")
                return {"mac-arm64": {"status": "unavailable", "code_extracted": False}}
            return extract(item)
        monkeypatch.setattr(tmp_tracker, "download_and_extract_all", unavailable)
    tmp_tracker.run_once()
    assert old.is_dir()  # Presence/byte count alone must never override failed validation.
    manifest = latest_manifest(tmp_tracker)
    stage = manifest["architectures"]["mac-arm64"]["comparison"]
    assert stage["status"] == ("failed" if failure == "recovery-error" else "unavailable")
    assert stage["artifact"] is None
    assert manifest["completeness"]["complete"] is False


@pytest.mark.parametrize("manual", [False, True])
def test_reconstruction_preserves_truncated_empty_target(tmp_tracker, monkeypatch, manual):
    chain = reconstruction_setup(tmp_tracker, monkeypatch)
    old = tmp_tracker.releases_dir / "v1.0.0" / "mac-arm64_code"
    new = tmp_tracker.releases_dir / "v1.0.1" / "mac-arm64_code"
    (old / "dist-electron" / "empty.js").write_text("truncate this synthetic file\n")
    (new / "dist-electron" / "empty.js").write_bytes(b"")
    (old / "dist-electron" / "deleted.js").write_text("delete this synthetic file\n")
    diff_dir = tmp_tracker.generate_diff("v1.0.0", "v1.0.1")
    chain["versions"][1]["comparisons"] = tmp_tracker.comparison_results
    output = tmp_tracker.base_dir / "output"
    if manual:
        shutil.copytree(old, output)
        assert apply_diff_manual(tmp_tracker.base_dir, diff_dir / "app_code.diff", output, "mac-arm64")
    else:
        assert reconstruct_version(tmp_tracker.base_dir, chain, "v1.0.1", output)
    assert (output / "dist-electron" / "empty.js").is_file()
    assert (output / "dist-electron" / "empty.js").read_bytes() == b""
    assert not (output / "dist-electron" / "deleted.js").exists()


def test_header_like_hunk_content_is_not_a_deletion(tmp_tracker):
    output = tmp_tracker.base_dir / "output"
    (output / "dist-electron").mkdir(parents=True)
    (output / "dist-electron" / "main.js").write_text("old\n")
    (output / "dist-electron" / "kept.js").write_bytes(b"")
    diff = tmp_tracker.base_dir / "synthetic.diff"
    diff.write_text(
        "--- dist-electron/main.js\n+++ dist-electron/main.js\n"
        "@@ -1 +1,2 @@\n-old\n+-- dist-electron/kept.js\n+++ /dev/null\n"
    )
    assert apply_diff_manual(tmp_tracker.base_dir, diff, output, "mac-arm64")
    assert (output / "dist-electron" / "kept.js").is_file()
    assert (output / "dist-electron" / "main.js").read_text() == "-- dist-electron/kept.js\n++ /dev/null\n"


def test_legacy_epoch_deletion_still_removes_explicit_target(tmp_tracker):
    output = tmp_tracker.base_dir / "output"
    (output / "dist-electron").mkdir(parents=True)
    (output / "dist-electron" / "deleted.js").write_text("old\n")
    diff = tmp_tracker.base_dir / "synthetic.diff"
    diff.write_text(
        "--- /legacy/mac-arm64_code/dist-electron/deleted.js\t2026-01-01 00:00:00 +0000\n"
        "+++ /legacy/mac-arm64_code/dist-electron/deleted.js\t1970-01-01 00:00:00 +0000\n"
        "@@ -1 +0,0 @@\n-old\n"
    )
    assert apply_diff_manual(tmp_tracker.base_dir, diff, output, "mac-arm64")
    assert not (output / "dist-electron" / "deleted.js").exists()


@pytest.mark.parametrize("kind", ["manifest", "artifact"])
def test_interrupted_immutable_write_never_publishes_partial_bytes(tmp_tracker, monkeypatch, kind):
    capture_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    manifest["producer"]["version"] = "synthetic-retry"
    if kind == "manifest":
        data = canonical_bytes(manifest)
        final = tmp_tracker.base_dir / "manifests" / "v1.0.1" / f"{sha256(data)}.json"
        publish = lambda: publish_manifest(tmp_tracker.base_dir, manifest)
    else:
        data = b"synthetic artifact for interrupted publication\n"
        source = tmp_tracker.base_dir / "synthetic.diff"
        source.write_bytes(data)
        final = tmp_tracker.base_dir / "capture-artifacts" / f"{sha256(data)}.diff"
        publish = lambda: seal_artifact(tmp_tracker.base_dir, source)
    real_open = Path.open

    @contextmanager
    def interrupted_open(path, mode="r", *args, **kwargs):
        with real_open(path, mode, *args, **kwargs) as stream:
            if mode == "xb" and path.name.endswith(".pending"):
                proxy = MagicMock(wraps=stream)

                def partial_write(content):
                    stream.write(content[:3])
                    stream.flush()
                    assert not final.exists()
                    raise OSError("synthetic interrupted write")

                proxy.write.side_effect = partial_write
                yield proxy
            else:
                yield stream

    with monkeypatch.context() as scope:
        scope.setattr(Path, "open", interrupted_open)
        with pytest.raises(OSError, match="interrupted write"):
            publish()
    assert not final.exists()
    assert not list(final.parent.glob("*.pending"))
    verify_repository(tmp_tracker.base_dir)
    publish()
    assert final.read_bytes() == data
    verify_repository(tmp_tracker.base_dir)


@pytest.mark.parametrize("kind", ["manifest", "artifact"])
def test_existing_corrupt_immutable_final_is_not_overwritten(tmp_tracker, monkeypatch, kind):
    capture_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    if kind == "manifest":
        final = tmp_tracker.base_dir / tmp_tracker.tracked_releases["releases"][-1]["capture"]["path"]
        publish = lambda: publish_manifest(tmp_tracker.base_dir, manifest)
    else:
        source = tmp_tracker.base_dir / "synthetic.diff"
        source.write_bytes(b"synthetic evidence\n")
        reference = seal_artifact(tmp_tracker.base_dir, source)
        final = tmp_tracker.base_dir / reference["path"]
        publish = lambda: seal_artifact(tmp_tracker.base_dir, source)
    final.write_bytes(b"corrupt partial final")
    with pytest.raises(ValueError, match="integrity"):
        publish()
    assert final.read_bytes() == b"corrupt partial final"


@pytest.mark.parametrize("kind", ["manifest", "artifact"])
def test_immutable_publish_never_overwrites_racing_final(tmp_tracker, monkeypatch, kind):
    import capture_manifest

    capture_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    manifest["producer"]["version"] = "synthetic-race"
    if kind == "manifest":
        data = canonical_bytes(manifest)
        final = tmp_tracker.base_dir / "manifests" / "v1.0.1" / f"{sha256(data)}.json"
        publish = lambda: publish_manifest(tmp_tracker.base_dir, manifest)
    else:
        data = b"synthetic race evidence\n"
        source = tmp_tracker.base_dir / "synthetic.diff"
        source.write_bytes(data)
        final = tmp_tracker.base_dir / "capture-artifacts" / f"{sha256(data)}.diff"
        publish = lambda: seal_artifact(tmp_tracker.base_dir, source)
    real_link = capture_manifest.os.link

    def competing_link(source, destination):
        assert source.read_bytes() == data
        assert not destination.exists()
        destination.write_bytes(b"competing corrupt final")
        real_link(source, destination)

    monkeypatch.setattr(capture_manifest.os, "link", competing_link)
    with pytest.raises(ValueError, match="integrity"):
        publish()
    assert final.read_bytes() == b"competing corrupt final"
    assert not list(final.parent.glob("*.pending"))
