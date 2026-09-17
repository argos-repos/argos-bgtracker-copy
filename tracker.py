#!/usr/bin/env python3
"""
BGTracker Release Tracker

Polls the GitHub releases API and tracks diffs between versions.
Extracts Electron app bundles and generates code diffs.

Lean mode: Downloads all architectures, extracts code, then cleans up binaries.
"""

import json
import logging
import os
import re
import subprocess
import sys
import time
import zipfile
import shutil
from datetime import datetime
from pathlib import Path
from typing import Optional

import requests
from dateutil import parser as date_parser
from capture_manifest import (
    USABLE, DIFF_EXCLUDES, atomic_json, load_manifest, producer_info, publish_manifest,
    seal_artifact, sha256, canonical_bytes,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def parse_version(tag: str) -> tuple:
    """Parse a version tag into a comparable tuple for semver-aware sorting.
    
    Handles tags like 'v1.5.0', 'v1.10.0', 'v1.20.1' etc.
    Returns a tuple of integers for correct numeric comparison.
    """
    match = re.match(r"v?(\d+)\.(\d+)\.(\d+)", tag)
    if match:
        return (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    # Fallback: return tag itself so it doesn't crash, just sorts lexically
    return (0, 0, 0)


class ReleaseTracker:
    def __init__(self, config_path: str = "config.json"):
        self.base_dir = Path(__file__).parent.resolve()
        self.config = self._load_config(config_path)
        self.releases_dir = self.base_dir / self.config["releases_dir"]
        self.diffs_dir = self.base_dir / self.config["diffs_dir"]
        self.tracked_file = self.base_dir / self.config["tracked_releases_file"]
        self.tracked_releases = self._load_tracked_releases()
        
        # Cleanup settings
        self.cleanup_config = self.config.get("cleanup", {})
        self.delete_binary = self.cleanup_config.get("delete_binary_after_extraction", True)
        self.delete_extracted_bundle = self.cleanup_config.get("delete_extracted_bundle_after_extraction", True)
        
        # Directory filtering - only retain these directories from extracted code
        self.retain_directories = self.config.get("retain_directories", None)  # None = keep all
        self.diff_include_directories = self.config.get("diff_include_directories", None)  # None = diff all
        
        # Frontend snapshot settings
        self.frontend_source_dir = self.config.get("frontend_source_dir", "dist")
        self.frontend_snapshot_dir = self.base_dir / self.config.get("frontend_snapshot_dir", "current_frontend")
        self.frontend_beautified_dir = self.base_dir / self.config.get("frontend_beautified_dir", "current_frontend_beautified")

        # Architectures to process
        self.architectures = self.config.get("architectures", [])
        self.primary_arch = self.config.get("primary_architecture", "mac-arm64")
        
        # Create directories
        self.releases_dir.mkdir(exist_ok=True)
        self.diffs_dir.mkdir(exist_ok=True)

    @staticmethod
    def _code_dir_has_content(code_dir: Path) -> bool:
        """Check if an extracted code directory has meaningful content.
        
        Returns False for empty dirs or dirs with only trivially small files,
        which indicates a failed prior extraction.
        """
        if not code_dir.exists():
            return False
        files = list(code_dir.rglob("*"))
        real_files = [f for f in files if f.is_file()]
        if not real_files:
            return False
        total_size = sum(f.stat().st_size for f in real_files)
        # A valid extraction should have at least a few KB of JS code
        return total_size > 1024

    def _load_config(self, config_path: str) -> dict:
        config_file = self.base_dir / config_path
        with open(config_file) as f:
            return json.load(f)

    def _load_tracked_releases(self) -> dict:
        if self.tracked_file.exists():
            with open(self.tracked_file) as f:
                return json.load(f)
        return {"releases": [], "last_check": None}

    def _save_tracked_releases(self):
        atomic_json(self.tracked_file, self.tracked_releases)

    def fetch_releases(self) -> list:
        """Fetch all releases from GitHub API with rate-limit handling."""
        url = f"{self.config['github_api_base']}/repos/{self.config['repository']}/releases"
        headers = {"Accept": "application/vnd.github.v3+json"}
        
        # Use GitHub token if available (for higher rate limits)
        github_token = os.environ.get("GITHUB_TOKEN")
        if github_token:
            headers["Authorization"] = f"token {github_token}"
        
        all_releases = []
        page = 1
        
        while True:
            response = self._request_with_rate_limit(url, headers, params={"page": page, "per_page": 100})
            releases = response.json()
            
            if not releases:
                break
            
            all_releases.extend(releases)
            page += 1
        
        return all_releases

    def _request_with_rate_limit(self, url: str, headers: dict, params: dict = None, max_retries: int = 3) -> requests.Response:
        """Make a GET request with rate-limit detection and retry/backoff."""
        for attempt in range(max_retries):
            response = requests.get(url, headers=headers, params=params)
            
            # Log rate limit status
            remaining = response.headers.get("X-RateLimit-Remaining")
            limit = response.headers.get("X-RateLimit-Limit")
            if remaining and limit:
                logger.info(f"GitHub API rate limit: {remaining}/{limit} remaining")
            
            if response.status_code == 403 and "rate limit" in response.text.lower():
                reset_time = int(response.headers.get("X-RateLimit-Reset", 0))
                wait_seconds = max(reset_time - int(time.time()), 60)
                logger.warning(f"Rate limited. Waiting {wait_seconds}s until reset (attempt {attempt + 1}/{max_retries})")
                time.sleep(wait_seconds)
                continue
            
            if response.status_code == 429:
                retry_after = int(response.headers.get("Retry-After", 60))
                logger.warning(f"Too many requests. Waiting {retry_after}s (attempt {attempt + 1}/{max_retries})")
                time.sleep(retry_after)
                continue
            
            response.raise_for_status()
            return response
        
        raise requests.exceptions.HTTPError(f"Failed after {max_retries} retries due to rate limiting")

    def _check_7zip_available(self) -> bool:
        """Check if 7zip is available for Windows extraction."""
        for cmd in ["7z", "7za", "7zz"]:
            try:
                result = subprocess.run([cmd, "--help"], capture_output=True, timeout=10)
                if result.returncode == 0:
                    self._7zip_cmd = cmd
                    return True
            except (FileNotFoundError, subprocess.TimeoutExpired):
                continue
        return False

    def filter_extracted_code(self, code_dir: Path) -> bool:
        """Filter extracted code to only retain specified directories.
        
        If retain_directories is configured, delete everything except those directories.
        This significantly reduces storage by removing minified frontend bundles.
        """
        if not self.retain_directories or not code_dir.exists():
            return True
        
        logger.info(f"    Filtering to only retain: {', '.join(self.retain_directories)}")
        
        try:
            # Get list of all top-level items in the code directory
            items_to_delete = []
            for item in code_dir.iterdir():
                # Check if this item should be retained
                should_retain = False
                for retain_dir in self.retain_directories:
                    # Match directory name or file name
                    if item.name == retain_dir or item.name.startswith(retain_dir + "/"):
                        should_retain = True
                        break
                    # Also check if retain_dir is a file pattern
                    if retain_dir.endswith(item.suffix) if item.suffix else False:
                        should_retain = True
                        break
                
                # Always retain package.json for reference
                if item.name == "package.json":
                    should_retain = True
                
                if not should_retain:
                    items_to_delete.append(item)
            
            # Delete items not in retain list
            for item in items_to_delete:
                if item.is_dir():
                    shutil.rmtree(item)
                else:
                    item.unlink()
            
            if items_to_delete:
                logger.info(f"    Removed {len(items_to_delete)} items not in retain list")
            
            return True
        except Exception as e:
            logger.error(f"    Warning: Error filtering code directory: {e}")
            return False

    def extract_asar(self, asar_path: Path, output_dir: Path) -> bool:
        """Extract an asar archive using npx asar."""
        if output_dir.exists():
            logger.info(f"    Asar already extracted: {output_dir.name}")
            return True
        
        output_dir.mkdir(parents=True, exist_ok=True)
        
        try:
            logger.info(f"    Extracting asar: {asar_path.name}...")
            result = subprocess.run(
                ["npx", "--yes", "@electron/asar", "extract", str(asar_path), str(output_dir)],
                capture_output=True,
                text=True,
                timeout=300
            )
            if result.returncode == 0:
                logger.info(f"    Successfully extracted asar")
                return True
            else:
                logger.error(f"    Asar extraction failed: {result.stderr}")
                # Try alternate asar package
                result = subprocess.run(
                    ["npx", "--yes", "asar", "extract", str(asar_path), str(output_dir)],
                    capture_output=True,
                    text=True,
                    timeout=300
                )
                if result.returncode == 0:
                    logger.info(f"    Successfully extracted asar (alternate)")
                    return True
                return False
        except subprocess.TimeoutExpired:
            logger.warning(f"    Asar extraction timed out")
            return False
        except FileNotFoundError:
            logger.error(f"    npx not found, skipping asar extraction")
            return False
        except Exception as e:
            logger.error(f"    Error extracting asar: {e}")
            return False

    def extract_mac_app(self, zip_path: Path, version_dir: Path, arch_name: str) -> Optional[Path]:
        """Extract a macOS app bundle and its asar contents."""
        extract_dir = version_dir / f"{arch_name}_extracted"
        app_code_dir = version_dir / f"{arch_name}_code"
        
        if app_code_dir.exists():
            logger.info(f"    App code already extracted for {arch_name}")
            return app_code_dir
        
        if not zip_path.exists():
            return None
        
        # Extract the zip if not already done
        if not extract_dir.exists():
            logger.info(f"    Extracting zip: {zip_path.name}...")
            extract_dir.mkdir(parents=True, exist_ok=True)
            try:
                with zipfile.ZipFile(zip_path, "r") as zf:
                    zf.extractall(extract_dir)
            except Exception as e:
                logger.error(f"    Error extracting zip: {e}")
                return None
        
        # Find the app.asar file
        asar_path = None
        for app_path in extract_dir.rglob("*.app"):
            potential_asar = app_path / "Contents" / "Resources" / "app.asar"
            if potential_asar.exists():
                asar_path = potential_asar
                break
        
        if not asar_path:
            # Try direct path
            asar_path = extract_dir / "BGTracker.app" / "Contents" / "Resources" / "app.asar"
        
        if asar_path and asar_path.exists():
            if self.extract_asar(asar_path, app_code_dir):
                # Filter to only retain specified directories
                self.filter_extracted_code(app_code_dir)
                return app_code_dir
        
        logger.error(f"    Could not find app.asar in {arch_name}")
        return None

    def extract_windows_exe(self, exe_path: Path, version_dir: Path, arch_name: str) -> Optional[Path]:
        """Extract a Windows NSIS installer and its asar contents."""
        extract_dir = version_dir / f"{arch_name}_extracted"
        app_code_dir = version_dir / f"{arch_name}_code"
        
        if app_code_dir.exists():
            logger.info(f"    App code already extracted for {arch_name}")
            return app_code_dir
        
        if not exe_path.exists():
            return None
        
        # Check if 7zip is available
        if not self._check_7zip_available():
            logger.error(f"    7zip not found, skipping Windows extraction")
            logger.info(f"    Install with: brew install p7zip (macOS) or apt install p7zip-full (Linux)")
            return None
        
        # Extract the NSIS installer using 7zip
        if not extract_dir.exists():
            logger.info(f"    Extracting Windows installer: {exe_path.name}...")
            extract_dir.mkdir(parents=True, exist_ok=True)
            try:
                result = subprocess.run(
                    [self._7zip_cmd, "x", "-y", f"-o{extract_dir}", str(exe_path)],
                    capture_output=True,
                    text=True,
                    timeout=300
                )
                if result.returncode != 0:
                    logger.error(f"    7zip extraction failed: {result.stderr}")
                    return None
            except subprocess.TimeoutExpired:
                logger.warning(f"    7zip extraction timed out")
                return None
            except Exception as e:
                logger.error(f"    Error extracting exe: {e}")
                return None
        
        # Find the app.asar file in the extracted contents
        # NSIS installers typically have: $PLUGINSDIR/app-64.7z or similar
        asar_path = None
        
        # Look for app.asar directly
        for potential in extract_dir.rglob("app.asar"):
            asar_path = potential
            break
        
        # If not found, look for nested archives (NSIS often packs app in a 7z)
        if not asar_path:
            for nested_archive in extract_dir.rglob("*.7z"):
                nested_dir = nested_archive.parent / nested_archive.stem
                if not nested_dir.exists():
                    nested_dir.mkdir(parents=True, exist_ok=True)
                    try:
                        subprocess.run(
                            [self._7zip_cmd, "x", "-y", f"-o{nested_dir}", str(nested_archive)],
                            capture_output=True,
                            text=True,
                            timeout=300
                        )
                    except Exception:
                        continue
                
                for potential in nested_dir.rglob("app.asar"):
                    asar_path = potential
                    break
                
                if asar_path:
                    break
        
        # Also check resources folder (portable Electron apps)
        if not asar_path:
            resources_asar = extract_dir / "resources" / "app.asar"
            if resources_asar.exists():
                asar_path = resources_asar
        
        if asar_path and asar_path.exists():
            if self.extract_asar(asar_path, app_code_dir):
                # Filter to only retain specified directories
                self.filter_extracted_code(app_code_dir)
                return app_code_dir
        
        logger.error(f"    Could not find app.asar in Windows installer")
        return None

    def extract_linux_deb(self, deb_path: Path, version_dir: Path, arch_name: str) -> Optional[Path]:
        """Extract a Linux .deb package and its asar contents.

        A .deb is an ar archive containing `data.tar.{xz,gz,zst}` where the Electron
        app bundle lives (typically `opt/<AppName>/resources/app.asar`). 7zip handles
        ar and the compressed tarballs, so we run it in stages: deb → data.tar.* →
        data.tar → file tree, then search for app.asar.
        """
        extract_dir = version_dir / f"{arch_name}_extracted"
        app_code_dir = version_dir / f"{arch_name}_code"

        if app_code_dir.exists():
            logger.info(f"    App code already extracted for {arch_name}")
            return app_code_dir

        if not deb_path.exists():
            return None

        if not self._check_7zip_available():
            logger.error(f"    7zip not found, skipping Linux extraction")
            logger.info(f"    Install with: brew install p7zip (macOS) or apt install p7zip-full (Linux)")
            return None

        # Stage 1: extract the .deb (ar archive) to get data.tar.*
        if not extract_dir.exists():
            logger.info(f"    Extracting Linux package: {deb_path.name}...")
            extract_dir.mkdir(parents=True, exist_ok=True)
            try:
                result = subprocess.run(
                    [self._7zip_cmd, "x", "-y", f"-o{extract_dir}", str(deb_path)],
                    capture_output=True,
                    text=True,
                    timeout=300
                )
                if result.returncode != 0:
                    logger.error(f"    7zip extraction failed: {result.stderr}")
                    return None
            except subprocess.TimeoutExpired:
                logger.warning(f"    7zip extraction timed out")
                return None
            except Exception as e:
                logger.error(f"    Error extracting deb: {e}")
                return None

        # Stage 2: decompress data.tar.* (e.g. data.tar.xz → data.tar)
        for compressed in list(extract_dir.glob("data.tar.*")):
            try:
                result = subprocess.run(
                    [self._7zip_cmd, "x", "-y", f"-o{extract_dir}", str(compressed)],
                    capture_output=True,
                    text=True,
                    timeout=300
                )
                if result.returncode != 0:
                    logger.error(f"    7zip decompression failed for {compressed.name}: {result.stderr}")
                    continue
            except subprocess.TimeoutExpired:
                logger.warning(f"    Decompression timed out for {compressed.name}")
                continue
            except Exception as e:
                logger.error(f"    Error decompressing {compressed.name}: {e}")
                continue

        # Stage 3: expand data.tar into the payload tree
        data_tar = extract_dir / "data.tar"
        if data_tar.exists():
            data_payload_dir = extract_dir / "data"
            data_payload_dir.mkdir(parents=True, exist_ok=True)
            try:
                result = subprocess.run(
                    [self._7zip_cmd, "x", "-y", f"-o{data_payload_dir}", str(data_tar)],
                    capture_output=True,
                    text=True,
                    timeout=300
                )
                if result.returncode != 0:
                    logger.error(f"    7zip extraction of data.tar failed: {result.stderr}")
            except subprocess.TimeoutExpired:
                logger.warning(f"    data.tar extraction timed out")
            except Exception as e:
                logger.error(f"    Error extracting data.tar: {e}")

        # Find app.asar anywhere in the extracted tree
        asar_path = None
        for potential in extract_dir.rglob("app.asar"):
            asar_path = potential
            break

        if asar_path and asar_path.exists():
            if self.extract_asar(asar_path, app_code_dir):
                self.filter_extracted_code(app_code_dir)
                return app_code_dir

        logger.error(f"    Could not find app.asar in Linux package")
        return None

    def download_and_extract_all(self, release: dict) -> dict:
        """Download binaries for all architectures, extract code, then clean up.
        
        Downloads each architecture, extracts the asar code, then deletes
        the binary and extracted bundle to save space.
        """
        tag = release["tag_name"]
        if not re.fullmatch(r"v?\d+\.\d+\.\d+(?:[.-][A-Za-z0-9.-]+)?", tag):
            raise ValueError(f"Unsupported release tag: {tag!r}")
        version_dir = self.releases_dir / tag
        version_dir.mkdir(parents=True, exist_ok=True)
        
        results = {}
        
        for arch_config in self.architectures:
            arch_name = arch_config["name"]
            pattern = arch_config["pattern"]
            arch_type = arch_config.get("type", "mac-zip")
            
            logger.info(f"  Processing {arch_name}...")
            
            result = {
                "downloaded": False,
                "code_extracted": False,
                "cleaned_up": False,
                "status": "unavailable",
                "reason": "asset_missing",
            }
            
            # Find matching asset
            asset = None
            for a in release.get("assets", []):
                if a["name"] == pattern:
                    asset = a
                    break
            
            if not asset:
                logger.error(f"    Asset not found: {pattern}")
                results[arch_name] = result
                continue
            
            binary_path = version_dir / asset["name"]
            extract_dir = version_dir / f"{arch_name}_extracted"
            code_dir = version_dir / f"{arch_name}_code"
            identity_file = version_dir / f"{arch_name}.extraction-identity.json"
            identity = {
                "release_id": release.get("id"), "tag": tag,
                "asset": {key: asset.get(key) for key in ("id", "name", "size", "updated_at", "digest")},
                "retain_directories": self.retain_directories,
            }
            try:
                cached_identity = json.loads(identity_file.read_text()) if identity_file.exists() else None
            except (OSError, ValueError):
                cached_identity = None
            
            # Skip if code already extracted successfully (has actual content)
            if self._code_dir_has_content(code_dir) and cached_identity == identity:
                logger.info(f"    Code already extracted for {arch_name}")
                result["code_extracted"] = True
                result["cleaned_up"] = True
                result.update(status="available", reason=None)
                results[arch_name] = result
                continue
            
            # Clean up previously failed extraction attempt
            if code_dir.exists():
                logger.info(f"    Removing incomplete extraction for {arch_name}, will retry")
                shutil.rmtree(code_dir)
            # Partial/stale archive trees are not reliable retry inputs.
            if extract_dir.exists():
                shutil.rmtree(extract_dir)
            if binary_path.exists():
                digest = asset.get("digest")
                valid_size = asset.get("size") is not None and binary_path.stat().st_size == asset["size"]
                valid_digest = (digest and digest.startswith("sha256:")
                                and sha256(binary_path.read_bytes()) == digest[7:])
                valid_binary = valid_digest if digest and digest.startswith("sha256:") else valid_size
                if cached_identity != identity or not valid_binary:
                    binary_path.unlink()
            
            # Download if needed
            if not binary_path.exists():
                logger.info(f"    Downloading {asset['name']}...")
                headers = {"Accept": "application/octet-stream"}
                github_token = os.environ.get("GITHUB_TOKEN")
                if github_token:
                    headers["Authorization"] = f"token {github_token}"
                
                partial_path = binary_path.with_suffix(binary_path.suffix + ".partial")
                try:
                    response = requests.get(asset["browser_download_url"], headers=headers, stream=True)
                    response.raise_for_status()
                    
                    with open(partial_path, "wb") as f:
                        for chunk in response.iter_content(chunk_size=8192):
                            f.write(chunk)
                    if asset.get("size") is not None and partial_path.stat().st_size != asset["size"]:
                        raise ValueError("Downloaded asset size mismatch")
                    digest = asset.get("digest")
                    if digest and digest.startswith("sha256:") and sha256(partial_path.read_bytes()) != digest[7:]:
                        raise ValueError("Downloaded asset digest mismatch")
                    partial_path.replace(binary_path)
                    result["downloaded"] = True
                except Exception as e:
                    logger.error(f"    Error downloading: {e}")
                    result.update(status="failed", reason="download_failed")
                    if partial_path.exists():
                        partial_path.unlink()
                    results[arch_name] = result
                    continue
            else:
                logger.info(f"    Binary already exists: {asset['name']}")
                result["downloaded"] = True
            
            # Extract code based on architecture type
            extracted_code_dir = None
            try:
                if arch_type == "mac-zip":
                    extracted_code_dir = self.extract_mac_app(binary_path, version_dir, arch_name)
                elif arch_type == "windows-nsis":
                    extracted_code_dir = self.extract_windows_exe(binary_path, version_dir, arch_name)
                elif arch_type == "linux-deb":
                    extracted_code_dir = self.extract_linux_deb(binary_path, version_dir, arch_name)
                else:
                    logger.info(f"    Unknown architecture type: {arch_type}")
            except Exception as error:
                logger.error(f"    Extraction failed: {error}")
            
            if (extracted_code_dir and self._code_dir_has_content(extracted_code_dir)
                    and self.filter_extracted_code(extracted_code_dir)):
                result["code_extracted"] = True
                result.update(status="available", reason=None)
                atomic_json(identity_file, identity)
            else:
                result.update(status="failed", reason="extraction_failed")
                if code_dir.exists():
                    shutil.rmtree(code_dir)
                if extract_dir.exists():
                    shutil.rmtree(extract_dir)
            
            # Cleanup: delete binary and extracted bundle after code extraction
            if result["code_extracted"]:
                if self.delete_binary and binary_path.exists():
                    logger.info(f"    Cleaning up: Deleting binary...")
                    try:
                        binary_path.unlink()
                    except Exception as e:
                        logger.error(f"    Warning: Could not delete binary: {e}")
                
                if self.delete_extracted_bundle and extract_dir.exists():
                    logger.info(f"    Cleaning up: Deleting extracted bundle...")
                    try:
                        shutil.rmtree(extract_dir)
                    except Exception as e:
                        logger.error(f"    Warning: Could not delete extracted bundle: {e}")
                
                result["cleaned_up"] = True
            
            results[arch_name] = result
        
        return results

    def _beautify_directory(self, src_dir: Path, dest_dir: Path) -> bool:
        """Recursively beautify JS/CSS/HTML files from src_dir into dest_dir.

        Non-beautifiable files are copied verbatim. Any beautification fallback
        returns False, even when npx itself is available.
        """
        BEAUTIFY_EXTENSIONS = {".js", ".css", ".html"}
        dest_dir.mkdir(parents=True, exist_ok=True)

        npx_available = None  # lazy-check once
        all_beautified = True

        for src_file in src_dir.rglob("*"):
            if src_file.is_dir():
                continue
            rel = src_file.relative_to(src_dir)
            dest_file = dest_dir / rel
            dest_file.parent.mkdir(parents=True, exist_ok=True)

            if src_file.suffix.lower() in BEAUTIFY_EXTENSIONS:
                if npx_available is None:
                    try:
                        probe = subprocess.run(["npx", "--version"], capture_output=True, timeout=10)
                        npx_available = probe.returncode == 0
                        if not npx_available:
                            logger.warning("    npx returned non-zero, skipping beautification")
                    except (FileNotFoundError, subprocess.TimeoutExpired):
                        npx_available = False
                        logger.warning("    npx not available, skipping beautification")

                if not npx_available:
                    shutil.copy2(src_file, dest_file)
                    continue

                try:
                    result = subprocess.run(
                        ["npx", "--yes", "js-beautify", "--quiet", "-f", str(src_file), "-o", str(dest_file)],
                        capture_output=True,
                        text=True,
                        timeout=120,
                    )
                    if result.returncode != 0:
                        all_beautified = False
                        logger.warning(f"    js-beautify failed for {rel}, copying verbatim")
                        shutil.copy2(src_file, dest_file)
                except subprocess.TimeoutExpired:
                    all_beautified = False
                    logger.warning(f"    js-beautify timed out for {rel}, copying verbatim")
                    shutil.copy2(src_file, dest_file)
                except Exception as e:
                    all_beautified = False
                    logger.warning(f"    js-beautify error for {rel}: {e}, copying verbatim")
                    shutil.copy2(src_file, dest_file)
            else:
                shutil.copy2(src_file, dest_file)

        return npx_available is not False and all_beautified

    def update_frontend_snapshot(self, tag: str, code_dir: Path) -> bool:
        """Copy the latest dist/ into current_frontend/ and produce a beautified copy.

        Args:
            tag: The version tag (e.g. "v1.41.1")
            code_dir: Path to the extracted code directory (e.g. releases/v1.41.1/mac-arm64_code/)

        Returns:
            True if the snapshot was updated successfully, False otherwise.
        """
        self.snapshot_status = {"raw": "unavailable", "beautified": "unavailable"}
        src = code_dir / self.frontend_source_dir
        current_metadata = self.frontend_snapshot_dir / "version.json"
        if current_metadata.exists():
            current_version = json.loads(current_metadata.read_text()).get("version", "")
            if parse_version(current_version) > parse_version(tag):
                logger.warning(f"Not downgrading frontend aliases from {current_version} to {tag}")
                return False
        if not src.is_dir() or not any(path.is_file() for path in src.rglob("*")):
            logger.warning(f"  Frontend snapshot: {self.frontend_source_dir}/ not found or empty in {code_dir.name}, skipping")
            return False

        logger.info(f"  Updating {self.frontend_snapshot_dir.name}/ from {tag}...")
        tmp_snapshot = self.frontend_snapshot_dir.parent / (self.frontend_snapshot_dir.name + ".tmp")
        tmp_beautified = self.frontend_beautified_dir.parent / (self.frontend_beautified_dir.name + ".tmp")
        destinations = [(tmp_snapshot, self.frontend_snapshot_dir), (tmp_beautified, self.frontend_beautified_dir)]
        backups = []
        installed = []
        try:
            for staging, _ in destinations:
                if staging.exists():
                    shutil.rmtree(staging)
            shutil.copytree(src, tmp_snapshot)
            version_meta = {
                "version": tag,
                "source_architecture": self.primary_arch,
                "source_dir": self.frontend_source_dir,
            }
            atomic_json(tmp_snapshot / "version.json", version_meta)
            success = self._beautify_directory(tmp_snapshot, tmp_beautified)
            if not tmp_beautified.is_dir():
                raise OSError("Beautifier produced no output directory")
            atomic_json(tmp_beautified / "version.json", {
                **version_meta, "transformation": "beautified" if success else "raw-fallback",
            })
            for staging, destination in destinations:
                backup = destination.with_name(destination.name + ".previous")
                if backup.exists():
                    raise OSError(f"Unresolved snapshot backup: {backup}")
                if destination.exists():
                    destination.rename(backup)
                    backups.append((backup, destination))
                staging.rename(destination)
                installed.append(destination)
            self.snapshot_status = {"raw": "available", "beautified": "available" if success else "unavailable"}
        except Exception as e:
            logger.error(f"  Snapshot transaction failed: {e}")
            for destination in installed:
                shutil.rmtree(destination)
            for backup, destination in reversed(backups):
                backup.rename(destination)
            self.snapshot_status = {"raw": "failed", "beautified": "failed"}
            return False
        finally:
            for staging, _ in destinations:
                if staging.exists():
                    shutil.rmtree(staging)
        for backup, _ in backups:
            shutil.rmtree(backup)
        return True

    def generate_diff(self, old_tag: str, new_tag: str, predecessor_results: Optional[dict] = None) -> Optional[Path]:
        """Generate diff between two versions using extracted app code."""
        old_version_dir = self.releases_dir / old_tag
        new_version_dir = self.releases_dir / new_tag
        
        diff_name = f"{old_tag}_to_{new_tag}"
        diff_dir = self.diffs_dir / diff_name
        
        # Remove old diff if exists
        if diff_dir.exists():
            shutil.rmtree(diff_dir)
        diff_dir.mkdir(parents=True, exist_ok=True)
        
        summary_file = diff_dir / "summary.md"
        
        self.comparison_results = {}
        total_lines_added = 0
        total_lines_removed = 0
        all_files_changed = set()
        diff_sections = []
        
        # Generate diff for primary architecture first
        primary_done = False
        arch_order = [self.primary_arch] + [a["name"] for a in self.architectures if a["name"] != self.primary_arch]
        
        for arch_name in arch_order:
            old_code = old_version_dir / f"{arch_name}_code"
            new_code = new_version_dir / f"{arch_name}_code"
            
            stage = {"from_version": old_tag, "to_version": new_tag, "status": "unavailable",
                     "reason": "extracted_code_missing", "artifact": None}
            self.comparison_results[arch_name] = stage
            if predecessor_results is not None:
                predecessor = predecessor_results.get(arch_name, {})
                if predecessor.get("status") != "available" or not predecessor.get("code_extracted"):
                    stage.update(
                        status="failed" if predecessor.get("status") == "failed" else "unavailable",
                        reason="predecessor_recovery_failed" if predecessor.get("status") == "failed"
                        else "predecessor_identity_unavailable",
                    )
                    continue
            if self._code_dir_has_content(old_code) and self._code_dir_has_content(new_code):
                logger.info(f"  Generating diff for {arch_name}: {old_tag} -> {new_tag}...")
                
                # Use different filenames for each arch
                if arch_name == self.primary_arch:
                    diff_file = diff_dir / "app_code.diff"
                else:
                    diff_file = diff_dir / f"app_code_{arch_name}.diff"
                
                # Determine directories to include in diff
                include_dirs = self.diff_include_directories
                
                try:
                    lines_added, lines_removed, files_changed = self._generate_diff_file(
                        old_code, new_code, diff_file,
                        exclude_patterns=DIFF_EXCLUDES,
                        include_directories=include_dirs
                    )
                    stage.update(status="changed" if diff_file.stat().st_size else "unchanged",
                                 reason=None, artifact=seal_artifact(self.base_dir, diff_file))
                except FileNotFoundError as e:
                    logger.warning(f"  Comparison unavailable: {e}")
                    stage["reason"] = "comparison_input_missing"
                    continue
                except (OSError, ValueError, subprocess.SubprocessError) as e:
                    logger.error(f"  Comparison failed: {e}")
                    stage.update(status="failed", reason="diff_failed")
                    continue
                
                if not primary_done:
                    total_lines_added = lines_added
                    total_lines_removed = lines_removed
                    all_files_changed = files_changed
                    primary_done = True
                
                if files_changed:
                    diff_sections.append((f"Application Code ({arch_name})", diff_file.name, files_changed))
        
        if not diff_sections:
            logger.info(f"  No code directories found for diff between {old_tag} and {new_tag}")
        
        # Get release notes
        new_notes = ""
        new_meta = new_version_dir / "metadata.json"
        if new_meta.exists():
            with open(new_meta) as f:
                new_notes = json.load(f).get("body", "")
        
        # Write summary
        with open(summary_file, "w") as f:
            f.write(f"# Diff Summary: {old_tag} → {new_tag}\n\n")
            f.write("**Scope:** filtered backend code and package.json; not a complete application.\n\n")
            f.write("## Stage Availability\n\n")
            for arch, stage in self.comparison_results.items():
                f.write(f"- **{arch}:** {stage['status']}")
                if stage["reason"]:
                    f.write(f" ({stage['reason']})")
                f.write("\n")
            f.write("\n")
            
            f.write("## Release Notes\n\n")
            if new_notes:
                f.write(f"```\n{new_notes}\n```\n\n")
            else:
                f.write("No release notes available.\n\n")
            
            f.write("## Statistics (first available architecture)\n\n")
            if primary_done:
                f.write(f"- **Files Changed:** {len(all_files_changed)}\n")
                f.write(f"- **Lines Added:** {total_lines_added}\n")
                f.write(f"- **Lines Removed:** {total_lines_removed}\n\n")
            else:
                f.write("Unavailable: no successful comparison. Zero changes must not be inferred.\n\n")
            
            if diff_sections:
                f.write("## Diff Files\n\n")
                for section_name, diff_file_name, files in diff_sections:
                    f.write(f"### {section_name}\n\n")
                    f.write(f"[View Full Diff](./{diff_file_name})\n\n")
                    if section_name.startswith(f"Application Code ({self.primary_arch}"):
                        f.write("**Changed Files:**\n\n")
                        for file in sorted(files)[:100]:
                            f.write(f"- `{file}`\n")
                        if len(files) > 100:
                            f.write(f"- ... and {len(files) - 100} more files\n")
                        f.write("\n")
            else:
                f.write("## Notes\n\n")
                f.write("No changed-code sections. Consult per-architecture statuses: unchanged is not unavailable.\n")

        atomic_json(diff_dir / "comparison.json", {
            "schema_version": 1, "architectures": self.comparison_results,
        })
        
        return diff_dir

    def _generate_diff_file(self, old_dir: Path, new_dir: Path, diff_file: Path, 
                           exclude_patterns: list = None,
                           include_directories: list = None) -> tuple:
        """Generate a diff file between two directories.
        
        Args:
            old_dir: Old version directory
            new_dir: New version directory  
            diff_file: Output diff file path
            exclude_patterns: Patterns to exclude from diff
            include_directories: If specified, only diff these subdirectories
        """
        try:
            all_diff_content = []
            total_lines_added = 0
            total_lines_removed = 0
            all_files_changed = set()
            
            # If include_directories is specified, only diff those subdirectories
            if include_directories:
                dirs_to_diff = []
                for subdir in include_directories:
                    old_subdir = old_dir / subdir
                    new_subdir = new_dir / subdir
                    if not old_subdir.exists() or not new_subdir.exists():
                        raise FileNotFoundError(f"Required comparison directory missing: {subdir}")
                    dirs_to_diff.append((old_subdir, new_subdir, subdir))
                
                # Also always include package.json if it exists
                old_pkg = old_dir / "package.json"
                new_pkg = new_dir / "package.json"
                if old_pkg.exists() or new_pkg.exists():
                    dirs_to_diff.append((old_pkg, new_pkg, "package.json"))
            else:
                dirs_to_diff = [(old_dir, new_dir, "")]
            
            for old_path, new_path, subdir_name in dirs_to_diff:
                cmd = ["diff", "-ruN"]
                
                if exclude_patterns:
                    for pattern in exclude_patterns:
                        cmd.extend(["--exclude", pattern])
                
                cmd.extend([str(old_path), str(new_path)])
                
                result = subprocess.run(cmd, capture_output=True, text=True, errors='replace')
                if result.returncode not in (0, 1):
                    raise ValueError(f"diff exited {result.returncode}: {result.stderr.strip()}")
                if any(line.startswith(("Binary files ", "Files ")) and line.endswith(" differ")
                       for line in result.stdout.splitlines()):
                    raise ValueError("Non-patchable binary comparison")
                
                if result.stdout.strip():
                    all_diff_content.append(result.stdout)
                
                # Parse diff for statistics
                for line in result.stdout.split("\n"):
                    if line.startswith("+++ "):
                        header_path = Path(line[4:].split("\t", 1)[0])
                        if header_path.is_relative_to(new_dir):
                            all_files_changed.add(header_path.relative_to(new_dir).as_posix())
                    elif line.startswith("diff "):
                        # Extract filename from diff header
                        parts = line.split()
                        if len(parts) >= 4:
                            new_file = parts[-1]
                            # Extract just the filename relative to the code directory
                            # Path looks like: .../releases/v1.4.8/mac-arm64_code/dist-electron/file.js
                            if "_code/" in new_file:
                                rel_path = new_file.split("_code/", 1)[-1]
                                all_files_changed.add(rel_path)
                            elif "/" in new_file:
                                rel_path = new_file.split("/")[-1]
                                all_files_changed.add(rel_path)
                    elif line.startswith("+") and not line.startswith("+++"):
                        total_lines_added += 1
                    elif line.startswith("-") and not line.startswith("---"):
                        total_lines_removed += 1
            
            # Write combined diff content
            normalized = []
            for line in "\n".join(all_diff_content).splitlines():
                if line.startswith("diff "):
                    continue
                if line.startswith(("--- ", "+++ ")):
                    path = Path(line[4:].split("\t", 1)[0])
                    root = old_dir if line.startswith("--- ") else new_dir
                    relative = path.relative_to(root).as_posix()
                    line = line[:4] + (relative if path.exists() else "/dev/null")
                normalized.append(line)
            diff_file.write_text("\n".join(normalized) + ("\n" if normalized else ""))
            
            return total_lines_added, total_lines_removed, all_files_changed
            
        except Exception:
            if diff_file.exists():
                diff_file.unlink()
            raise

    def process_release(self, release: dict) -> dict:
        """Process a single release."""
        self.snapshot_status = {"raw": "unavailable", "beautified": "unavailable"}
        tag = release["tag_name"]
        logger.info(f"\nProcessing release: {tag}")
        
        result = {
            "tag": tag,
            "name": release.get("name", tag),
            "published_at": release.get("published_at"),
            "html_url": release.get("html_url"),
            "body": release.get("body", ""),
            "architectures": {},
            "diff_generated": None,
            "processed_at": datetime.now().isoformat()
        }
        
        # Download and extract code for all architectures (lean mode)
        extract_results = self.download_and_extract_all(release)
        result["architectures"] = {
            arch: {"code_extracted": r["code_extracted"],
                   "status": r.get("status", "available" if r["code_extracted"] else "unavailable"),
                   "reason": r.get("reason")}
            for arch, r in extract_results.items()
        }

        # Update frontend snapshot from primary architecture
        primary_result = extract_results.get(self.primary_arch, {})
        if primary_result.get("code_extracted"):
            primary_code_dir = self.releases_dir / tag / f"{self.primary_arch}_code"
            self.update_frontend_snapshot(tag, primary_code_dir)

        # Save release metadata
        version_dir = self.releases_dir / tag
        version_dir.mkdir(parents=True, exist_ok=True)
        metadata_file = version_dir / "metadata.json"
        with open(metadata_file, "w") as f:
            json.dump({
                "tag": tag,
                "name": release.get("name", tag),
                "published_at": release.get("published_at"),
                "html_url": release.get("html_url"),
                "body": release.get("body", ""),
                "release_id": release.get("id"),
                "assets": [{"name": a["name"], "size": a.get("size"), "download_count": a.get("download_count"),
                            "id": a.get("id"), "digest": a.get("digest"), "updated_at": a.get("updated_at")}
                          for a in release.get("assets", [])]
            }, f, indent=2)
        
        return result

    def update_master_index(self):
        """Update the master index of all releases and diffs."""
        index_file = self.base_dir / "INDEX.md"
        
        releases = sorted(
            self.tracked_releases["releases"],
            key=lambda r: parse_version(r.get("tag", "")),
            reverse=True
        )
        
        with open(index_file, "w") as f:
            f.write("# BGTracker Release Tracker\n\n")
            f.write(f"**Repository:** [{self.config['repository']}](https://github.com/{self.config['repository']})\n\n")
            f.write(f"**Last Updated:** {datetime.now().isoformat()}\n\n")
            f.write(f"**Total Releases Tracked:** {len(releases)}\n\n")
            
            arch_names = [a["name"] for a in self.architectures]

            f.write("## Releases\n\n")
            header_cells = ["Version", "Published", *arch_names, "Diff"]
            f.write("| " + " | ".join(header_cells) + " |\n")
            f.write("|" + "|".join(["---"] * len(header_cells)) + "|\n")

            for release in releases:
                tag = release["tag"]
                published = release.get("published_at", "N/A")
                if published and published != "N/A":
                    try:
                        published = date_parser.parse(published).strftime("%Y-%m-%d")
                    except:
                        pass

                # Handle both old and new format
                archs = release.get("architectures", {})
                if not archs and release.get("code_extracted"):
                    # Old format compatibility
                    old_extracted = release.get("code_extracted", {})
                    if isinstance(old_extracted, dict):
                        archs = {k: {"code_extracted": True} for k in old_extracted.keys()}
                    elif old_extracted:
                        archs = {self.primary_arch: {"code_extracted": True}}

                arch_cells = [
                    "✅" if archs.get(name, {}).get("code_extracted") else "❌"
                    for name in arch_names
                ]

                diff_link = "N/A"
                if release.get("diff_generated"):
                    diff_link = f"[View]({release['diff_generated']})"

                row = [f"[{tag}](releases/{tag}/)", published, *arch_cells, diff_link]
                f.write("| " + " | ".join(row) + " |\n")
            
            f.write("\n## Diffs\n\n")
            
            if self.diffs_dir.exists():
                diffs = sorted(self.diffs_dir.iterdir(), reverse=True)
                for diff_dir in diffs:
                    if diff_dir.is_dir():
                        summary_file = diff_dir / "summary.md"
                        if summary_file.exists():
                            f.write(f"- [{diff_dir.name}](diffs/{diff_dir.name}/summary.md)\n")

    def update_readme(self):
        """Update the status section in README.md."""
        readme_file = self.base_dir / "README.md"
        
        if not readme_file.exists():
            return
        
        releases = sorted(
            self.tracked_releases["releases"],
            key=lambda r: parse_version(r.get("tag", "")),
            reverse=True
        )
        
        latest = releases[0] if releases else None
        latest_tag = latest["tag"] if latest else "N/A"
        latest_date = latest.get("published_at", "N/A")[:10] if latest else "N/A"
        
        # Generate status section
        status_section = f"""<!-- STATUS:START - Do not remove or modify this section -->
## 📊 Status

| Metric | Value |
|--------|-------|
| **Total Releases Tracked** | {len(releases)} |
| **Latest Version** | [{latest_tag}](releases/{latest_tag}/) |
| **Latest Release Date** | {latest_date} |
| **Last Checked** | {datetime.now().strftime('%Y-%m-%d %H:%M UTC')} |

👉 See [INDEX.md](INDEX.md) for the full release list and diffs.
<!-- STATUS:END -->"""
        
        content = readme_file.read_text()
        
        # Replace existing status section or insert after first heading
        status_pattern = r'<!-- STATUS:START.*?<!-- STATUS:END -->'
        
        if re.search(status_pattern, content, re.DOTALL):
            content = re.sub(status_pattern, status_section, content, flags=re.DOTALL)
        else:
            # Insert after the first line (title) and badge
            lines = content.split('\n')
            insert_idx = 1
            for i, line in enumerate(lines):
                if line.startswith('[![') or line.strip() == '':
                    insert_idx = i + 1
                elif line.startswith('##') or (line.startswith('Automated') and i > 2):
                    insert_idx = i
                    break
            lines.insert(insert_idx, '\n' + status_section + '\n')
            content = '\n'.join(lines)
        
        readme_file.write_text(content)
    
    def update_diff_chain(self):
        """Update the diff_chain.json file for programmatic diff application."""
        chain_file = self.base_dir / "diff_chain.json"
        
        releases = sorted(
            self.tracked_releases["releases"],
            key=lambda r: parse_version(r.get("tag", "")),
        )
        
        if not releases:
            return
        
        versions = []
        for i, release in enumerate(releases):
            version_entry = {
                "version": release["tag"],
                "published_at": release.get("published_at", ""),
                "source_path": f"releases/{release['tag']}",
            }
            
            if i == 0:
                version_entry["is_base"] = True
            else:
                prev_release = releases[i - 1]
                version_entry["previous_version"] = prev_release["tag"]
                version_entry["diff_path"] = f"diffs/{prev_release['tag']}_to_{release['tag']}"
            
            versions.append(version_entry)
            if release.get("comparisons"):
                version_entry["comparisons"] = release["comparisons"]

        # Build diff files mapping
        diff_files = {}
        for arch in self.architectures:
            arch_name = arch["name"]
            if arch_name == self.primary_arch:
                diff_files[arch_name] = "app_code.diff"
            else:
                diff_files[arch_name] = f"app_code_{arch_name}.diff"

        base_version = releases[0]["tag"]
        chain = {
            "$schema": "./diff_chain.schema.json",
            "description": "Ordered chain of diffs for programmatic version reconstruction",
            "base_version": base_version,
            "base_path": f"releases/{base_version}",
            "architectures": [a["name"] for a in self.architectures],
            "primary_architecture": self.primary_arch,
            "versions": versions,
            "diff_files": diff_files,
            "reconstruction": {
                "scope": "backend-only" if self.diff_include_directories == ["dist-electron"] else "filtered-code",
                "include_directories": self.diff_include_directories or [],
                "excluded_patterns": DIFF_EXCLUDES,
                "baseline_required": True,
                "verified": False,
            },
        }
        
        with open(chain_file, "w") as f:
            json.dump(chain, f, indent=2)
        
        logger.info(f"Updated diff_chain.json with {len(versions)} versions")

    def recover_predecessor(self, tag, release):
        """Restore only required inputs, never track or snapshot this release again."""
        if release:
            logger.info(f"Recovering predecessor inputs for {tag}")
            try:
                return self.download_and_extract_all(release)
            except Exception as error:
                logger.warning(f"Predecessor recovery failed: {error}")
                return {arch["name"]: {"status": "failed", "code_extracted": False}
                        for arch in self.architectures}
        return {arch["name"]: {"status": "unavailable", "code_extracted": False}
                for arch in self.architectures}

    def capture_manifest(self, release, result, previous_tag, producer):
        tag = release["tag_name"]
        architectures = {}
        required = []
        for arch in self.architectures:
            name = arch["name"]
            extraction = result["architectures"].get(name, {})
            architectures[name] = {
                "extraction": {"status": extraction.get("status", "unavailable"),
                               "reason": extraction.get("reason")},
                "comparison": result["comparisons"].get(name, {
                    "from_version": previous_tag, "to_version": tag, "status": "unavailable",
                    "reason": "no_predecessor", "artifact": None,
                }),
            }
            required.extend((f"architectures.{name}.extraction", f"architectures.{name}.comparison"))
        snapshots = {}
        for name, path in (("raw", self.frontend_snapshot_dir), ("beautified", self.frontend_beautified_dir)):
            stage = {"version": None, "status": "unavailable", "reason": "snapshot_missing", "artifact": None}
            try:
                metadata = json.loads((path / "version.json").read_text())
                stage["version"] = metadata["version"]
                if metadata["version"] != tag:
                    stage["reason"] = "snapshot_version_mismatch"
                elif not result["architectures"].get(self.primary_arch, {}).get("code_extracted"):
                    stage["reason"] = "current_extraction_unavailable"
                elif getattr(self, "snapshot_status", {}).get(name) == "failed":
                    stage.update(status="failed", reason="snapshot_failed")
                elif getattr(self, "snapshot_status", {}).get(name) != "available":
                    stage["reason"] = "snapshot_not_captured"
                elif name == "beautified" and metadata.get("transformation") != "beautified":
                    stage["reason"] = "beautification_unavailable"
                else:
                    stage.update(status="available", reason=None, artifact=seal_artifact(self.base_dir, path))
            except FileNotFoundError:
                pass
            except (OSError, ValueError, KeyError):
                stage.update(status="failed", reason="snapshot_integrity_failed")
            snapshots[name] = stage
            required.append(f"snapshots.{name}")

        last_usable = {}
        index_path = self.base_dir / "capture-index.json"
        if index_path.exists():
            references = json.loads(index_path.read_text())["captures"]
            for version in sorted(references, key=parse_version):
                if parse_version(version) > parse_version(tag):
                    continue
                prior = load_manifest(self.base_dir, references[version])
                last_usable.update(prior["last_usable_comparisons"])
                for name, stages in prior["architectures"].items():
                    if stages["comparison"]["status"] in USABLE:
                        last_usable[name] = stages["comparison"]
        for name, stages in architectures.items():
            if stages["comparison"]["status"] in USABLE:
                last_usable[name] = stages["comparison"]

        complete = all(
            stages["extraction"]["status"] == "available" and stages["comparison"]["status"] in USABLE
            for stages in architectures.values()
        ) and all(stage["status"] == "available" for stage in snapshots.values())
        manifest = {
            "schema_version": 1,
            "kind": "buyingaio.upstream-capture",
            "upstream": {
                "repository": self.config["repository"], "version": tag, "tag_name": tag,
                "release_id": release.get("id"), "published_at": release.get("published_at"),
                "html_url": release.get("html_url"),
                "assets": [
                    {key: asset.get(key) for key in ("id", "name", "size", "updated_at", "digest")}
                    for asset in sorted(release.get("assets", []), key=lambda asset: asset["name"])
                ],
            },
            "producer": producer,
            "architectures": architectures,
            "snapshots": snapshots,
            "last_usable_comparisons": last_usable,
            "completeness": {"required_stages": sorted(required), "complete": complete},
            "compatibility": {"status": "unverified", "requires_review": True},
            "reconstruction": {
                "scope": "backend-only" if self.diff_include_directories == ["dist-electron"] else "filtered-code",
                "include_directories": self.diff_include_directories or [],
                "excluded_patterns": DIFF_EXCLUDES,
                "baseline_required": True, "verified": False,
            },
        }
        result["capture"] = publish_manifest(self.base_dir, manifest)
        result["capture_complete"] = complete
        return manifest

    def run_once(self):
        """Run a single check for new releases."""
        logger.info(f"Checking for new releases at {datetime.now().isoformat()}")
        arch_names = [a["name"] for a in self.architectures]
        logger.info(f"Mode: Lean multi-arch ({', '.join(arch_names)})")
        logger.info(f"Cleanup: binary={self.delete_binary}, bundle={self.delete_extracted_bundle}")
        
        releases = self.fetch_releases()
        logger.info(f"Found {len(releases)} releases on GitHub")
        
        # Sort by version (oldest first)
        releases.sort(key=lambda r: parse_version(r.get("tag_name", "")))
        
        producer = producer_info(self.base_dir, self.config)
        tracked = {r["tag"]: r for r in self.tracked_releases["releases"]}
        releases_by_tag = {r["tag_name"]: r for r in releases}
        all_tags = sorted(set(tracked) | set(releases_by_tag), key=parse_version)
        latest_tag = all_tags[-1] if all_tags else None
        new_releases = []
        for release in releases:
            tag = release["tag_name"]
            existing = tracked.get(tag)
            # Retry the latest incomplete capture only: historical retries must not
            # downgrade the current frontend aliases or redownload the whole history.
            if existing:
                if tag != latest_tag:
                    continue
                if existing.get("capture_complete") is True and existing.get("capture"):
                    prior = load_manifest(self.base_dir, existing["capture"])
                    current_assets = [
                        {key: asset.get(key) for key in ("id", "name", "size", "updated_at", "digest")}
                        for asset in sorted(release.get("assets", []), key=lambda asset: asset["name"])
                    ]
                    if (prior["upstream"]["release_id"] == release.get("id")
                            and prior["upstream"]["assets"] == current_assets
                            and prior["producer"]["config_sha256"] == sha256(canonical_bytes(self.config))):
                        continue
            idx = all_tags.index(tag)
            previous_tag = all_tags[idx - 1] if idx else None
            self.snapshot_status = {}
            predecessor_results = None
            if previous_tag:
                predecessor_results = self.recover_predecessor(previous_tag, releases_by_tag.get(previous_tag))
            try:
                result = self.process_release(release)
            except Exception as error:
                logger.error(f"Capture extraction failed for {tag}: {error}")
                result = {
                    "tag": tag, "published_at": release.get("published_at"),
                    "architectures": {a["name"]: {"status": "failed", "code_extracted": False,
                                                 "reason": "processing_failed"} for a in self.architectures},
                    "diff_generated": None,
                }
            result["comparisons"] = {}
            if previous_tag:
                diff_dir = self.generate_diff(previous_tag, tag, predecessor_results)
                result["comparisons"] = self.comparison_results
                if all(stage["status"] in USABLE for stage in self.comparison_results.values()):
                    result["diff_generated"] = f"diffs/{diff_dir.name}/summary.md"
            self.capture_manifest(release, result, previous_tag, producer)
            if existing:
                self.tracked_releases["releases"].remove(existing)
            self.tracked_releases["releases"].append(result)
            new_releases.append(result)
        
        # Update tracking
        self.tracked_releases["last_check"] = datetime.now().isoformat()
        self._save_tracked_releases()
        
        # Update index, README, and diff chain
        self.update_master_index()
        self.update_readme()
        self.update_diff_chain()
        
        # Backfill frontend snapshot if it doesn't exist yet
        if not self.frontend_snapshot_dir.exists() and self.tracked_releases["releases"]:
            latest = sorted(
                self.tracked_releases["releases"],
                key=lambda r: parse_version(r.get("tag", "")),
            )[-1]
            latest_code = self.releases_dir / latest["tag"] / f"{self.primary_arch}_code"
            if latest_code.exists():
                logger.info(f"\nBackfilling frontend snapshot from {latest['tag']}...")
                self.update_frontend_snapshot(latest["tag"], latest_code)

        if new_releases:
            logger.info(f"\nProcessed {len(new_releases)} new release(s):")
            for r in new_releases:
                logger.info(f"  - {r['tag']}")
        else:
            logger.info("\nNo new releases found.")

        return new_releases

    def run_polling(self, interval_minutes: Optional[int] = None):
        """Run continuous polling for new releases."""
        interval = interval_minutes or self.config["poll_interval_minutes"]
        logger.info(f"Starting release tracker (polling every {interval} minutes)")
        logger.info("Press Ctrl+C to stop\n")
        
        while True:
            try:
                self.run_once()
            except Exception as e:
                logger.error(f"Error during check: {e}")
            
            logger.info(f"\nNext check in {interval} minutes...")
            time.sleep(interval * 60)

    def regenerate_all_diffs(self):
        """Regenerate all diffs from existing extracted code directories."""
        logger.info("Regenerating all diffs from existing code...")
        if self.diff_include_directories:
            logger.info(f"Including only: {', '.join(self.diff_include_directories)}")
        
        # Sort releases by version
        releases = sorted(
            self.tracked_releases["releases"],
            key=lambda r: parse_version(r.get("tag", "")),
        )
        
        if len(releases) < 2:
            logger.info("Need at least 2 releases to generate diffs")
            return
        
        # Regenerate diffs between consecutive versions
        for i in range(1, len(releases)):
            old_release = releases[i - 1]
            new_release = releases[i]
            old_tag = old_release["tag"]
            new_tag = new_release["tag"]
            
            logger.info(f"\nGenerating diff: {old_tag} -> {new_tag}")
            
            diff_dir = self.generate_diff(old_tag, new_tag)
            new_release["comparisons"] = self.comparison_results
            new_release["diff_generated"] = None
            if all(stage["status"] in USABLE for stage in self.comparison_results.values()):
                new_release["diff_generated"] = f"diffs/{diff_dir.name}/summary.md"
            # Regeneration updates research comparisons, not historical attestations.
            # A fresh capture is required before claiming complete capture inputs.
            new_release["capture_complete"] = False
        
        # Save updated tracking data
        self._save_tracked_releases()
        
        # Update index and diff chain
        self.update_master_index()
        self.update_readme()
        self.update_diff_chain()
        
        logger.info("\nDiff regeneration complete!")


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description="BGTracker Release Tracker")
    parser.add_argument("--once", action="store_true", help="Run once and exit")
    parser.add_argument("--interval", type=int, help="Polling interval in minutes")
    parser.add_argument("--config", default="config.json", help="Path to config file")
    parser.add_argument("--reprocess", action="store_true", help="Reprocess all releases")
    parser.add_argument("--keep-binaries", action="store_true", help="Keep binaries after extraction (override config)")
    parser.add_argument("--regenerate-diffs", action="store_true", help="Regenerate all diffs from existing code")
    
    args = parser.parse_args()
    
    tracker = ReleaseTracker(config_path=args.config)
    
    # Override cleanup settings if requested
    if args.keep_binaries:
        tracker.delete_binary = False
        tracker.delete_extracted_bundle = False
    
    if args.regenerate_diffs:
        tracker.regenerate_all_diffs()
        return
    
    if args.reprocess:
        tracker.tracked_releases = {"releases": [], "last_check": None}
        tracker._save_tracked_releases()
        logger.info("Cleared tracked releases, reprocessing all...")
    
    if args.once or args.reprocess:
        tracker.run_once()
    else:
        tracker.run_polling(interval_minutes=args.interval)


if __name__ == "__main__":
    main()
