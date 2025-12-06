# BGTracker Release Tracker

[![Track BGTracker Releases](https://github.com/YOUR_USERNAME/buyingaio-bgtracker-copy/actions/workflows/track-releases.yml/badge.svg)](https://github.com/YOUR_USERNAME/buyingaio-bgtracker-copy/actions/workflows/track-releases.yml)

Automated tracking of [twann503/bgtracker](https://github.com/twann503/bgtracker) releases with version-to-version diffs.

## Features

- **Automatic Polling**: GitHub Actions runs hourly to check for new releases
- **Source Code Tracking**: Downloads and stores source code for each release
- **Diff Generation**: Generates diffs between consecutive versions
- **Asset Tracking**: Records metadata for all architectures (mac-arm64, mac-x64, windows)
- **Master Index**: Maintains an index of all releases and diffs

## Repository Structure

```
├── config.json              # Configuration settings
├── tracker.py               # Main tracking script
├── tracked_releases.json    # State file (auto-generated)
├── INDEX.md                 # Master index of releases (auto-generated)
├── releases/
│   └── v1.4.8/
│       ├── metadata.json    # Release metadata
│       ├── source.zip       # Downloaded source archive
│       └── source/          # Extracted source code
└── diffs/
    └── v1.4.7_to_v1.4.8/
        ├── summary.md       # Human-readable summary
        └── changes.diff     # Full diff file
```

## Setup

### Local Usage

1. Clone this repository:
   ```bash
   git clone https://github.com/YOUR_USERNAME/buyingaio-bgtracker-copy.git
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
   python tracker.py --interval 60  # Check every 60 minutes
   ```

### GitHub Actions (Automated)

The repository includes a GitHub Actions workflow that:
- Runs once a week (every Sunday at midnight UTC)
- Can be triggered manually via the Actions tab
- Creates a Pull Request when new releases are detected (never pushes directly to main)

To enable:
1. Fork/push this repository to GitHub
2. The workflow will start running automatically on schedule
3. Review and merge PRs when new releases are tracked
4. Check the Actions tab for status

### Configuration

Edit `config.json` to customize:

```json
{
  "repository": "twann503/bgtracker",
  "poll_interval_minutes": 60,
  "releases_dir": "releases",
  "diffs_dir": "diffs",
  "architectures": [
    {"name": "mac-arm64", "pattern": "BGTracker-mac-arm64.zip"},
    {"name": "mac-x64", "pattern": "BGTracker-mac-x64.zip"},
    {"name": "windows", "pattern": "BGTracker-Setup.exe"}
  ]
}
```

### Environment Variables

- `GITHUB_TOKEN`: Optional, but recommended for higher API rate limits

## Viewing Diffs

After running the tracker:

1. Check `INDEX.md` for an overview of all tracked releases
2. Navigate to `diffs/` to see version-to-version changes
3. Each diff folder contains:
   - `summary.md` - Quick stats and changed files list
   - `changes.diff` - Full unified diff

## Example Output

### INDEX.md Preview

| Version | Published | Assets | Diff from Previous |
|---------|-----------|--------|-------------------|
| v1.4.8 | 2025-12-05 | mac-arm64, mac-x64, windows | [View Diff](diffs/v1.4.7_to_v1.4.8/summary.md) |
| v1.4.6 | 2025-12-02 | mac-arm64, mac-x64, windows | [View Diff](diffs/v1.4.5_to_v1.4.6/summary.md) |

### Diff Summary Example

```markdown
# Diff Summary: v1.4.7 → v1.4.8

**Generated:** 2025-12-06T10:30:00

## Statistics
- **Files Changed:** 12
- **Lines Added:** 156
- **Lines Removed:** 43

## Changed Files
- `src/main/index.js`
- `src/renderer/components/Orders.vue`
...
```

## License

This tracking repository is for personal use. The tracked software (BGTracker) is owned by its respective developers.

