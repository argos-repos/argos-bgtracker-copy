"""Offline latest-only policy, bounded acquisition and evidence contract regressions."""

import copy
import json
import shutil
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

from capture_manifest import (
    canonical_bytes, load_manifest, producer_info, publish_manifest, sha256,
    validate_manifest, verify_artifacts, verify_asset, verify_repository,
)
from capture_tools import TOOLS, tool_command
from release_selection import is_stable, platform_policy, select_latest, select_predecessor
from test_capture import capture_setup, code, latest_manifest, release
from test_frontend_snapshot import tmp_tracker


def multi_setup(tracker, monkeypatch, *, optional_present=False, failure=None):
    tracker.architectures[:] = [
        {"name": name, "pattern": pattern, "type": kind, "required": name != "linux"}
        for name, pattern, kind in (
            ("mac-arm64", "BGTracker-mac-arm64.zip", "mac-zip"),
            ("mac-x64", "BGTracker-mac-x64.zip", "mac-zip"),
            ("windows", "BGTracker-Setup.exe", "windows-nsis"),
            ("linux", "BGTracker-linux-amd64.deb", "linux-deb"),
        )
    ]
    releases = [release(tag) for tag in ("v1.65.2", "v1.65.3")]
    for item in releases:
        item["assets"] = [
            {"name": arch["pattern"], "id": i, "size": 4, "digest": "sha256:" + sha256(b"data")}
            for i, arch in enumerate(tracker.architectures)
            if arch["name"] != "linux" or optional_present
        ]
    calls = []

    def extract(active_tracker, item):
        calls.append(item["tag_name"])
        source = code(active_tracker, item["tag_name"], item["tag_name"])
        results = {}
        for arch in active_tracker.architectures:
            name = arch["name"]
            asset = next((asset for asset in item["assets"] if asset["name"] == arch["pattern"]), None)
            if not asset or name == failure:
                results[name] = {"status": "failed" if asset else "unavailable",
                                 "reason": "extraction_failed" if asset else "asset_missing", "code_extracted": False}
                continue
            if name != "mac-arm64":
                shutil.copytree(source, source.parent / f"{name}_code", dirs_exist_ok=True)
            results[name] = {
                "status": "available", "reason": None, "code_extracted": True,
                "verification": {"asset_id": asset["id"], "asset_name": asset["name"], "size": 4,
                                 "sha256": sha256(b"data"), "size_verified": True, "digest_verified": True},
            }
        return results

    monkeypatch.setattr(tracker, "fetch_releases", lambda: releases)
    monkeypatch.setattr(type(tracker), "download_and_extract_all", extract)
    monkeypatch.setattr(tracker, "_beautify_directory", lambda src, dest: bool(shutil.copytree(src, dest)))
    return releases, calls


def test_optional_linux_absence_is_complete_and_does_not_retry(tmp_tracker, monkeypatch):
    _, calls = multi_setup(tmp_tracker, monkeypatch)
    results = tmp_tracker.run_once()
    assert [record["tag"] for record in results] == ["v1.65.3"]
    assert calls == ["v1.65.2", "v1.65.3"]
    manifest = latest_manifest(tmp_tracker)
    assert manifest["schema_version"] == 2
    assert manifest["platform_policy"] == {
        "primary": "mac-arm64", "required": ["mac-arm64", "mac-x64", "windows"], "optional": ["linux"],
    }
    assert manifest["completeness"]["complete"]
    assert not any(".linux." in stage for stage in manifest["completeness"]["required_stages"])
    assert manifest["architectures"]["linux"]["extraction"] == {
        "status": "unavailable", "reason": "asset_missing", "artifact": None, "verification": None,
    }
    assert manifest["architectures"]["linux"]["comparison"]["status"] == "unavailable"
    assert manifest["predecessor"]["upstream"]["version"] == "v1.65.2"
    assert manifest["predecessor"]["architectures"]["windows"]["artifact"]
    assert results[-1]["diff_generated"]
    verify_repository(tmp_tracker.base_dir, require_artifacts=True)
    before = (tmp_tracker.base_dir / "capture-status.json").read_bytes()
    manifest_count = len(list((tmp_tracker.base_dir / "manifests").glob("*/*.json")))
    calls.clear()
    assert tmp_tracker.run_once() == []
    assert calls == []
    assert before == (tmp_tracker.base_dir / "capture-status.json").read_bytes()
    assert manifest_count == len(list((tmp_tracker.base_dir / "manifests").glob("*/*.json")))


