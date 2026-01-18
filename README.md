# BGTracker Release Tracker

[![Track BGTracker Releases](https://github.com/YiYang02/buyingaio-bgtracker-copy/actions/workflows/track-releases.yml/badge.svg)](https://github.com/YiYang02/buyingaio-bgtracker-copy/actions/workflows/track-releases.yml)

Automated tracking of [twann503/bgtracker](https://github.com/twann503/bgtracker) releases with version-to-version code diffs.

<!-- STATUS:START - Do not remove or modify this section -->
## 📊 Status

| Metric | Value |
|--------|-------|
| **Total Releases Tracked** | 8 |
| **Latest Version** | [v1.8.1](releases/v1.8.1/) |
| **Latest Release Date** | 2026-01-12 |
| **Last Checked** | 2026-01-18 00:16 UTC |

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
│       ├── mac-arm64_code/     # Extracted asar (macOS ARM)
│       ├── mac-x64_code/       # Extracted asar (macOS Intel)
│       └── windows_code/       # Extracted asar (Windows)
└── diffs/
    └── v1.7.2_to_v1.8.0/
        ├── summary.md          # Human-readable summary
        ├── app_code.diff       # Primary diff (mac-arm64)
        ├── app_code_mac-x64.diff   # macOS Intel diff
        └── app_code_windows.diff   # Windows diff
```

> **Note:** Binaries and extracted bundles are automatically deleted after code extraction. Only the JavaScript source code directories are retained.

## Setup

### Option 1: GitHub Actions (Recommended)

The repository includes a workflow that runs automatically:

1. Fork or clone this repository to your GitHub account
2. Go to **Settings → Actions → General**
3. Under "Workflow permissions", enable **"Allow GitHub Actions to create and approve pull requests"**
4. The workflow runs every Sunday at midnight UTC, or trigger manually from the **Actions** tab
5. Review and merge the auto-generated PRs when new releases are detected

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

The lean mode downloads all architectures but cleans up after extraction:

| Mode | Per-Version Storage | Notes |
|------|---------------------|-------|
| **Full (old)** | ~1.1 GB | All binaries + extracted apps + code |
| **Lean (new)** | ~225 MB | Only extracted JavaScript code (3 archs) |
| **Diffs only** | ~2-5 MB | Just the diff files + metadata |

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
