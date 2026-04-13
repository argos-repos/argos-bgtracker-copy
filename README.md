# BGTracker Release Tracker

[![Track BGTracker Releases](https://github.com/YiYang02/buyingaio-bgtracker-copy/actions/workflows/track-releases.yml/badge.svg)](https://github.com/YiYang02/buyingaio-bgtracker-copy/actions/workflows/track-releases.yml)

Automated tracking of [twann503/bgtracker](https://github.com/twann503/bgtracker) releases with version-to-version code diffs.

<!-- STATUS:START - Do not remove or modify this section -->
## 📊 Status

| Metric | Value |
|--------|-------|
| **Total Releases Tracked** | 23 |
| **Latest Version** | [v1.41.1](releases/v1.41.1/) |
| **Latest Release Date** | 2026-04-02 |
| **Last Checked** | 2026-04-12 00:27 UTC |

👉 See [INDEX.md](INDEX.md) for the full release list and diffs.
<!-- STATUS:END -->

## Features

- **Automated Tracking** — GitHub Actions checks for new releases weekly (Sundays at midnight UTC)
- **Multi-Architecture** — Extracts code from macOS (arm64/x64) and Windows binaries
- **Lean Mode** — Downloads binaries, extracts code, then deletes binaries to save space
- **Code Extraction** — Extracts JavaScript source from Electron `.asar` archives
- **Diff Generation** — Generates unified diffs between consecutive versions
- **Index Maintenance** — Auto-updates `INDEX.md` and `README.md` with release status

## Prerequisites

- **Python 3.9+**
- **Node.js 16+** (required for `npx @electron/asar` to extract app bundles)
- **7zip** (optional, for Windows .exe extraction)
  - macOS: `brew install p7zip`
  - Linux: `apt install p7zip-full`

## Repository Structure

```
├── config.json                 # Configuration settings
├── tracker.py                  # Main tracking script
├── apply_diffs.py              # Utility for programmatic diff application
├── tracked_releases.json       # State file (auto-generated)
├── diff_chain.json             # Ordered version chain (auto-generated)
├── diff_chain.schema.json      # JSON Schema for diff_chain.json
├── INDEX.md                    # Master index of releases (auto-generated)
├── README.md                   # This file (status section auto-updated)
├── releases/
│   └── v1.8.0/
│       ├── metadata.json       # Release metadata
│       ├── mac-arm64_code/     # Extracted backend code (macOS ARM)
│       │   ├── dist-electron/  # Backend JavaScript (human-readable)
│       │   └── package.json    # Dependencies
│       ├── mac-x64_code/       # Extracted backend code (macOS Intel)
│       └── windows_code/       # Extracted backend code (Windows)
└── diffs/
    └── v1.7.2_to_v1.8.0/
        ├── summary.md          # Human-readable summary
        ├── app_code.diff       # Primary diff (mac-arm64)
        ├── app_code_mac-x64.diff   # macOS Intel diff
        └── app_code_windows.diff   # Windows diff
```

> **Note:** By default, only the `dist-electron/` directory (backend code) and `package.json` are retained. Minified frontend bundles (`dist/assets/`) are excluded to save space (~2-5 MB vs ~75 MB per architecture). Configure `retain_directories` in `config.json` to customize.

## Setup

### Option 1: GitHub Actions (Recommended)

The repository includes a workflow that runs automatically:

1. Fork or clone this repository to your GitHub account
2. Go to **Settings → Actions → General**
3. Under "Workflow permissions", enable **"Read and write permissions"**
4. The workflow runs every Sunday at midnight UTC, or trigger manually from the **Actions** tab
5. New releases are automatically committed and pushed to `main`

### Option 2: Local Usage

1. Clone the repository:

   ```bash
   git clone https://github.com/YiYang02/buyingaio-bgtracker-copy.git
   cd buyingaio-bgtracker-copy
   ```

2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. Run once:

   ```bash
   python tracker.py --once
   ```

4. Or run with continuous polling:

   ```bash
   python tracker.py --interval 10080  # Check every week (10080 minutes)
   ```

### CLI Options

| Flag | Description |
|------|-------------|
| `--once` | Run a single check and exit |
| `--interval N` | Poll every N minutes (continuous mode) |
| `--reprocess` | Clear state and reprocess all releases |
| `--config PATH` | Use a custom config file |
| `--keep-binaries` | Keep binaries after extraction (override config) |
| `--regenerate-diffs` | Regenerate all diffs from existing extracted code |

## Configuration

Edit `config.json` to customize behavior:

```json
{
  "repository": "twann503/bgtracker",
  "github_api_base": "https://api.github.com",
  "poll_interval_minutes": 60,
  "releases_dir": "releases",
  "diffs_dir": "diffs",
  "tracked_releases_file": "tracked_releases.json",
  "architectures": [
    { "name": "mac-arm64", "pattern": "BGTracker-mac-arm64.zip", "type": "mac-zip" },
    { "name": "mac-x64", "pattern": "BGTracker-mac-x64.zip", "type": "mac-zip" },
    { "name": "windows", "pattern": "BGTracker-Setup.exe", "type": "windows-nsis" }
  ],
  "primary_architecture": "mac-arm64",
  "retain_directories": ["dist-electron"],
  "diff_include_directories": ["dist-electron"],
  "cleanup": {
    "delete_binary_after_extraction": true,
    "delete_extracted_bundle_after_extraction": true
  }
}
```

### Configuration Options

| Option | Description |
|--------|-------------|
| `architectures` | List of architectures to track with their asset patterns and types |
| `primary_architecture` | Which architecture to use for primary diff file (`app_code.diff`) |
| `retain_directories` | Directories to keep after extraction (default: `["dist-electron"]`). Set to `null` to keep everything |
| `diff_include_directories` | Directories to include in diffs (default: `["dist-electron"]`). Set to `null` to diff everything |
| `cleanup.delete_binary_after_extraction` | Delete the binary (`.zip`/`.exe`) after extraction |
| `cleanup.delete_extracted_bundle_after_extraction` | Delete the extracted bundle (`.app`) after asar extraction |

### Architecture Types

| Type | Description |
|------|-------------|
| `mac-zip` | macOS `.zip` containing `.app` bundle with `Contents/Resources/app.asar` |
| `windows-nsis` | Windows NSIS installer `.exe` (extracted with 7zip) |

### Environment Variables

| Variable | Description |
|----------|-------------|
| `GITHUB_TOKEN` | Optional. Increases GitHub API rate limits from 60 to 5000 requests/hour |

## Storage Efficiency

The lean mode downloads all architectures, extracts only backend code, then cleans up:

| Mode | Per-Version Storage | Notes |
|------|---------------------|-------|
| **Full** | ~1.1 GB | All binaries + extracted apps + full code |
| **All code** | ~225 MB | Full extracted JavaScript (3 archs) |
| **Backend only (default)** | ~6-15 MB | Only `dist-electron/` + `package.json` (3 archs) |
| **Diffs only** | ~50-200 KB | Just the diff files + metadata (no minified bundles) |

By default, minified frontend bundles (`dist/assets/`) are excluded since they're not useful for understanding or porting code changes.

## Viewing Diffs

1. Check [`INDEX.md`](INDEX.md) for an overview of all tracked releases
2. Navigate to `diffs/<old>_to_<new>/summary.md` for a quick summary
3. View the full diff in `diffs/<old>_to_<new>/app_code.diff`
4. Compare platform-specific diffs if needed (`app_code_mac-x64.diff`, `app_code_windows.diff`)

## Programmatic Usage

Use `diff_chain.json` for machine-readable version ordering and `apply_diffs.py` for reconstruction:

```bash
python apply_diffs.py list                          # List versions
python apply_diffs.py chain v1.5.0 v1.8.0           # Show diff chain
python apply_diffs.py reconstruct v1.7.0 ./output   # Reconstruct version
python apply_diffs.py --help                        # All commands
```

## License

This tracking repository is for personal use. The tracked software (BGTracker) is owned by its respective developers.