@pytest.mark.parametrize("failure", ["windows", "linux"])
def test_required_failures_block_readiness_optional_failures_do_not(tmp_tracker, monkeypatch, failure):
    _, calls = multi_setup(tmp_tracker, monkeypatch, optional_present=True, failure=failure)
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    assert manifest["architectures"][failure]["extraction"]["status"] == "failed"
    assert manifest["completeness"]["complete"] is (failure == "linux")
    assert manifest["compatibility"] == {"status": "unverified", "requires_review": True}
    calls.clear()
    tmp_tracker.run_once()
    assert bool(calls) is (failure == "windows")


def test_config_can_make_linux_required(tmp_tracker, monkeypatch):
    multi_setup(tmp_tracker, monkeypatch)
    tmp_tracker.architectures[-1]["required"] = True
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    assert not manifest["completeness"]["complete"]
    assert "architectures.linux.extraction" in manifest["completeness"]["required_stages"]


def test_new_optional_asset_retriggers_once(tmp_tracker, monkeypatch):
    releases, calls = multi_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    first = latest_manifest(tmp_tracker)
    for item in releases:
        item["assets"].append({"name": "BGTracker-linux-amd64.deb", "id": 3, "size": 4,
                               "digest": "sha256:" + sha256(b"data")})
    calls.clear()
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    assert calls == ["v1.65.2", "v1.65.3"]
    assert manifest["architectures"]["linux"]["comparison"]["status"] == "changed"
    assert first["architectures"]["linux"]["comparison"]["status"] == "unavailable"
    assert tmp_tracker.run_once() == []


def test_missing_linux_preserves_prior_usable_history(tmp_tracker, monkeypatch):
    releases, _ = multi_setup(tmp_tracker, monkeypatch, optional_present=True)
    tmp_tracker.run_once()
    previous = latest_manifest(tmp_tracker)["architectures"]["linux"]["comparison"]
    newer = copy.deepcopy(releases[-1])
    newer["tag_name"] = "v1.65.4"
    newer["assets"] = [asset for asset in newer["assets"] if not asset["name"].endswith(".deb")]
    releases.append(newer)
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    assert manifest["completeness"]["complete"]
    assert manifest["architectures"]["linux"]["comparison"]["status"] == "unavailable"
    assert manifest["last_usable_comparisons"]["linux"] == previous
    verify_repository(tmp_tracker.base_dir, require_artifacts=True)


@pytest.mark.parametrize("mutation", [
    "policy-overlap", "policy-omission", "primary-optional", "extraction-hash", "comparison-hash",
    "comparison-tree", "snapshot-file", "asset-verification", "missing-verification", "predecessor",
])
def test_v2_rejects_inconsistent_stage_hash_and_policy_claims(tmp_tracker, monkeypatch, mutation):
    multi_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    stage = manifest["architectures"]["mac-arm64"]
    if mutation == "policy-overlap":
        manifest["platform_policy"]["optional"].append("windows")
    elif mutation == "policy-omission":
        manifest["platform_policy"]["optional"].clear()
    elif mutation == "primary-optional":
        manifest["platform_policy"]["primary"] = "linux"
    elif mutation == "extraction-hash":
        stage["extraction"]["artifact"]["sha256"] = "0" * 64
    elif mutation == "comparison-hash":
        stage["comparison"]["status"] = "unchanged"
    elif mutation == "comparison-tree":
        stage["comparison"]["artifact"]["hash_algorithm"] = "sha256-tree-v1"
    elif mutation == "snapshot-file":
        manifest["snapshots"]["raw"]["artifact"]["hash_algorithm"] = "sha256"
    elif mutation == "asset-verification":
        stage["extraction"]["verification"]["sha256"] = "0" * 64
    elif mutation == "missing-verification":
        stage["extraction"]["verification"] = None
    else:
        manifest["predecessor"] = None
    with pytest.raises(ValueError):
        validate_manifest(manifest)


