#!/usr/bin/env python3
"""
Cleanup script to filter existing releases to only retain specified directories.

This script removes minified frontend bundles and other large files,
keeping only the backend code (dist-electron/) and package.json.

Usage:
    python cleanup_releases.py              # Dry run (show what would be deleted)
    python cleanup_releases.py --execute    # Actually delete files
"""

import argparse
import json
import shutil
from pathlib import Path


def load_config(config_path: Path) -> dict:
    """Load configuration from config.json."""
    with open(config_path) as f:
        return json.load(f)


def get_items_to_delete(code_dir: Path, retain_directories: list) -> list:
    """Get list of items in code_dir that should be deleted."""
    items_to_delete = []
    
    for item in code_dir.iterdir():
        should_retain = False
        
        # Check if this item should be retained
        for retain_dir in retain_directories:
            if item.name == retain_dir or item.name.startswith(retain_dir + "/"):
                should_retain = True
                break
        
        # Always retain package.json
        if item.name == "package.json":
            should_retain = True
        
        if not should_retain:
            items_to_delete.append(item)
    
    return items_to_delete


def calculate_size(path: Path) -> int:
    """Calculate total size of a path (file or directory)."""
    if path.is_file():
        return path.stat().st_size
    
    total = 0
    for item in path.rglob("*"):
        if item.is_file():
            total += item.stat().st_size
    return total


def format_size(size_bytes: int) -> str:
    """Format bytes as human-readable size."""
    for unit in ['B', 'KB', 'MB', 'GB']:
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} TB"


def cleanup_releases(repo_root: Path, dry_run: bool = True):
    """Clean up releases to only retain specified directories."""
    config = load_config(repo_root / "config.json")
    releases_dir = repo_root / config["releases_dir"]
    retain_directories = config.get("retain_directories", ["dist-electron"])
    
    if not retain_directories:
        print("No retain_directories configured, nothing to clean up.")
        return
    
    print(f"Retain directories: {retain_directories}")
    print(f"Mode: {'DRY RUN' if dry_run else 'EXECUTE'}")
    print("-" * 60)
    
    total_freed = 0
    
    # Find all version directories
    for version_dir in sorted(releases_dir.iterdir()):
        if not version_dir.is_dir() or version_dir.name.startswith("."):
            continue
        
        version_freed = 0
        items_deleted = 0
        
        # Find all _code directories
        for code_dir in version_dir.iterdir():
            if not code_dir.is_dir() or not code_dir.name.endswith("_code"):
                continue
            
            items_to_delete = get_items_to_delete(code_dir, retain_directories)
            
            for item in items_to_delete:
                size = calculate_size(item)
                version_freed += size
                items_deleted += 1
                
                if not dry_run:
                    if item.is_dir():
                        shutil.rmtree(item)
                    else:
                        item.unlink()
        
        if items_deleted > 0:
            total_freed += version_freed
            action = "Would free" if dry_run else "Freed"
            print(f"{version_dir.name}: {action} {format_size(version_freed)} ({items_deleted} items)")
    
    print("-" * 60)
    action = "Would free" if dry_run else "Freed"
    print(f"Total: {action} {format_size(total_freed)}")
    
    if dry_run:
        print("\nRun with --execute to actually delete files.")


def main():
    parser = argparse.ArgumentParser(
        description="Clean up releases to only retain backend code"
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually delete files (default is dry run)"
    )
    
    args = parser.parse_args()
    
    repo_root = Path(__file__).parent.resolve()
    cleanup_releases(repo_root, dry_run=not args.execute)


if __name__ == "__main__":
    main()
