"""Tests for the frontend snapshot feature.

Tests cover:
- Config loading with new frontend settings
- update_frontend_snapshot: copying dist/ to current_frontend/, version.json creation
- _beautify_directory: file copying, beautification fallback
- process_release integration: frontend snapshot called after extraction
- Regression: existing retain_directories and diff behavior unchanged
"""

import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# Import the tracker
import sys
sys.path.insert(0, str(Path(__file__).parent))
from tracker import ReleaseTracker, parse_version


@pytest.fixture
def tmp_tracker(tmp_path):
    """Create a ReleaseTracker with a temporary directory structure."""
    config = {
        "repository": "test/repo",
        "github_api_base": "https://api.github.com",
        "poll_interval_minutes": 60,
        "releases_dir": "releases",
        "diffs_dir": "diffs",
        "tracked_releases_file": "tracked_releases.json",
        "architectures": [
            {"name": "mac-arm64", "pattern": "BGTracker-mac-arm64.zip", "type": "mac-zip"},
        ],
        "primary_architecture": "mac-arm64",
        "retain_directories": ["dist-electron", "dist"],
        "diff_include_directories": ["dist-electron"],
        "frontend_source_dir": "dist",
        "frontend_snapshot_dir": "current_frontend",
        "frontend_beautified_dir": "current_frontend_beautified",
        "cleanup": {
            "delete_binary_after_extraction": True,
            "delete_extracted_bundle_after_extraction": True,
        },
    }

    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config))

    # Create tracked_releases.json
    tracked = {"releases": [], "last_check": None}
    (tmp_path / "tracked_releases.json").write_text(json.dumps(tracked))

    # Patch base_dir so tracker uses tmp_path
    with patch.object(ReleaseTracker, "__init__", lambda self, *a, **kw: None):
        tracker = ReleaseTracker.__new__(ReleaseTracker)

    tracker.base_dir = tmp_path
    tracker.config = config
    tracker.releases_dir = tmp_path / "releases"
    tracker.diffs_dir = tmp_path / "diffs"
    tracker.tracked_file = tmp_path / "tracked_releases.json"
    tracker.tracked_releases = tracked
    tracker.cleanup_config = config["cleanup"]
    tracker.delete_binary = True
    tracker.delete_extracted_bundle = True
    tracker.retain_directories = config["retain_directories"]
    tracker.diff_include_directories = config["diff_include_directories"]
    tracker.frontend_source_dir = config["frontend_source_dir"]
    tracker.frontend_snapshot_dir = tmp_path / config["frontend_snapshot_dir"]
    tracker.frontend_beautified_dir = tmp_path / config["frontend_beautified_dir"]
    tracker.architectures = config["architectures"]
    tracker.primary_arch = config["primary_architecture"]
    tracker.releases_dir.mkdir(exist_ok=True)
    tracker.diffs_dir.mkdir(exist_ok=True)

    return tracker


@pytest.fixture
def mock_code_dir(tmp_tracker):
    """Create a mock extracted code directory with dist/ and dist-electron/."""
    version_dir = tmp_tracker.releases_dir / "v1.42.0" / "mac-arm64_code"
    version_dir.mkdir(parents=True)

    # Create dist/ with frontend files
    dist_dir = version_dir / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<!DOCTYPE html><html><body><script src='assets/index-abc123.js'></script></body></html>")
    (assets_dir / "index-abc123.js").write_text("function hw(e,t){for(var s=0;s<t.length;s++){const r=t[s]}}(function(){console.log('minified')})();")
    (assets_dir / "index-abc123.css").write_text("body{margin:0;padding:0}.app{display:flex;flex-direction:column}")
    (assets_dir / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 100)

    # Create dist-electron/ with backend files
    de_dir = version_dir / "dist-electron"
    de_dir.mkdir(parents=True)
    (de_dir / "main.js").write_text("const electron = require('electron');\nmodule.exports = {};")

    # Create package.json
    (version_dir / "package.json").write_text('{"name": "bgtracker", "version": "1.42.0"}')

    return version_dir


# ── Config loading tests ──────────────────────────────────────────────