def test_v1_read_compatibility_preserves_original_bytes_and_semantics(tmp_tracker, monkeypatch):
    multi_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    legacy = latest_manifest(tmp_tracker)
    legacy["schema_version"] = 1
    legacy.pop("platform_policy")
    legacy.pop("predecessor")
    for name, stages in legacy["architectures"].items():
        stages["extraction"].pop("artifact")
        stages["extraction"].pop("verification")
    legacy["completeness"] = {
        "complete": False,
        "required_stages": sorted(
            [f"architectures.{name}.{stage}" for name in legacy["architectures"]
             for stage in ("extraction", "comparison")] + ["snapshots.raw", "snapshots.beautified"]),
    }
    reference = publish_manifest(tmp_tracker.base_dir, legacy)
    original = canonical_bytes(legacy)
    assert load_manifest(tmp_tracker.base_dir, reference)["completeness"]["complete"] is False
    tmp_tracker.tracked_releases["releases"][-1].update(capture=reference, capture_complete=False)
    tmp_tracker.run_once()
    assert latest_manifest(tmp_tracker)["schema_version"] == 2
    assert latest_manifest(tmp_tracker)["completeness"]["complete"]
    assert (tmp_tracker.base_dir / reference["path"]).read_bytes() == original
    verify_repository(tmp_tracker.base_dir)


def test_observed_captured_and_adopted_are_separate(tmp_tracker, monkeypatch):
    releases, _ = multi_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    status = json.loads((tmp_tracker.base_dir / "capture-status.json").read_text())
    assert status["latest_observed"]["version"] == "v1.65.3"
    assert status["latest_captured"]["version"] == "v1.65.3"
    assert status["latest_adopted"] == {"status": "external", "version": None}
    newer = copy.deepcopy(releases[-1])
    newer["tag_name"] = "v1.65.4"
    newer["assets"] = []
    releases.append(newer)
    tmp_tracker.run_once()
    status = json.loads((tmp_tracker.base_dir / "capture-status.json").read_text())
    assert status["latest_observed"]["version"] == "v1.65.4"
    assert status["latest_captured"]["version"] == "v1.65.3"
    assert status["latest_attempt"]["complete"] is False
    assert status["latest_adopted"]["version"] is None
    assert status["compatibility"] == "unverified"
    verify_repository(tmp_tracker.base_dir)


def test_capture_bounds_ignore_untracked_history_and_prereleases(tmp_tracker, monkeypatch):
    calls = capture_setup(tmp_tracker, monkeypatch)
    releases = [release(f"v1.0.{number}") for number in range(10)]
    releases += [dict(release("v9.0.0"), prerelease=True), dict(release("v8.0.0"), draft=True),
                 release("v7.0.0-rc.1")]
    monkeypatch.setattr(tmp_tracker, "fetch_releases", lambda: list(reversed(releases)))
    tmp_tracker.tracked_releases["releases"] = []
    tmp_tracker.run_once()
    assert calls == ["v1.0.8", "v1.0.9"]
    assert [record["tag"] for record in tmp_tracker.tracked_releases["releases"]] == ["v1.0.9"]
    chain = json.loads((tmp_tracker.base_dir / "diff_chain.json").read_text())
    assert [item["version"] for item in chain["versions"]] == ["v1.0.8", "v1.0.9"]


def test_upstream_rollback_observed_but_never_captured_backwards(tmp_tracker, monkeypatch):
    releases, calls = multi_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    snapshot = (tmp_tracker.frontend_snapshot_dir / "version.json").read_bytes()
    releases.pop()
    calls.clear()
    assert tmp_tracker.run_once() == []
    assert calls == []
    status = json.loads((tmp_tracker.base_dir / "capture-status.json").read_text())
    assert status["latest_observed"]["version"] == "v1.65.2"
    assert status["latest_captured"]["version"] == "v1.65.3"
    assert snapshot == (tmp_tracker.frontend_snapshot_dir / "version.json").read_bytes()


def test_exact_baseline_has_no_predecessor_traversal_or_alias_changes(tmp_tracker, monkeypatch):
    calls = capture_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    before = (tmp_tracker.frontend_snapshot_dir / "version.json").read_bytes()
    before_status = (tmp_tracker.base_dir / "capture-status.json").read_bytes()
    tmp_tracker.capture_version = "v0.50.2"
    monkeypatch.setattr(tmp_tracker, "fetch_releases", lambda: [release("v0.50.2")])
    calls.clear()
    results = tmp_tracker.run_once()
    manifest = load_manifest(tmp_tracker.base_dir, results[-1]["capture"])
    assert calls == ["v0.50.2"]
    assert manifest["upstream"]["version"] == "v0.50.2"
    assert manifest["architectures"]["mac-arm64"]["extraction"]["artifact"]
    assert manifest["predecessor"] is None
    assert not manifest["completeness"]["complete"]
    assert before == (tmp_tracker.frontend_snapshot_dir / "version.json").read_bytes()
    assert before_status == (tmp_tracker.base_dir / "capture-status.json").read_bytes()


