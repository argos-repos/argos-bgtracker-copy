#!/usr/bin/env python3
"""
Apply diffs to reconstruct declared filtered code, not full application versions.

This script provides utilities to:
1. List all tracked versions and their relationships
2. Reconstruct backend/filtered scope from an available baseline + sequential diffs
3. Verify that scope against available extracted targets
4. Generate portable diffs with relative paths

Usage:
    python apply_diffs.py list                    # List all versions
    python apply_diffs.py info v1.7.0             # Show version details
    python apply_diffs.py chain v1.5.0 v1.8.0     # Show diff chain between versions
    python apply_diffs.py reconstruct v1.7.0 ./output  # Reconstruct version to output dir
    python apply_diffs.py verify                  # Verify all diffs can be applied
    python apply_diffs.py make-portable           # Generate portable diffs
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import fnmatch
import uuid
from pathlib import Path
from typing import Optional
from dateutil import parser as date_parser
from capture_manifest import DIFF_EXCLUDES, USABLE, sha256


def load_diff_chain(repo_root: Path) -> dict:
    """Load the diff chain metadata."""
    chain_file = repo_root / "diff_chain.json"
    if not chain_file.exists():
        raise FileNotFoundError(
            f"diff_chain.json not found at {chain_file}. "
            "Run 'python tracker.py' to generate it."
        )
    with open(chain_file) as f:
        return json.load(f)


def get_version_info(chain: dict, version: str) -> Optional[dict]:
    """Get info for a specific version."""
    for v in chain["versions"]:
        if v["version"] == version:
            return v
    return None


def get_version_chain(chain: dict, from_version: str, to_version: str) -> list[dict]:
    """Get the ordered list of versions between from_version and to_version (inclusive)."""
    versions = chain["versions"]
    from_idx = next((i for i, v in enumerate(versions) if v["version"] == from_version), None)
    to_idx = next((i for i, v in enumerate(versions) if v["version"] == to_version), None)
    
    if from_idx is None:
        raise ValueError(f"Version {from_version} not found")
    if to_idx is None:
        raise ValueError(f"Version {to_version} not found")
    if from_idx > to_idx:
        raise ValueError(f"from_version {from_version} is newer than to_version {to_version}")
    
    return versions[from_idx:to_idx + 1]


def list_versions(chain: dict) -> None:
    """List all tracked versions."""
    print(f"Base Version: {chain['base_version']}")
    print(f"Architectures: {', '.join(chain['architectures'])}")
    print(f"Primary Architecture: {chain['primary_architecture']}")
    print()
    print("Versions (oldest to newest):")
    print("-" * 60)
    for v in chain["versions"]:
        base_marker = " [BASE]" if v.get("is_base") else ""
        prev = v.get("previous_version", "N/A")
        print(f"  {v['version']}{base_marker}")
        print(f"    Published: {v['published_at']}")
        print(f"    Source: {v['source_path']}")
        if not v.get("is_base"):
            print(f"    Previous: {prev}")
            print(f"    Diff: {v.get('diff_path', 'N/A')}")
        print()


def show_version_info(chain: dict, version: str) -> None:
    """Show detailed info for a version."""
    info = get_version_info(chain, version)
    if not info:
        print(f"Error: Version {version} not found")
        sys.exit(1)
    
    print(f"Version: {info['version']}")
    print(f"Published: {info['published_at']}")
    print(f"Source Path: {info['source_path']}")
    print(f"Is Base: {info.get('is_base', False)}")
    
    if not info.get("is_base"):
        print(f"Previous Version: {info.get('previous_version', 'N/A')}")
        print(f"Diff Path: {info.get('diff_path', 'N/A')}")
        
        # Show diff files
        print("\nDiff Files:")
        for arch, filename in chain["diff_files"].items():
            diff_file = Path(info["diff_path"]) / filename
            print(f"  {arch}: {diff_file}")


def show_chain(chain: dict, from_version: str, to_version: str) -> None:
    """Show the diff chain between two versions."""
    try:
        version_chain = get_version_chain(chain, from_version, to_version)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)
    
    print(f"Diff chain from {from_version} to {to_version}:")
    print("-" * 60)
    
    for i, v in enumerate(version_chain):
        if v.get("is_base"):
            print(f"[{i}] {v['version']} (base - copy source)")
        else:
            print(f"[{i}] {v['version']} (apply {v['diff_path']})")
    
    print()
    print(f"Total steps: {len(version_chain)}")
    print(f"Diffs to apply: {len(version_chain) - 1}")


def reconstruct_version(
    repo_root: Path,
    chain: dict,
    target_version: str,
    output_dir: Path,
    architecture: Optional[str] = None,
    dry_run: bool = False
) -> bool:
    """
    Reconstruct a version by copying base and applying diffs.
    
    Args:
        repo_root: Path to repository root
        chain: Diff chain metadata
        target_version: Version to reconstruct
        output_dir: Where to write reconstructed version
        architecture: Architecture to use (default: primary)
        dry_run: If True, only print what would be done
    
    Returns:
        True if successful, False otherwise
    """
    arch = architecture or chain["primary_architecture"]
    diff_filename = chain["diff_files"].get(arch)
    
    if not diff_filename:
        print(f"Error: Unknown architecture {arch}")
        return False
    
    # Get the chain from base to target
    try:
        version_chain = get_version_chain(chain, chain["base_version"], target_version)
    except ValueError as e:
        print(f"Error: {e}")
        return False
    
    base_info = version_chain[0]
    base_source = repo_root / base_info["source_path"] / f"{arch}_code"
    scope = reconstruction_scope(repo_root, chain)
    directories = scope["include_directories"]
    if not directories:
        print("Error: Explicit reconstruction include_directories required; full-app reconstruction is unsupported.")
        return False
    if (not base_source.resolve().is_relative_to(repo_root.resolve())
            or any(Path(d).is_absolute() or ".." in Path(d).parts for d in directories)):
        print("Error: Baseline/scope paths must remain inside the repository.")
        return False
    if not base_source.is_dir() or any(not (base_source / d).is_dir() for d in directories):
        print(f"Error: Required baseline {chain['base_version']} ({arch}) is unavailable at {base_source}.")
        print("Restore an authorized, matching extracted baseline; a fresh checkout contains no *_code directories.")
        return False
    output_dir = Path(output_dir)
    if output_dir.exists():
        print(f"Error: Output directory {output_dir} already exists")
        return False
    patches = []
    try:
        previous = base_info["version"]
        for version in version_chain[1:]:
            if version.get("previous_version") != previous:
                raise ValueError(f"Broken predecessor chain for {version['version']}")
            stage = version.get("comparisons", {}).get(arch)
            metadata = repo_root / version["diff_path"] / "comparison.json"
            if stage is None and metadata.is_file():
                stage = json.loads(metadata.read_text())["architectures"].get(arch)
            diff_file = repo_root / version["diff_path"] / diff_filename
            if stage:
                if stage["status"] not in USABLE:
                    raise ValueError(f"Comparison {previous} -> {version['version']} ({arch}) is {stage['status']}")
                if stage["from_version"] != previous or stage["to_version"] != version["version"]:
                    raise ValueError("Comparison identity mismatch")
                artifact = stage.get("artifact")
                if not artifact:
                    raise ValueError("Comparison lacks integrity evidence")
                immutable_file = repo_root / artifact["path"]
                if not immutable_file.resolve().is_relative_to(repo_root.resolve()):
                    raise ValueError("Diff artifact path escapes repository")
                # A checked-in diff is a valid restoration only if its bytes match
                # the immutable evidence digest (local artifact stores are optional).
                if immutable_file.exists():
                    diff_file = immutable_file
                if sha256(diff_file.read_bytes()) != artifact["sha256"]:
                    raise ValueError("Diff integrity failure")
                if stage["status"] == "unchanged" and diff_file.stat().st_size:
                    raise ValueError("Unchanged comparison has nonempty diff")
                if stage["status"] == "changed" and not diff_file.stat().st_size:
                    raise ValueError("Changed comparison has empty diff")
            elif not diff_file.is_file() or not diff_file.stat().st_size:
                raise ValueError(f"Comparison unavailable: {diff_file} (legacy empty/absent diffs are not proof of unchanged)")
            normalized = normalize_diff(diff_file.read_text(), arch, scope)
            patches.append(normalized)
            previous = version["version"]
    except (OSError, ValueError, KeyError) as error:
        print(f"Error: {error}")
        return False
    print(f"Reconstruction scope: {scope['scope']} ({', '.join(directories)} + package.json; exclusions apply).")
    print("This is NOT a full application reconstruction or verified compatibility.")
    if dry_run:
        print(f"Inputs available for {target_version} ({arch}); {len(patches)} patch steps. Patches not applied.")
        return True
    try:
        copy_scope(base_source, output_dir, scope)
        for content in patches:
            if not content.strip():
                continue
            result = subprocess.run(
                ["patch", "-p0", "--forward", "--batch"],
                input=content, cwd=output_dir, capture_output=True, text=True,
            )
            if result.returncode != 0:
                raise ValueError(f"Patch failed: {result.stdout}\n{result.stderr}")
            remove_explicit_deletions(content, output_dir)
    except (OSError, ValueError) as error:
        print(f"Error: {error}")
        if output_dir.exists():
            shutil.rmtree(output_dir)
        return False
    print(f"Reconstructed {target_version} {scope['scope']} to {output_dir}; frontend was not copied unless explicitly in scope.")
    return True


def reconstruction_scope(repo_root, chain):
    if "reconstruction" in chain:
        return chain["reconstruction"]
    config_file = repo_root / "config.json"
    config = json.loads(config_file.read_text()) if config_file.exists() else {}
    return {"scope": "backend-only", "include_directories": config.get("diff_include_directories", ["dist-electron"]),
            "excluded_patterns": DIFF_EXCLUDES}


def copy_scope(source, destination, scope):
    destination.mkdir(parents=True)
    for name in [*scope["include_directories"], "package.json"]:
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Invalid reconstruction scope")
        item = source / relative
        if item.is_symlink() or any(p.is_symlink() for p in item.rglob("*")):
            raise ValueError("Symlinks are unsupported in reconstruction inputs")
        target = destination / relative
        if item.is_dir():
            shutil.copytree(item, target, ignore=shutil.ignore_patterns(*scope.get("excluded_patterns", DIFF_EXCLUDES)))
        elif item.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)


def unified_headers(content):
    """Locate file headers without mistaking header-like hunk content for metadata."""
    lines = content.splitlines()
    headers = []
    old_remaining = new_remaining = 0
    for index, line in enumerate(lines):
        if old_remaining or new_remaining:
            if line.startswith("\\"):
                continue
            prefix = line[:1]
            old_remaining -= prefix in (" ", "-")
            new_remaining -= prefix in (" ", "+")
            if prefix not in (" ", "-", "+") or min(old_remaining, new_remaining) < 0:
                raise ValueError("Invalid unified diff hunk")
            continue
        if line.startswith("@@"):
            match = re.match(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@", line)
            if not match:
                raise ValueError("Invalid unified diff hunk header")
            old_remaining = int(match.group(1) or 1)
            new_remaining = int(match.group(2) or 1)
        elif line.startswith("--- "):
            if index + 1 >= len(lines) or not lines[index + 1].startswith("+++ "):
                raise ValueError("Missing unified diff target header")
            headers.append((index, index + 1))
    if old_remaining or new_remaining:
        raise ValueError("Incomplete unified diff hunk")
    return headers


def normalize_diff(content, arch, scope):
    lines = []
    header_pairs = unified_headers(content)
    header_indices = {index for pair in header_pairs for index in pair}
    for index, line in enumerate(content.splitlines()):
        if line.startswith("diff "):
            continue
        if index in header_indices:
            raw = line[4:].split("\t", 1)[0]
            if raw == "/dev/null":
                lines.append(line)
                continue
            marker = f"/{arch}_code/"
            path = raw.split(marker, 1)[-1] if marker in raw else raw
            relative = Path(path)
            if relative.is_absolute() or ".." in relative.parts or path.startswith('"'):
                raise ValueError("Unsafe or unsupported patch path")
            if not relative.parts or not any(
                relative == Path(root) or relative.is_relative_to(Path(root))
                for root in [*scope["include_directories"], "package.json"]
            ):
                raise ValueError(f"Patch path outside reconstruction scope: {path}")
            if any(fnmatch.fnmatch(part, pattern) for part in relative.parts
                   for pattern in scope.get("excluded_patterns", DIFF_EXCLUDES)):
                raise ValueError(f"Patch touches excluded content: {path}")
            suffix = "\t" + line.split("\t", 1)[1] if "\t" in line else ""
            # Legacy diff -N encodes absent files with epoch timestamps.
            absent = False
            if suffix:
                try:
                    absent = date_parser.parse(suffix.strip()).timestamp() == 0
                except (ValueError, OverflowError):
                    pass
            line = line[:4] + ("/dev/null" if absent else relative.as_posix()) + suffix
        lines.append(line)
    if content.strip() and not header_pairs:
        raise ValueError("Not a unified text patch")
    return "\n".join(lines) + ("\n" if lines else "")


def remove_explicit_deletions(content, output_dir):
    lines = content.splitlines()
    for old_index, new_index in unified_headers(content):
        if lines[new_index][4:].split("\t", 1)[0] != "/dev/null":
            continue
        target = output_dir / lines[old_index][4:].split("\t", 1)[0]
        if not target.resolve().is_relative_to(output_dir.resolve()):
            raise ValueError("Deletion path escapes reconstruction output")
        if target.exists():
            if not target.is_file() or target.stat().st_size:
                raise ValueError("Deletion patch left a nonempty target")
            target.unlink()


def apply_diff_manual(repo_root: Path, diff_file: Path, output_dir: Path, arch: str) -> bool:
    """
    Apply a diff file by parsing it and handling paths manually.
    This handles the absolute paths in the generated diffs.
    """
    modified_diff = normalize_diff(diff_file.read_text(), arch, reconstruction_scope(repo_root, {}))
    result = subprocess.run(
        ["patch", "-p0", "--forward", "--batch"],
        input=modified_diff,
        cwd=output_dir,
        capture_output=True,
        text=True
    )
    
    if result.returncode == 0:
        remove_explicit_deletions(modified_diff, output_dir)
        return True
    return False


def verify_diffs(repo_root: Path, chain: dict, architecture: Optional[str] = None) -> bool:
    """
    Verify that all diffs can be applied correctly.
    
    Compares reconstructed versions against actual stored versions.
    """
    arch = architecture or chain["primary_architecture"]
    print(f"Verifying diff chain for architecture: {arch}")
    print("-" * 60)
    
    all_valid = True
    versions = chain["versions"]
    if len(versions) < 2:
        print("No comparisons available; nothing verified.")
        return False
    
    for v in versions[1:]:  # Skip base version
        print(f"\nVerifying {v['version']}...")
        
        workspace = repo_root / f".verification-{uuid.uuid4().hex}"
        workspace.mkdir()
        try:
            output_dir = workspace / "reconstructed"
            
            # Reconstruct the version
            success = reconstruct_version(
                repo_root, chain, v["version"], output_dir, arch, dry_run=False
            )
            
            if not success:
                print(f"  FAILED: Could not reconstruct {v['version']}")
                all_valid = False
                continue
            
            # Compare against actual version
            actual_dir = repo_root / v["source_path"] / f"{arch}_code"
            
            if not actual_dir.exists():
                print(f"  UNAVAILABLE: Actual version not found at {actual_dir}")
                all_valid = False
                continue
            expected_dir = workspace / "expected"
            copy_scope(actual_dir, expected_dir, reconstruction_scope(repo_root, chain))
            result = subprocess.run(
                ["diff", "-rq", str(output_dir), str(expected_dir)],
                capture_output=True,
                text=True
            )
            
            if result.returncode == 0:
                print(f"  OK: Reconstructed version matches actual")
            else:
                print(f"  MISMATCH: Reconstructed version differs from actual")
                print(f"  {result.stdout[:500]}")
                all_valid = False
        finally:
            shutil.rmtree(workspace)
    
    print()
    if all_valid:
        print("All available backend/filtered comparisons verified; not full application compatibility.")
    else:
        print("Some diffs failed verification.")
    
    return all_valid


def make_portable_diffs(repo_root: Path, chain: dict, output_dir: Path) -> None:
    """
    Generate portable diffs with relative paths.
    
    The original diffs contain absolute paths. This generates new diffs
    that use paths relative to the architecture code directory.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Generating portable diffs to {output_dir}")
    print("-" * 60)
    
    for v in chain["versions"]:
        if v.get("is_base"):
            continue
        
        diff_path = v["diff_path"]
        portable_dir = output_dir / Path(diff_path).name
        portable_dir.mkdir(exist_ok=True)
        
        print(f"\nProcessing {diff_path}...")
        
        for arch, filename in chain["diff_files"].items():
            src_diff = repo_root / diff_path / filename
            dst_diff = portable_dir / filename
            
            if not src_diff.exists():
                print(f"  Skipping {filename} (not found)")
                continue
            
            # Convert to portable format
            content = src_diff.read_text()
            code_dir_pattern = rf"/{arch}_code/"
            
            portable_lines = []
            for line in content.split('\n'):
                if line.startswith('diff -ruN'):
                    # Skip absolute diff command headers
                    continue
                elif line.startswith('---') or line.startswith('+++'):
                    if code_dir_pattern in line:
                        parts = line.split(code_dir_pattern)
                        if len(parts) >= 2:
                            rel_path = parts[1].split('\t')[0]
                            timestamp = parts[1].split('\t')[1] if '\t' in parts[1] else ""
                            prefix = '--- a/' if line.startswith('---') else '+++ b/'
                            if timestamp:
                                portable_lines.append(f"{prefix}{rel_path}\t{timestamp}")
                            else:
                                portable_lines.append(f"{prefix}{rel_path}")
                        else:
                            portable_lines.append(line)
                    elif '/dev/null' in line:
                        portable_lines.append(line)
                    else:
                        portable_lines.append(line)
                else:
                    portable_lines.append(line)
            
            dst_diff.write_text('\n'.join(portable_lines))
            print(f"  Created {dst_diff}")
        
        # Copy summary.md if it exists
        summary_src = repo_root / diff_path / "summary.md"
        if summary_src.exists():
            shutil.copy(summary_src, portable_dir / "summary.md")
    
    print(f"\nPortable diffs written to {output_dir}")
    print("These diffs can be applied with: patch -p1 < diff_file")


