# BGTracker Release Tracker

[![Track BGTracker Releases](https://github.com/YiYang02/buyingaio-bgtracker-copy/actions/workflows/track-releases.yml/badge.svg)](https://github.com/YiYang02/buyingaio-bgtracker-copy/actions/workflows/track-releases.yml)

Automated tracking of [twann503/bgtracker](https://github.com/twann503/bgtracker) releases with version-to-version code diffs.

<!-- STATUS:START - Do not remove or modify this section -->
## 📊 Status

| Metric | Value |
|--------|-------|
| **Total Releases Tracked** | 40 |
| **Latest Version** | [v1.65.3](releases/v1.65.3/) |
| **Latest Release Date** | 2026-08-23 |
| **Last Checked** | 2026-08-30 03:00 UTC |

👉 See [INDEX.md](INDEX.md) for the full release list and diffs.
<!-- STATUS:END -->

## Features

- **Automated Tracking** — GitHub Actions checks for new releases weekly (Sundays at midnight UTC)
- **Multi-Architecture** — Extracts code from macOS (arm64/x64), Windows, and Linux (.deb) binaries
- **Lean Mode** — Downloads binaries, extracts code, then deletes binaries to save space
- **Code Extraction** — Extracts JavaScript source from Electron `.asar` archives
- **Diff Generation** — Generates unified diffs between consecutive versions
- **Frontend Snapshot** — Keeps the latest version's `dist/` (frontend bundles) in `current_frontend/` with an auto-beautified copy in `current_frontend_beautified/`
- **Index Maintenance** — Auto-updates `INDEX.md` and `README.md` with release status

## Prerequisites

- **Python 3.9+**
- **Node.js 16+** (required for `npx @electron/asar` to extract app bundles and `npx js-beautify` for frontend beautification)
- **7zip** (required for Windows `.exe` and Linux `.deb` extraction)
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
├── current_frontend/           # Latest version's raw dist/ (auto-generated)
│   ├── index.html
│   ├── assets/                 # Minified JS/CSS bundles
│   └── version.json            # Which release this came from
├── current_frontend_beautified/ # Beautified copy of dist/ (auto-generated)
│   ├── index.html
│   ├── assets/                 # Beautified JS/CSS
│   └── version.json
├── releases/
│   └── v1.8.0/
│       ├── metadata.json       # Release metadata
│       ├── mac-arm64_code/     # Extracted code (macOS ARM, gitignored)
│       │   ├── dist-electron/  # Backend JavaScript (human-readable)
│       │   ├── dist/           # Frontend bundles (minified)
│       │   └── package.json    # Dependencies
│       ├── mac-x64_code/       # Extracted code (macOS Intel, gitignored)
│       ├── windows_code/       # Extracted code (Windows, gitignored)
│       └── linux_code/         # Extracted code (Linux, gitignored)
└── diffs/
    └── v1.7.2_to_v1.8.0/
        ├── summary.md          # Human-readable summary
        ├── app_code.diff       # Primary diff (mac-arm64)
        ├── app_code_mac-x64.diff   # macOS Intel diff
        ├── app_code_windows.diff   # Windows diff
        └── app_code_linux.diff     # Linux diff
```

> **Note:** The `dist-electron/` (backend) and `dist/` (frontend) directories are extracted from each release but only committed as diffs (backend) and as a latest-version snapshot (frontend). Per-version `*_code/` directories are gitignored. The `current_frontend/` directory always contains the most recent version's frontend bundles, with a beautified copy in `current_frontend_beautified/` for easier reverse engineering.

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
    { "name": "windows", "pattern": "BGTracker-Setup.exe", "type": "windows-nsis" },
    { "name": "linux", "pattern": "BGTracker-linux-amd64.deb", "type": "linux-deb" }
  ],
  "primary_architecture": "mac-arm64",
  "retain_directories": ["dist-electron", "dist"],
  "diff_include_directories": ["dist-electron"],
  "frontend_source_dir": "dist",
  "frontend_snapshot_dir": "current_frontend",
  "frontend_beautified_dir": "current_frontend_beautified",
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
| `retain_directories` | Directories to keep after extraction (default: `["dist-electron", "dist"]`). Set to `null` to keep everything |
| `diff_include_directories` | Directories to include in diffs (default: `["dist-electron"]`). Set to `null` to diff everything |
| `frontend_source_dir` | Subdirectory inside extracted asar to use for frontend snapshot (default: `"dist"`) |
| `frontend_snapshot_dir` | Output directory for raw frontend snapshot (default: `"current_frontend"`) |
| `frontend_beautified_dir` | Output directory for beautified frontend snapshot (default: `"current_frontend_beautified"`) |
| `cleanup.delete_binary_after_extraction` | Delete the binary (`.zip`/`.exe`) after extraction |
| `cleanup.delete_extracted_bundle_after_extraction` | Delete the extracted bundle (`.app`) after asar extraction |

### Architecture Types

| Type | Description |
|------|-------------|
| `mac-zip` | macOS `.zip` containing `.app` bundle with `Contents/Resources/app.asar` |
| `windows-nsis` | Windows NSIS installer `.exe` (extracted with 7zip) |
| `linux-deb` | Linux Debian package `.deb` — `ar` archive whose `data.tar.*` contains `opt/<App>/resources/app.asar` (extracted with 7zip) |

### Environment Variables

| Variable | Description |
|----------|-------------|
| `GITHUB_TOKEN` | Optional. Increases GitHub API rate limits from 60 to 5000 requests/hour |

## Storage Efficiency

The lean mode downloads all architectures, extracts backend + frontend code, then cleans up:

| Mode | Per-Version Storage | Notes |
|------|---------------------|-------|
| **Full** | ~1.1 GB | All binaries + extracted apps + full code |
| **All code** | ~225 MB | Full extracted JavaScript (3 archs) |
| **Backend + frontend (default)** | ~7-16 MB | `dist-electron/` + `dist/` + `package.json` (3 archs) |
| **Diffs only** | ~50-200 KB | Just the diff files + metadata |

The `current_frontend/` and `current_frontend_beautified/` directories add ~1-2 MB total and are overwritten with each new release (not accumulated).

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