def test_metadata_discovery_is_bounded_and_latest_endpoint_is_authoritative(tmp_tracker, monkeypatch):
    calls = []
    tmp_tracker.config["release_selection"] = {"max_metadata_pages": 2}

    def request(url, headers, params=None):
        calls.append((url, params))
        if url.endswith("/latest"):
            return MagicMock(json=lambda: release("v1.65.3"))
        page = [release("v1.65.2")] + [dict(release("v9.0.0"), prerelease=True)] * 99
        return MagicMock(json=lambda: page)

    monkeypatch.setattr(tmp_tracker, "_request_with_rate_limit", request)
    releases = tmp_tracker.fetch_releases()
    assert [item["tag_name"] for item in releases] == ["v1.65.2", "v1.65.3"]
    assert len(calls) == 3
    assert [params["page"] for _, params in calls[1:]] == [1, 2]


def test_exact_pair_needs_only_two_metadata_requests(tmp_tracker, monkeypatch):
    tmp_tracker.predecessor_tag = "v1.65.2"
    urls = []

    def request(url, headers, params=None):
        urls.append(url)
        tag = "v1.65.3" if url.endswith("/latest") else "v1.65.2"
        return MagicMock(json=lambda: release(tag))

    monkeypatch.setattr(tmp_tracker, "_request_with_rate_limit", request)
    assert len(tmp_tracker.fetch_releases()) == 2
    assert urls[0].endswith("/latest")
    assert urls[1].endswith("/tags/v1.65.2")


def test_expected_latest_guard_fails_before_predecessor_or_download(tmp_tracker, monkeypatch):
    tmp_tracker.expected_latest = "v1.65.3"
    tmp_tracker.predecessor_tag = "v1.65.2"
    request = MagicMock(return_value=MagicMock(json=lambda: release("v1.65.4")))
    monkeypatch.setattr(tmp_tracker, "_request_with_rate_limit", request)
    with pytest.raises(ValueError, match="Latest release changed"):
        tmp_tracker.fetch_releases()
    assert request.call_count == 1


@pytest.mark.parametrize("failure", [None, "windows"])
def test_latest_cli_exit_matches_required_readiness(tmp_tracker, monkeypatch, failure):
    import tracker
    multi_setup(tmp_tracker, monkeypatch, failure=failure)
    monkeypatch.setattr(tracker, "ReleaseTracker", lambda config_path: tmp_tracker)
    monkeypatch.setattr("sys.argv", ["tracker.py", "--once", "--latest-only"])
    if failure:
        with pytest.raises(SystemExit, match="not ready"):
            tracker.main()
    else:
        tracker.main()
    verify_repository(tmp_tracker.base_dir)


def test_isolated_baseline_cli_accepts_only_successful_requested_inputs(tmp_tracker, monkeypatch):
    import tracker
    multi_setup(tmp_tracker, monkeypatch)
    monkeypatch.setattr(tracker, "ReleaseTracker", lambda config_path: tmp_tracker)
    monkeypatch.setattr("sys.argv", ["tracker.py", "--once", "--capture-version", "v1.65.2",
                                   "--architectures", "mac-arm64"])
    tracker.main()
    references = json.loads((tmp_tracker.base_dir / "isolated-capture-index.json").read_text())["captures"]["v1.65.2"]
    manifest = load_manifest(tmp_tracker.base_dir, references[-1])
    assert not manifest["completeness"]["complete"]
    assert manifest["architectures"]["mac-arm64"]["extraction"]["status"] == "available"
    assert not tmp_tracker.frontend_snapshot_dir.exists()
    assert not (tmp_tracker.base_dir / "capture-status.json").exists()