def main():
    parser = argparse.ArgumentParser(
        description="Reconstruct backend/filtered code only; baseline and all comparisons required",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Command to run")
    
    # list command
    subparsers.add_parser("list", help="List all tracked versions")
    
    # info command
    info_parser = subparsers.add_parser("info", help="Show version details")
    info_parser.add_argument("version", help="Version to show (e.g., v1.7.0)")
    
    # chain command
    chain_parser = subparsers.add_parser("chain", help="Show diff chain between versions")
    chain_parser.add_argument("from_version", help="Starting version")
    chain_parser.add_argument("to_version", help="Ending version")
    
    # reconstruct command
    recon_parser = subparsers.add_parser("reconstruct", help="Reconstruct declared backend/filtered scope")
    recon_parser.add_argument("version", help="Version to reconstruct")
    recon_parser.add_argument("output", help="Output directory")
    recon_parser.add_argument("--arch", help="Architecture (default: primary)")
    recon_parser.add_argument("--dry-run", action="store_true", help="Show what would be done")
    
    # verify command
    verify_parser = subparsers.add_parser("verify", help="Verify all diffs")
    verify_parser.add_argument("--arch", help="Architecture to verify")
    
    # make-portable command
    portable_parser = subparsers.add_parser("make-portable", help="Generate portable diffs")
    portable_parser.add_argument("--output", default="diffs_portable", help="Output directory")
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(1)
    
    # Find repo root
    repo_root = Path(__file__).parent.absolute()
    
    try:
        chain = load_diff_chain(repo_root)
    except FileNotFoundError as e:
        print(f"Error: {e}")
        sys.exit(1)
    
    if args.command == "list":
        list_versions(chain)
    elif args.command == "info":
        show_version_info(chain, args.version)
    elif args.command == "chain":
        show_chain(chain, args.from_version, args.to_version)
    elif args.command == "reconstruct":
        success = reconstruct_version(
            repo_root, chain, args.version, Path(args.output),
            args.arch, args.dry_run
        )
        sys.exit(0 if success else 1)
    elif args.command == "verify":
        success = verify_diffs(repo_root, chain, args.arch)
        sys.exit(0 if success else 1)
    elif args.command == "make-portable":
        make_portable_diffs(repo_root, chain, Path(args.output))


if __name__ == "__main__":
    main()