class TestConfigLoading:
    def test_retain_directories_includes_dist(self, tmp_tracker):
        assert "dist" in tmp_tracker.retain_directories
        assert "dist-electron" in tmp_tracker.retain_directories

    def test_diff_include_directories_excludes_dist(self, tmp_tracker):
        """dist/ should NOT be in diff_include_directories — no minified diffs."""
        assert "dist" not in tmp_tracker.diff_include_directories
        assert "dist-electron" in tmp_tracker.diff_include_directories

    def test_frontend_config_defaults(self, tmp_tracker):
        assert tmp_tracker.frontend_source_dir == "dist"
        assert tmp_tracker.frontend_snapshot_dir.name == "current_frontend"
        assert tmp_tracker.frontend_beautified_dir.name == "current_frontend_beautified"


# ── update_frontend_snapshot tests ────────────────────────────────────


class TestUpdateFrontendSnapshot:
    def test_copies_dist_to_current_frontend(self, tmp_tracker, mock_code_dir):
        result = tmp_tracker.update_frontend_snapshot("v1.42.0", mock_code_dir)

        assert result is True
        assert tmp_tracker.frontend_snapshot_dir.exists()
        assert (tmp_tracker.frontend_snapshot_dir / "index.html").exists()
        assert (tmp_tracker.frontend_snapshot_dir / "assets" / "index-abc123.js").exists()
        assert (tmp_tracker.frontend_snapshot_dir / "assets" / "index-abc123.css").exists()
        assert (tmp_tracker.frontend_snapshot_dir / "assets" / "logo.png").exists()

    def test_writes_version_json(self, tmp_tracker, mock_code_dir):
        tmp_tracker.update_frontend_snapshot("v1.42.0", mock_code_dir)

        version_file = tmp_tracker.frontend_snapshot_dir / "version.json"
        assert version_file.exists()
        data = json.loads(version_file.read_text())
        assert data["version"] == "v1.42.0"
        assert data["source_architecture"] == "mac-arm64"
        assert data["source_dir"] == "dist"
        assert "updated_at" not in data  # Stable metadata permits deterministic hashes.

    def test_overwrites_previous_snapshot(self, tmp_tracker, mock_code_dir):
        """Running twice should overwrite, not accumulate."""
        tmp_tracker.update_frontend_snapshot("v1.42.0", mock_code_dir)
        old_html = (tmp_tracker.frontend_snapshot_dir / "index.html").read_text()

        # Modify the source
        (mock_code_dir / "dist" / "index.html").write_text("<html>v2</html>")
        tmp_tracker.update_frontend_snapshot("v1.43.0", mock_code_dir)

        new_html = (tmp_tracker.frontend_snapshot_dir / "index.html").read_text()
        assert new_html == "<html>v2</html>"
        assert new_html != old_html

        # version.json should reflect the new version
        data = json.loads((tmp_tracker.frontend_snapshot_dir / "version.json").read_text())
        assert data["version"] == "v1.43.0"

    def test_returns_false_when_dist_missing(self, tmp_tracker, mock_code_dir):
        """If dist/ doesn't exist, should return False and not create anything."""
        shutil.rmtree(mock_code_dir / "dist")
        result = tmp_tracker.update_frontend_snapshot("v1.42.0", mock_code_dir)

        assert result is False
        assert not tmp_tracker.frontend_snapshot_dir.exists()

    def test_returns_false_when_dist_empty(self, tmp_tracker, mock_code_dir):
        """If dist/ is empty, should return False."""
        shutil.rmtree(mock_code_dir / "dist")
        (mock_code_dir / "dist").mkdir()
        result = tmp_tracker.update_frontend_snapshot("v1.42.0", mock_code_dir)

        assert result is False
        assert not tmp_tracker.frontend_snapshot_dir.exists()

    def test_returns_false_when_dist_is_file(self, tmp_tracker, mock_code_dir):
        """If dist is a file instead of directory, should return False gracefully."""
        shutil.rmtree(mock_code_dir / "dist")
        (mock_code_dir / "dist").write_text("not a directory")
        result = tmp_tracker.update_frontend_snapshot("v1.42.0", mock_code_dir)

        assert result is False
        assert not tmp_tracker.frontend_snapshot_dir.exists()

    def test_preserves_old_snapshot_on_copy_failure(self, tmp_tracker, mock_code_dir):
        """If copytree fails, the previous snapshot should remain intact."""
        # Create an initial snapshot
        tmp_tracker.update_frontend_snapshot("v1.42.0", mock_code_dir)
        assert tmp_tracker.frontend_snapshot_dir.exists()
        old_version = json.loads((tmp_tracker.frontend_snapshot_dir / "version.json").read_text())["version"]

        # Make copytree fail by patching it
        with patch("shutil.copytree", side_effect=OSError("disk full")):
            result = tmp_tracker.update_frontend_snapshot("v1.43.0", mock_code_dir)

        assert result is False
        # Old snapshot should still be there
        assert tmp_tracker.frontend_snapshot_dir.exists()
        current_version = json.loads((tmp_tracker.frontend_snapshot_dir / "version.json").read_text())["version"]
        assert current_version == old_version

    def test_generates_beautified_directory(self, tmp_tracker, mock_code_dir):
        """Should create the beautified directory even if beautification falls back to raw copy."""
        with patch.object(tmp_tracker, "_beautify_directory", return_value=True) as mock_beautify:
            tmp_tracker.update_frontend_snapshot("v1.42.0", mock_code_dir)
            mock_beautify.assert_called_once()
            # First arg should be the snapshot dir, second is a .tmp dir (atomic write)
            call_args = mock_beautify.call_args[0]
            assert call_args[0].name == tmp_tracker.frontend_snapshot_dir.name + ".tmp"
            assert str(call_args[1]).endswith(".tmp")

    def test_does_not_affect_dist_electron(self, tmp_tracker, mock_code_dir):
        """dist-electron/ should be untouched by the frontend snapshot."""
        tmp_tracker.update_frontend_snapshot("v1.42.0", mock_code_dir)

        # dist-electron should still exist in the code_dir
        assert (mock_code_dir / "dist-electron" / "main.js").exists()
        # current_frontend should NOT contain dist-electron files
        assert not (tmp_tracker.frontend_snapshot_dir / "main.js").exists()