@pytest.mark.parametrize("predecessor", [None, "v1.65.2"])
def test_isolated_subset_preserves_richer_default_capture_and_global_policy(tmp_tracker, monkeypatch, predecessor):
    import tracker

    _, calls = multi_setup(tmp_tracker, monkeypatch, optional_present=True)
    (tmp_tracker.base_dir / "README.md").write_text("# Synthetic tracker\n")
    tmp_tracker.run_once()
    before_policy = copy.deepcopy(tmp_tracker.config)
    before_records = copy.deepcopy(tmp_tracker.tracked_releases)
    default_reference = before_records["releases"][-1]["capture"]
    default_manifest = load_manifest(tmp_tracker.base_dir, default_reference)
    assert default_manifest["completeness"]["complete"]
    assert default_manifest["predecessor"]
    assert default_manifest["last_usable_comparisons"]["windows"]
    shared_paths = [
        tmp_tracker.base_dir / name for name in
        ("capture-index.json", "capture-status.json", "tracked_releases.json", "README.md", "INDEX.md", "diff_chain.json")
    ]
    for directory in (tmp_tracker.releases_dir, tmp_tracker.diffs_dir, tmp_tracker.frontend_snapshot_dir,
                      tmp_tracker.frontend_beautified_dir, tmp_tracker.base_dir / "manifests"):
        shared_paths.extend(path for path in directory.rglob("*") if path.is_file())
    before_bytes = {path: path.read_bytes() for path in shared_paths}
    calls.clear()
    monkeypatch.setattr(tracker, "ReleaseTracker", lambda config_path: tmp_tracker)
    argv = ["tracker.py", "--once", "--capture-version", "v1.65.3", "--architectures", "mac-arm64"]
    if predecessor:
        argv += ["--predecessor", predecessor]
    monkeypatch.setattr("sys.argv", argv)
    if predecessor:
        with pytest.raises(SystemExit, match="not ready"):
            tracker.main()  # Isolated comparison inputs still do not claim current snapshots.
    else:
        tracker.main()
    assert calls == (["v1.65.2", "v1.65.3"] if predecessor else ["v1.65.3"])
    assert tmp_tracker.config == before_policy
    assert tmp_tracker.architectures == before_policy["architectures"]
    assert tmp_tracker.tracked_releases == before_records
    assert all(path.read_bytes() == data for path, data in before_bytes.items())
    assert load_manifest(tmp_tracker.base_dir, default_reference) == default_manifest
    chain = json.loads((tmp_tracker.base_dir / "diff_chain.json").read_text())
    assert chain["diff_files"]["windows"] == "app_code_windows.diff"
    references = json.loads((tmp_tracker.base_dir / "isolated-capture-index.json").read_text())["captures"]["v1.65.3"]
    isolated = load_manifest(tmp_tracker.base_dir, references[-1])
    assert set(isolated["architectures"]) == {"mac-arm64"}
    assert not isolated["completeness"]["complete"]
    assert isolated["architectures"]["mac-arm64"]["extraction"]["artifact"]
    assert (tmp_tracker.base_dir / "isolated-capture-work/releases/v1.65.3/mac-arm64_code").is_dir()
    if predecessor:
        assert (tmp_tracker.base_dir / "isolated-capture-work/diffs/v1.65.2_to_v1.65.3/app_code.diff").is_file()
    verify_repository(tmp_tracker.base_dir, require_artifacts=True)


def test_isolated_references_append_without_promoting_or_rewriting_default(tmp_tracker, monkeypatch):
    capture_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    default_index = (tmp_tracker.base_dir / "capture-index.json").read_bytes()
    manifest = latest_manifest(tmp_tracker)
    reference = publish_manifest(tmp_tracker.base_dir, manifest, isolated=True)
    original = (tmp_tracker.base_dir / reference["path"]).read_bytes()
    assert publish_manifest(tmp_tracker.base_dir, manifest, isolated=True) == reference
    second = copy.deepcopy(manifest)
    second["producer"]["version"] = "synthetic-isolated-retry"
    second_reference = publish_manifest(tmp_tracker.base_dir, second, isolated=True)
    index = json.loads((tmp_tracker.base_dir / "isolated-capture-index.json").read_text())
    assert index == {"schema_version": 1, "captures": {"v1.0.1": [reference, second_reference]}}
    assert (tmp_tracker.base_dir / "capture-index.json").read_bytes() == default_index
    assert (tmp_tracker.base_dir / reference["path"]).read_bytes() == original
    verify_repository(tmp_tracker.base_dir)
    index["captures"]["v1.0.1"].append(reference)
    (tmp_tracker.base_dir / "isolated-capture-index.json").write_text(json.dumps(index))
    with pytest.raises(ValueError, match="Duplicate isolated"):
        verify_repository(tmp_tracker.base_dir)


