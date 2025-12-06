#!/usr/bin/env python3
"""
BGTracker Release Tracker

Polls the GitHub releases API and tracks diffs between versions.
Extracts Electron app bundles and generates code diffs.
"""

import json
import os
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


class ReleaseTracker:
    def __init__(self, config_path: str = "config.json"):
        self.base_dir = Path(__file__).parent.resolve()
        self.config = self._load_config(config_path)
        self.releases_dir = self.base_dir / self.config["releases_dir"]
        self.diffs_dir = self.base_dir / self.config["diffs_dir"]
        self.tracked_file = self.base_dir / self.config["tracked_releases_file"]
        self.tracked_releases = self._load_tracked_releases()
        
        # Create directories
        self.releases_dir.mkdir(exist_ok=True)
        self.diffs_dir.mkdir(exist_ok=True)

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
        with open(self.tracked_file, "w") as f:
            json.dump(self.tracked_releases, f, indent=2, default=str)

    def fetch_releases(self) -> list:
        """Fetch all releases from GitHub API."""
        url = f"{self.config['github_api_base']}/repos/{self.config['repository']}/releases"
        headers = {"Accept": "application/vnd.github.v3+json"}
        
        # Use GitHub token if available (for higher rate limits)
        github_token = os.environ.get("GITHUB_TOKEN")
        if github_token:
            headers["Authorization"] = f"token {github_token}"
        
        all_releases = []
        page = 1
        
        while True:
            response = requests.get(url, headers=headers, params={"page": page, "per_page": 100})
            response.raise_for_status()
            releases = response.json()
            
            if not releases:
                break
            
            all_releases.extend(releases)
            page += 1
        
        return all_releases

    def extract_asar(self, asar_path: Path, output_dir: Path) -> bool:
        """Extract an asar archive using npx asar."""
        if output_dir.exists():
            print(f"    Asar already extracted: {output_dir.name}")
            return True
        
        output_dir.mkdir(parents=True, exist_ok=True)
        
        try:
            print(f"    Extracting asar: {asar_path.name}...")
            result = subprocess.run(
                ["npx", "--yes", "@electron/asar", "extract", str(asar_path), str(output_dir)],
                capture_output=True,
                text=True,
                timeout=300
            )
            if result.returncode == 0:
                print(f"    Successfully extracted asar")
                return True
            else:
                print(f"    Asar extraction failed: {result.stderr}")
                # Try alternate asar package
                result = subprocess.run(
                    ["npx", "--yes", "asar", "extract", str(asar_path), str(output_dir)],
                    capture_output=True,
                    text=True,
                    timeout=300
                )
                if result.returncode == 0:
                    print(f"    Successfully extracted asar (alternate)")
                    return True
                return False
        except subprocess.TimeoutExpired:
            print(f"    Asar extraction timed out")
            return False
        except FileNotFoundError:
            print(f"    npx not found, skipping asar extraction")
            return False
        except Exception as e:
            print(f"    Error extracting asar: {e}")
            return False

    def extract_mac_app(self, zip_path: Path, version_dir: Path, arch_name: str) -> Optional[Path]:
        """Extract a macOS app bundle and its asar contents."""
        extract_dir = version_dir / f"{arch_name}_extracted"
        app_code_dir = version_dir / f"{arch_name}_code"
        
        if app_code_dir.exists():
            print(f"    App code already extracted for {arch_name}")
            return app_code_dir
        
        if not zip_path.exists():
            return None
        
        # Extract the zip if not already done
        if not extract_dir.exists():
            print(f"    Extracting zip: {zip_path.name}...")
            extract_dir.mkdir(parents=True, exist_ok=True)
            try:
                with zipfile.ZipFile(zip_path, "r") as zf:
                    zf.extractall(extract_dir)
            except Exception as e:
                print(f"    Error extracting zip: {e}")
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
                return app_code_dir
        
        print(f"    Could not find app.asar in {arch_name}")
        return None

    def download_and_extract_assets(self, release: dict) -> dict:
        """Download binary assets and extract app code."""
        tag = release["tag_name"]
        version_dir = self.releases_dir / tag
        assets_dir = version_dir / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
        
        downloaded = {}
        extracted_code = {}
        
        for arch_config in self.config["architectures"]:
            arch_name = arch_config["name"]
            pattern = arch_config["pattern"]
            
            # Find matching asset
            asset = None
            for a in release.get("assets", []):
                if a["name"] == pattern:
                    asset = a
                    break
            
            if not asset:
                print(f"  Asset not found for {arch_name}: {pattern}")
                continue
            
            asset_path = assets_dir / asset["name"]
            
            # Download if needed
            if not asset_path.exists():
                print(f"  Downloading {asset['name']}...")
                headers = {"Accept": "application/octet-stream"}
                github_token = os.environ.get("GITHUB_TOKEN")
                if github_token:
                    headers["Authorization"] = f"token {github_token}"
                
                try:
                    response = requests.get(asset["browser_download_url"], headers=headers, stream=True)
                    response.raise_for_status()
                    
                    with open(asset_path, "wb") as f:
                        for chunk in response.iter_content(chunk_size=8192):
                            f.write(chunk)
                except Exception as e:
                    print(f"  Error downloading {asset['name']}: {e}")
                    continue
            else:
                print(f"  Asset already exists: {asset['name']}")
            
            downloaded[arch_name] = str(asset_path)
            
            # Extract app code for macOS zip files
            if asset_path.suffix == ".zip" and "mac" in arch_name:
                code_dir = self.extract_mac_app(asset_path, version_dir, arch_name)
                if code_dir:
                    extracted_code[arch_name] = str(code_dir)
        
        return {"downloaded": downloaded, "extracted_code": extracted_code}

    def generate_diff(self, old_tag: str, new_tag: str) -> Optional[Path]:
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
        
        total_lines_added = 0
        total_lines_removed = 0
        all_files_changed = set()
        diff_sections = []
        
        # Try to generate diff for mac-arm64 (primary architecture)
        # Using only one architecture since the JS code should be identical
        for arch_name in ["mac-arm64", "mac-x64"]:
            old_code = old_version_dir / f"{arch_name}_code"
            new_code = new_version_dir / f"{arch_name}_code"
            
            if old_code.exists() and new_code.exists():
                print(f"  Generating diff for {arch_name}: {old_tag} -> {new_tag}...")
                
                code_diff_file = diff_dir / "app_code.diff"
                lines_added, lines_removed, files_changed = self._generate_diff_file(
                    old_code, new_code, code_diff_file,
                    exclude_patterns=["node_modules", "*.node", "*.map", "*.woff", "*.woff2", "*.ttf", "*.eot", "*.png", "*.jpg", "*.gif", "*.ico", "*.icns"]
                )
                
                total_lines_added = lines_added
                total_lines_removed = lines_removed
                all_files_changed = files_changed
                
                if files_changed:
                    diff_sections.append(("Application Code", code_diff_file.name, files_changed))
                
                # Only need one architecture for code comparison
                break
        
        if not diff_sections:
            print(f"  No code directories found for diff between {old_tag} and {new_tag}")
        
        # Get release notes
        new_notes = ""
        new_meta = new_version_dir / "metadata.json"
        if new_meta.exists():
            with open(new_meta) as f:
                new_notes = json.load(f).get("body", "")
        
        # Write summary
        with open(summary_file, "w") as f:
            f.write(f"# Diff Summary: {old_tag} → {new_tag}\n\n")
            f.write(f"**Generated:** {datetime.now().isoformat()}\n\n")
            
            f.write("## Release Notes\n\n")
            if new_notes:
                f.write(f"```\n{new_notes}\n```\n\n")
            else:
                f.write("No release notes available.\n\n")
            
            f.write("## Statistics\n\n")
            f.write(f"- **Files Changed:** {len(all_files_changed)}\n")
            f.write(f"- **Lines Added:** {total_lines_added}\n")
            f.write(f"- **Lines Removed:** {total_lines_removed}\n\n")
            
            if diff_sections:
                f.write("## Diff Files\n\n")
                for section_name, diff_file_name, files in diff_sections:
                    f.write(f"### {section_name}\n\n")
                    f.write(f"[View Full Diff](./{diff_file_name})\n\n")
                    f.write("**Changed Files:**\n\n")
                    for file in sorted(files)[:100]:
                        f.write(f"- `{file}`\n")
                    if len(files) > 100:
                        f.write(f"- ... and {len(files) - 100} more files\n")
                    f.write("\n")
            else:
                f.write("## Notes\n\n")
                f.write("Could not extract application code for diff comparison.\n")
                f.write("This may be because:\n")
                f.write("- The assets haven't been downloaded yet\n")
                f.write("- The asar extraction failed (requires Node.js/npx)\n")
        
        return diff_dir

    def _generate_diff_file(self, old_dir: Path, new_dir: Path, diff_file: Path, 
                           exclude_patterns: list = None) -> tuple:
        """Generate a diff file between two directories."""
        try:
            cmd = ["diff", "-ruN"]
            
            if exclude_patterns:
                for pattern in exclude_patterns:
                    cmd.extend(["--exclude", pattern])
            
            cmd.extend([str(old_dir), str(new_dir)])
            
            result = subprocess.run(cmd, capture_output=True, text=True, errors='replace')
            
            # Write diff content
            with open(diff_file, "w") as f:
                f.write(result.stdout)
            
            # Parse diff for statistics
            lines_added = 0
            lines_removed = 0
            files_changed = set()
            
            for line in result.stdout.split("\n"):
                if line.startswith("diff "):
                    # Extract filename from diff header
                    parts = line.split()
                    if len(parts) >= 4:
                        new_file = parts[-1]
                        # Extract just the filename relative to the code directory
                        # Path looks like: .../releases/v1.4.8/mac-arm64_code/dist-electron/file.js
                        if "_code/" in new_file:
                            rel_path = new_file.split("_code/", 1)[-1]
                            files_changed.add(rel_path)
                        elif "/" in new_file:
                            rel_path = new_file.split("/")[-1]
                            files_changed.add(rel_path)
                elif line.startswith("+") and not line.startswith("+++"):
                    lines_added += 1
                elif line.startswith("-") and not line.startswith("---"):
                    lines_removed += 1
            
            return lines_added, lines_removed, files_changed
            
        except Exception as e:
            print(f"  Error generating diff: {e}")
            return 0, 0, set()

    def process_release(self, release: dict) -> dict:
        """Process a single release."""
        tag = release["tag_name"]
        print(f"\nProcessing release: {tag}")
        
        result = {
            "tag": tag,
            "name": release.get("name", tag),
            "published_at": release.get("published_at"),
            "html_url": release.get("html_url"),
            "body": release.get("body", ""),
            "assets_downloaded": {},
            "code_extracted": {},
            "diff_generated": None,
            "processed_at": datetime.now().isoformat()
        }
        
        # Download and extract assets
        asset_result = self.download_and_extract_assets(release)
        result["assets_downloaded"] = asset_result["downloaded"]
        result["code_extracted"] = asset_result["extracted_code"]
        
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
                "assets": [{"name": a["name"], "size": a["size"], "download_count": a["download_count"]} 
                          for a in release.get("assets", [])]
            }, f, indent=2)
        
        return result

    def update_master_index(self):
        """Update the master index of all releases and diffs."""
        index_file = self.base_dir / "INDEX.md"
        
        releases = sorted(
            self.tracked_releases["releases"],
            key=lambda r: r.get("published_at", ""),
            reverse=True
        )
        
        with open(index_file, "w") as f:
            f.write("# BGTracker Release Tracker\n\n")
            f.write(f"**Repository:** [{self.config['repository']}](https://github.com/{self.config['repository']})\n\n")
            f.write(f"**Last Updated:** {datetime.now().isoformat()}\n\n")
            f.write(f"**Total Releases Tracked:** {len(releases)}\n\n")
            
            f.write("## Releases\n\n")
            f.write("| Version | Published | Code Extracted | Diff from Previous |\n")
            f.write("|---------|-----------|----------------|--------------------|\n")
            
            for i, release in enumerate(releases):
                tag = release["tag"]
                published = release.get("published_at", "N/A")
                if published and published != "N/A":
                    try:
                        published = date_parser.parse(published).strftime("%Y-%m-%d")
                    except:
                        pass
                
                code_extracted = "✅" if release.get("code_extracted") else "❌"
                
                diff_link = "N/A"
                if release.get("diff_generated"):
                    diff_link = f"[View Diff]({release['diff_generated']})"
                
                f.write(f"| [{tag}](releases/{tag}/) | {published} | {code_extracted} | {diff_link} |\n")
            
            f.write("\n## Diffs\n\n")
            
            if self.diffs_dir.exists():
                diffs = sorted(self.diffs_dir.iterdir(), reverse=True)
                for diff_dir in diffs:
                    if diff_dir.is_dir():
                        summary_file = diff_dir / "summary.md"
                        if summary_file.exists():
                            f.write(f"- [{diff_dir.name}](diffs/{diff_dir.name}/summary.md)\n")

    def run_once(self):
        """Run a single check for new releases."""
        print(f"Checking for new releases at {datetime.now().isoformat()}")
        
        releases = self.fetch_releases()
        print(f"Found {len(releases)} releases on GitHub")
        
        # Sort by published date (oldest first)
        releases.sort(key=lambda r: r.get("published_at", ""))
        
        # Track which tags we already have
        tracked_tags = {r["tag"] for r in self.tracked_releases["releases"]}
        
        new_releases = []
        previous_tag = None
        
        # Find the most recent tracked release
        if self.tracked_releases["releases"]:
            sorted_tracked = sorted(
                self.tracked_releases["releases"],
                key=lambda r: r.get("published_at", ""),
            )
            previous_tag = sorted_tracked[-1]["tag"] if sorted_tracked else None
        
        for release in releases:
            tag = release["tag_name"]
            
            if tag in tracked_tags:
                previous_tag = tag
                continue
            
            # Process new release
            result = self.process_release(release)
            
            # Generate diff with previous version
            if previous_tag:
                diff_dir = self.generate_diff(previous_tag, tag)
                if diff_dir:
                    result["diff_generated"] = f"diffs/{diff_dir.name}/summary.md"
            
            self.tracked_releases["releases"].append(result)
            new_releases.append(result)
            previous_tag = tag
        
        # Update tracking
        self.tracked_releases["last_check"] = datetime.now().isoformat()
        self._save_tracked_releases()
        
        # Update index
        self.update_master_index()
        
        if new_releases:
            print(f"\nProcessed {len(new_releases)} new release(s):")
            for r in new_releases:
                print(f"  - {r['tag']}")
        else:
            print("\nNo new releases found.")
        
        return new_releases

    def run_polling(self, interval_minutes: Optional[int] = None):
        """Run continuous polling for new releases."""
        interval = interval_minutes or self.config["poll_interval_minutes"]
        print(f"Starting release tracker (polling every {interval} minutes)")
        print("Press Ctrl+C to stop\n")
        
        while True:
            try:
                self.run_once()
            except Exception as e:
                print(f"Error during check: {e}")
            
            print(f"\nNext check in {interval} minutes...")
            time.sleep(interval * 60)


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description="BGTracker Release Tracker")
    parser.add_argument("--once", action="store_true", help="Run once and exit")
    parser.add_argument("--interval", type=int, help="Polling interval in minutes")
    parser.add_argument("--config", default="config.json", help="Path to config file")
    parser.add_argument("--reprocess", action="store_true", help="Reprocess all releases")
    
    args = parser.parse_args()
    
    tracker = ReleaseTracker(config_path=args.config)
    
    if args.reprocess:
        tracker.tracked_releases = {"releases": [], "last_check": None}
        tracker._save_tracked_releases()
        print("Cleared tracked releases, reprocessing all...")
    
    if args.once or args.reprocess:
        tracker.run_once()
    else:
        tracker.run_polling(interval_minutes=args.interval)


if __name__ == "__main__":
    main()