# ── _beautify_directory tests ─────────────────────────────────────────


class TestBeautifyDirectory:
    def test_copies_non_beautifiable_files_verbatim(self, tmp_tracker, tmp_path):
        """Non-JS/CSS/HTML files should be copied as-is."""
        src = tmp_path / "src_dir"
        dest = tmp_path / "dest_dir"
        src.mkdir()
        (src / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 50)
        (src / "data.json").write_text('{"key": "value"}')

        tmp_tracker._beautify_directory(src, dest)

        assert (dest / "logo.png").read_bytes() == (src / "logo.png").read_bytes()
        assert (dest / "data.json").read_text() == (src / "data.json").read_text()

    def test_preserves_directory_structure(self, tmp_tracker, tmp_path):
        """Subdirectory structure should be mirrored."""
        src = tmp_path / "src_dir"
        dest = tmp_path / "dest_dir"
        (src / "assets" / "sub").mkdir(parents=True)
        (src / "assets" / "sub" / "file.txt").write_text("hello")

        tmp_tracker._beautify_directory(src, dest)

        assert (dest / "assets" / "sub" / "file.txt").read_text() == "hello"

    def test_falls_back_to_copy_when_npx_unavailable(self, tmp_tracker, tmp_path):
        """If npx is not available, JS files should be copied verbatim."""
        src = tmp_path / "src_dir"
        dest = tmp_path / "dest_dir"
        src.mkdir()
        js_content = "function a(){return 1}"
        (src / "app.js").write_text(js_content)

        with patch("subprocess.run", side_effect=FileNotFoundError("npx not found")):
            result = tmp_tracker._beautify_directory(src, dest)

        assert result is False
        assert (dest / "app.js").read_text() == js_content

    def test_falls_back_on_beautify_failure(self, tmp_tracker, tmp_path):
        """If js-beautify fails for a file, it should still be copied verbatim."""
        src = tmp_path / "src_dir"
        dest = tmp_path / "dest_dir"
        src.mkdir()
        js_content = "var x=1;"
        (src / "app.js").write_text(js_content)

        # First call (npx --version) succeeds, second call (js-beautify) fails
        def mock_run(cmd, **kwargs):
            if cmd == ["npx", "--version"]:
                return MagicMock(returncode=0)
            return MagicMock(returncode=1, stderr="error")

        with patch("subprocess.run", side_effect=mock_run):
            result = tmp_tracker._beautify_directory(src, dest)

        assert result is False  # Raw fallback is not successful beautification.
        assert (dest / "app.js").read_text() == js_content  # fell back to copy

    def test_falls_back_when_npx_returns_nonzero(self, tmp_tracker, tmp_path):
        """If npx --version exits non-zero, should treat as unavailable."""
        src = tmp_path / "src_dir"
        dest = tmp_path / "dest_dir"
        src.mkdir()
        js_content = "function b(){return 2}"
        (src / "app.js").write_text(js_content)

        def mock_run(cmd, **kwargs):
            return MagicMock(returncode=1)  # npx --version fails

        with patch("subprocess.run", side_effect=mock_run):
            result = tmp_tracker._beautify_directory(src, dest)

        assert result is False
        assert (dest / "app.js").read_text() == js_content  # fell back to copy

    def test_returns_true_when_no_beautifiable_files(self, tmp_tracker, tmp_path):
        """If there are no JS/CSS/HTML files, should return True (npx never checked)."""
        src = tmp_path / "src_dir"
        dest = tmp_path / "dest_dir"
        src.mkdir()
        (src / "image.png").write_bytes(b"\x00" * 10)

        result = tmp_tracker._beautify_directory(src, dest)
        assert result is True