@pytest.mark.parametrize("failure", ["symlink", "unreadable", "identity-write", "artifact-write", "cached-symlink"])
def test_optional_integrity_and_publication_failures_stay_platform_local(tmp_tracker, monkeypatch, failure):
    import tracker

    real_download = tracker.ReleaseTracker.download_and_extract_all
    releases, _ = multi_setup(tmp_tracker, monkeypatch, optional_present=True)
    monkeypatch.setattr(type(tmp_tracker), "download_and_extract_all", real_download)
    for item in releases:
        for asset in item["assets"]:
            asset["browser_download_url"] = "https://example.invalid/synthetic"
    response = MagicMock()
    response.iter_content.return_value = [b"data"]
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: response)

    def extract(binary, version_dir, arch):
        directory = version_dir / f"{arch}_code"
        (directory / "dist-electron").mkdir(parents=True)
        (directory / "dist").mkdir()
        (directory / "dist-electron/main.js").write_text("// synthetic\n" * 120 + version_dir.name + "\n")
        (directory / "dist/index.html").write_text("<html>synthetic</html>")
        (directory / "package.json").write_text('{"synthetic":true}')
        if failure == "symlink" and arch == "linux":
            (directory / "dist-electron/link.js").symlink_to("main.js")
        return directory

    for name in ("extract_mac_app", "extract_windows_exe", "extract_linux_deb"):
        monkeypatch.setattr(tmp_tracker, name, extract)
    real_tree_hash = tracker.tree_hash
    real_atomic_json = tracker.atomic_json
    real_seal = tracker.seal_artifact

    def hash_tree(path):
        if failure == "unreadable" and path.name == "linux_code":
            raise PermissionError("synthetic unreadable optional extraction")
        return real_tree_hash(path)

    def atomic(path, value):
        if failure == "identity-write" and path.name == "linux.extraction-identity.json":
            raise OSError("synthetic optional identity write failure")
        return real_atomic_json(path, value)

    def seal(root, path):
        if failure == "artifact-write" and path.name == "linux_code":
            raise OSError("synthetic optional evidence publication failure")
        return real_seal(root, path)

    monkeypatch.setattr(tracker, "tree_hash", hash_tree)
    monkeypatch.setattr(tracker, "atomic_json", atomic)
    monkeypatch.setattr(tracker, "seal_artifact", seal)
    tmp_tracker.run_once()
    if failure == "cached-symlink":
        cached = tmp_tracker.releases_dir / "v1.65.3/linux_code/dist-electron"
        (cached / "link.js").symlink_to("main.js")
        tmp_tracker.force_capture = True
        tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    assert manifest["completeness"]["complete"]
    assert manifest["architectures"]["linux"]["extraction"]["status"] == "failed"
    assert manifest["architectures"]["linux"]["extraction"]["reason"] == "extraction_integrity_failed"
    for name in ("mac-arm64", "mac-x64", "windows"):
        assert manifest["architectures"][name]["extraction"]["status"] == "available"
        assert manifest["architectures"][name]["comparison"]["status"] == "changed"
    assert not (tmp_tracker.releases_dir / "v1.65.3/linux.extraction-identity.json").exists()
    assert not (tmp_tracker.releases_dir / "v1.65.3/linux_code").exists()
    verify_repository(tmp_tracker.base_dir, require_artifacts=True)


def test_bounded_window_without_predecessor_fails_explicitly(tmp_tracker, monkeypatch):
    def request(url, headers, params=None):
        return MagicMock(json=lambda: release("v1.65.3") if url.endswith("/latest") else [release("v9.0.0")] * 100)
    monkeypatch.setattr(tmp_tracker, "_request_with_rate_limit", request)
    with pytest.raises(ValueError, match="bounded metadata window"):
        tmp_tracker.fetch_releases()


