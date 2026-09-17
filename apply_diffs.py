#!/usr/bin/env python3
"""
Apply diffs to reconstruct versions of the tracked project.

This script provides utilities to:
1. List all tracked versions and their relationships
2. Reconstruct any version from the base + sequential diffs
3. Verify that diffs can be applied correctly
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
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional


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
    
    if dry_run:
        print(f"Would reconstruct {target_version} ({arch}) to {output_dir}")
        print(f"Steps:")
        for v in version_chain:
            if v.get("is_base"):
                print(f"  1. Copy {v['source_path']}/{arch}_code to {output_dir}")
            else:
                print(f"  {version_chain.index(v) + 1}. Apply {v['diff_path']}/{diff_filename}")
        return True
    
    # Get base version info
    base_info = version_chain[0]
    base_source = repo_root / base_info["source_path"] / f"{arch}_code"
    
    if not base_source.exists():
        print(f"Error: Base source not found at {base_source}")
        return False
    
    # Create output directory
    output_dir = Path(output_dir)
    if output_dir.exists():
        print(f"Error: Output directory {output_dir} already exists")
        return False
    
    print(f"Reconstructing {target_version} ({arch})...")
    
    # Step 1: Copy base version
    print(f"  Copying base version from {base_source}...")
    shutil.copytree(base_source, output_dir)
    
    # Step 2: Apply each diff in sequence
    for v in version_chain[1:]:
        diff_file = repo_root / v["diff_path"] / diff_filename
        
        if not diff_file.exists():
            print(f"  Error: Diff file not found: {diff_file}")
            shutil.rmtree(output_dir)
            return False
        
        print(f"  Applying diff: {v['diff_path']}/{diff_filename}...")
        
        # Apply the diff using patch command
        # We need to handle the absolute paths in the diff files
        result = subprocess.run(
            ["patch", "-p0", "--forward", "--batch"],
            input=diff_file.read_text(),
            cwd=output_dir,
            capture_output=True,
            text=True
        )
        
        if result.returncode != 0:
            # Try with strip level adjustment for path handling
            print(f"    Standard patch failed, trying alternative approach...")
            success = apply_diff_manual(repo_root, diff_file, output_dir, arch)
            if not success:
                print(f"    Error applying diff: {result.stderr}")
                return False
    
    print(f"Successfully reconstructed {target_version} to {output_dir}")
    return True


def apply_diff_manual(repo_root: Path, diff_file: Path, output_dir: Path, arch: str) -> bool:
    """
    Apply a diff file by parsing it and handling paths manually.
    This handles the absolute paths in the generated diffs.
    """
    content = diff_file.read_text()
    
    # The diffs use absolute paths - we need to extract relative file paths
    # Example: /Users/.../releases/v1.5.0/mac-arm64_code/dist/file.js
    # We want: dist/file.js
    
    import re
    
    # Find the code directory pattern
    code_dir_pattern = rf"/{arch}_code/"
    
    # Create a modified diff with relative paths
    modified_lines = []
    for line in content.split('\n'):
        if line.startswith('---') or line.startswith('+++'):
            # Extract the relative path after the _code/ directory
            if code_dir_pattern in line:
                parts = line.split(code_dir_pattern)
                if len(parts) >= 2:
                    # Get everything after _code/ up to the tab (timestamp)
                    rel_path = parts[1].split('\t')[0]
                    prefix = '--- ' if line.startswith('---') else '+++ '
                    # Handle /dev/null for new/deleted files
                    if '/dev/null' in line:
                        modified_lines.append(line)
                    else:
                        modified_lines.append(f"{prefix}{rel_path}")
                else:
                    modified_lines.append(line)
            elif '/dev/null' in line:
                modified_lines.append(line)
            else:
                modified_lines.append(line)
        elif line.startswith('diff -ruN'):
            # Skip the diff command line header - not needed for patch
            continue
        else:
            modified_lines.append(line)
    
    modified_diff = '\n'.join(modified_lines)
    
    # Apply the modified diff
    result = subprocess.run(
        ["patch", "-p0", "--forward", "--batch", "--ignore-whitespace"],
        input=modified_diff,
        cwd=output_dir,
        capture_output=True,
        text=True
    )
    
    return result.returncode == 0


def verify_diffs(repo_root: Path, chain: dict, architecture: Optional[str] = None) -> bool:
    """
    Verify that all diffs can be applied correctly.
    
    Compares reconstructed versions against actual stored versions.
    """
    import tempfile
    
    arch = architecture or chain["primary_architecture"]
    print(f"Verifying diff chain for architecture: {arch}")
    print("-" * 60)
    
    all_valid = True
    versions = chain["versions"]
    
    for v in versions[1:]:  # Skip base version
        print(f"\nVerifying {v['version']}...")
        
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir) / "reconstructed"
            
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
                print(f"  SKIPPED: Actual version not found at {actual_dir}")
                continue
            
            # Use diff to compare directories
            result = subprocess.run(
                ["diff", "-rq", str(output_dir), str(actual_dir)],
                capture_output=True,
                text=True
            )
            
            if result.returncode == 0:
                print(f"  OK: Reconstructed version matches actual")
            else:
                print(f"  MISMATCH: Reconstructed version differs from actual")
                print(f"  {result.stdout[:500]}")
                all_valid = False
    
    print()
    if all_valid:
        print("All diffs verified successfully!")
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
        description="Apply diffs to reconstruct versions",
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
    recon_parser = subparsers.add_parser("reconstruct", help="Reconstruct a version")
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