# ── filter_extracted_code regression test ─────────────────────────────


class TestFilterExtractedCode:
    def test_retains_dist_and_dist_electron(self, tmp_tracker, tmp_path):
        """Both dist/ and dist-electron/ should survive filtering."""
        code_dir = tmp_path / "code"
        code_dir.mkdir()
        (code_dir / "dist-electron").mkdir()
        (code_dir / "dist-electron" / "main.js").write_text("x")
        (code_dir / "dist").mkdir()
        (code_dir / "dist" / "index.html").write_text("y")
        (code_dir / "package.json").write_text("{}")
        (code_dir / "node_modules").mkdir()
        (code_dir / "node_modules" / "dep.js").write_text("z")

        tmp_tracker.filter_extracted_code(code_dir)

        assert (code_dir / "dist-electron" / "main.js").exists()
        assert (code_dir / "dist" / "index.html").exists()
        assert (code_dir / "package.json").exists()
        assert not (code_dir / "node_modules").exists()

    def test_retains_only_dist_electron_when_dist_not_in_config(self, tmp_tracker, tmp_path):
        """If retain_directories only has dist-electron, dist/ should be deleted."""
        tmp_tracker.retain_directories = ["dist-electron"]

        code_dir = tmp_path / "code"
        code_dir.mkdir()
        (code_dir / "dist-electron").mkdir()
        (code_dir / "dist-electron" / "main.js").write_text("x")
        (code_dir / "dist").mkdir()
        (code_dir / "dist" / "index.html").write_text("y")
        (code_dir / "package.json").write_text("{}")

        tmp_tracker.filter_extracted_code(code_dir)

        assert (code_dir / "dist-electron" / "main.js").exists()
        assert not (code_dir / "dist").exists()
        assert (code_dir / "package.json").exists()


# ── diff_include_directories regression test ──────────────────────────


class TestDiffIncludeDirectories:
    def test_diff_only_includes_dist_electron(self, tmp_tracker):
        """Diffs should only be generated for dist-electron, not dist."""
        assert tmp_tracker.diff_include_directories == ["dist-electron"]


# ── process_release integration test ──────────────────────────────────