@pytest.mark.parametrize("metadata", [
    {"size": 5}, {"digest": "sha256:" + "0" * 64}, {"digest": "sha512:" + "0" * 128},
])
def test_failed_official_checks_never_reach_extraction(tmp_tracker, monkeypatch, metadata):
    item = release("v1.0.1")
    item["assets"][0].update(metadata, browser_download_url="https://example.invalid/synthetic")
    response = MagicMock()
    response.iter_content.return_value = [b"data"]
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: response)
    extract = MagicMock()
    monkeypatch.setattr(tmp_tracker, "extract_mac_app", extract)
    result = tmp_tracker.download_and_extract_all(item)["mac-arm64"]
    assert result["status"] == "failed"
    assert result["reason"] == "download_failed"
    extract.assert_not_called()
    assert not list((tmp_tracker.releases_dir / "v1.0.1").glob("*.zip*"))


def test_size_and_digest_are_both_checked_and_unknowns_are_explicit(tmp_path):
    path = tmp_path / "synthetic.bin"
    path.write_bytes(b"data")
    with pytest.raises(ValueError, match="size mismatch"):
        verify_asset(path, {"name": path.name, "size": 5, "digest": "sha256:" + sha256(b"data")})
    unknown = verify_asset(path, {"name": path.name})
    assert unknown["sha256"] == sha256(b"data")
    assert not unknown["size_verified"] and not unknown["digest_verified"]


def test_local_extraction_tampering_invalidates_cache(tmp_tracker, monkeypatch):
    item = release("v1.0.1")
    item["assets"][0]["browser_download_url"] = "https://example.invalid/synthetic"
    response = MagicMock()
    response.iter_content.return_value = [b"data"]
    network = MagicMock(return_value=response)
    monkeypatch.setattr(requests, "get", network)
    monkeypatch.setattr(tmp_tracker, "extract_mac_app", lambda *args: code(tmp_tracker, "v1.0.1"))
    assert tmp_tracker.download_and_extract_all(item)["mac-arm64"]["status"] == "available"
    (tmp_tracker.releases_dir / "v1.0.1" / "mac-arm64_code" / "dist-electron" / "main.js").write_text("tampered" * 300)
    assert tmp_tracker.download_and_extract_all(item)["mac-arm64"]["status"] == "available"
    assert network.call_count == 2


def test_artifact_verification_detects_changed_extracted_bytes(tmp_tracker, monkeypatch):
    capture_setup(tmp_tracker, monkeypatch)
    tmp_tracker.run_once()
    manifest = latest_manifest(tmp_tracker)
    artifact = manifest["architectures"]["mac-arm64"]["extraction"]["artifact"]
    path = tmp_tracker.base_dir / artifact["path"] / "dist-electron" / "main.js"
    path.write_text("corrupt")
    with pytest.raises(ValueError, match="integrity"):
        verify_artifacts(tmp_tracker.base_dir, manifest)


def test_toolchain_commands_are_local_pinned_and_do_not_run_application(tmp_path):
    for name, (package, version) in TOOLS.items():
        directory = tmp_path / "node_modules" / package
        directory.mkdir(parents=True)
        binary = "asar" if name == "asar" else "js-beautify"
        (directory / "package.json").write_text(json.dumps({"version": version, "bin": {binary: "bin/tool.js"}}))
        assert tool_command(name, tmp_path) == ["node", str(directory / "bin/tool.js")]
        (directory / "package.json").write_text(json.dumps({"version": "0.0.0", "bin": {binary: "bin/tool.js"}}))
        with pytest.raises(ValueError, match="npm ci"):
            tool_command(name, tmp_path)


def test_producer_records_lockfile_and_exact_tool_versions():
    root = Path(__file__).parent
    producer = producer_info(root, json.loads((root / "config.json").read_text()))
    assert producer["source_sha256"]["package-lock.json"] == sha256((root / "package-lock.json").read_bytes())
    assert "@electron/asar@" + TOOLS["asar"][1] in producer["tools"]["extractor"]
    assert "js-beautify@" + TOOLS["beautifier"][1] in producer["tools"]["beautifier"]


def test_stable_selection_and_default_required_policy():
    assert not is_stable(dict(release("v2.0.0"), prerelease=True))
    assert select_latest([release("v1.9.0"), release("v1.10.0")])["tag_name"] == "v1.10.0"
    assert select_predecessor([release("v1.9.0"), release("v1.10.0")], "v1.10.0")["tag_name"] == "v1.9.0"
    policy = platform_policy([{"name": "mac-arm64", "pattern": "app.zip"}], "mac-arm64")
    assert policy["required"] == ["mac-arm64"]