class TestProcessReleaseIntegration:
    def test_calls_update_frontend_snapshot_on_successful_extraction(self, tmp_tracker):
        """process_release should call update_frontend_snapshot when primary arch extraction succeeds."""
        release = {
            "tag_name": "v1.42.0",
            "name": "1.42.0",
            "published_at": "2026-04-01T00:00:00Z",
            "html_url": "https://example.com",
            "body": "test",
            "assets": [],
        }

        mock_extract_results = {
            "mac-arm64": {
                "downloaded": True,
                "code_extracted": True,
                "cleaned_up": True,
            }
        }

        with patch.object(tmp_tracker, "download_and_extract_all", return_value=mock_extract_results), \
             patch.object(tmp_tracker, "update_frontend_snapshot") as mock_snapshot:
            tmp_tracker.process_release(release)

            mock_snapshot.assert_called_once_with(
                "v1.42.0",
                tmp_tracker.releases_dir / "v1.42.0" / "mac-arm64_code",
            )

    def test_skips_frontend_snapshot_on_failed_extraction(self, tmp_tracker):
        """process_release should NOT call update_frontend_snapshot when extraction fails."""
        release = {
            "tag_name": "v1.42.0",
            "name": "1.42.0",
            "published_at": "2026-04-01T00:00:00Z",
            "html_url": "https://example.com",
            "body": "test",
            "assets": [],
        }

        mock_extract_results = {
            "mac-arm64": {
                "downloaded": True,
                "code_extracted": False,
                "cleaned_up": False,
            }
        }

        with patch.object(tmp_tracker, "download_and_extract_all", return_value=mock_extract_results), \
             patch.object(tmp_tracker, "update_frontend_snapshot") as mock_snapshot:
            tmp_tracker.process_release(release)

            mock_snapshot.assert_not_called()


# ── parse_version regression test ─────────────────────────────────────


class TestParseVersionRegression:
    """Ensure semver sorting still works correctly."""

    def test_semver_ordering(self):
        versions = ["v1.5.0", "v1.9.3", "v1.10.0", "v1.20.1", "v1.41.1"]
        sorted_versions = sorted(versions, key=parse_version)
        assert sorted_versions == ["v1.5.0", "v1.9.3", "v1.10.0", "v1.20.1", "v1.41.1"]

    def test_invalid_tag_fallback(self):
        assert parse_version("invalid") == (0, 0, 0)


# ── run_once backfill test ────────────────────────────────────────────


class TestRunOnceBackfill:
    def test_backfills_frontend_snapshot_for_existing_releases(self, tmp_tracker, mock_code_dir):
        """If current_frontend/ doesn't exist but releases are tracked, run_once should backfill."""
        # Simulate an already-tracked release
        tmp_tracker.tracked_releases["releases"] = [
            {"tag": "v1.42.0", "published_at": "2026-04-01T00:00:00Z"}
        ]

        assert not tmp_tracker.frontend_snapshot_dir.exists()

        with patch.object(tmp_tracker, "fetch_releases", return_value=[]), \
             patch.object(tmp_tracker, "_save_tracked_releases"), \
             patch.object(tmp_tracker, "update_master_index"), \
             patch.object(tmp_tracker, "update_readme"), \
             patch.object(tmp_tracker, "update_diff_chain"), \
             patch.object(tmp_tracker, "update_frontend_snapshot") as mock_snapshot:
            tmp_tracker.run_once()

            mock_snapshot.assert_called_once_with("v1.42.0", tmp_tracker.releases_dir / "v1.42.0" / "mac-arm64_code")

    def test_skips_backfill_when_snapshot_exists(self, tmp_tracker, mock_code_dir):
        """If current_frontend/ already exists, run_once should not backfill."""
        tmp_tracker.tracked_releases["releases"] = [
            {"tag": "v1.42.0", "published_at": "2026-04-01T00:00:00Z"}
        ]

        # Pre-create the snapshot dir
        tmp_tracker.frontend_snapshot_dir.mkdir(parents=True)

        with patch.object(tmp_tracker, "fetch_releases", return_value=[]), \
             patch.object(tmp_tracker, "_save_tracked_releases"), \
             patch.object(tmp_tracker, "update_master_index"), \
             patch.object(tmp_tracker, "update_readme"), \
             patch.object(tmp_tracker, "update_diff_chain"), \
             patch.object(tmp_tracker, "update_frontend_snapshot") as mock_snapshot:
            tmp_tracker.run_once()

            mock_snapshot.assert_not_called()
