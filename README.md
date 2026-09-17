# BGTracker Release Tracker

[![Track BGTracker Releases](https://github.com/YiYang02/buyingaio-bgtracker-copy/actions/workflows/track-releases.yml/badge.svg)](https://github.com/YiYang02/buyingaio-bgtracker-copy/actions/workflows/track-releases.yml)

Research/provenance tracking of [twann503/bgtracker](https://github.com/twann503/bgtracker) releases with version-to-version code diffs. BuyingAIO owns and maintains its application source separately. This repository supplies **review inputs, not automatic application replacements or verified compatibility**.

<!-- STATUS:START - Do not remove or modify this section -->
## 📊 Status

| Metric | Value |
|--------|-------|
| **Total Releases Tracked** | 40 |
| **Latest Version** | [v1.65.3](releases/v1.65.3/) |
| **Latest Release Date** | 2026-08-23 |
| **Last Checked** | 2026-09-13 02:35 UTC |

👉 See [INDEX.md](INDEX.md) for the full release list and diffs.
<!-- STATUS:END -->

**Check freshness:** the committed **Last Checked**, INDEX **Last Updated**, and
`tracked_releases.json.last_check` record the last check retained in Git,
not necessarily the latest run or the publication time. See the
[Actions run log and publication summary](https://github.com/YiYang02/buyingaio-bgtracker-copy/actions/workflows/track-releases.yml)
for the latest attempt and its outcome. Failed runs remain visible in Actions.

The tracker still updates local check timestamps. Before publishing, `publication.py`
compares HEAD with the Git index and skips a commit only when there are no staged
changes or every change is a recognized generated heartbeat: the README status
section's **Last Checked**, the INDEX header's **Last Updated**, or the state
file's top-level `last_check`. JSON is compared semantically without that field;
other Markdown bytes are preserved. Missing/malformed fields, unrecognized
changes, and changes to versions, evidence, manifests, schemas, or source are
never discarded as heartbeats, even when timestamps change alongside them.
The ephemeral Actions runner need not commit a no-change check; its publication
summary records the decision and current UTC observation time instead.
Same-version repairs receive capture-refresh titles rather than an empty
“new release” message.

See [repository history and recovery provenance](docs/HISTORY.md) for the curated
milestones and the boundary between historical evidence and current publication.

## Features

- **Automated Tracking** — GitHub Actions checks for new releases weekly (Sundays at midnight UTC)
- **Multi-Architecture** — Extracts code from macOS (arm64/x64), Windows, and Linux (.deb) binaries
- **Lean Mode** — Downloads binaries, extracts code, then deletes binaries to save space
- **Code Extraction** — Extracts JavaScript source from Electron `.asar` archives
- **Diff Generation** — Recovers required predecessor extraction on fresh runners; reports each platform as changed, unchanged, unavailable, or failed
- **Frontend Snapshot** — Keeps the latest successfully captured frontend in `current_frontend/` and a coherent beautified/raw-fallback copy in `current_frontend_beautified/`
- **Capture Manifests** — Immutable, schema-versioned provenance and completeness records; incomplete latest captures are retried
- **Index Maintenance** — Auto-updates `INDEX.md` and `README.md` with release status

## Prerequisites

- **Python 3.9+** (CI uses 3.11)
- **Node.js** compatible with the selected `@electron/asar` and `js-beautify` versions. The existing `npx` paths resolve unpinned tools; successful extraction/beautification is not reproducible-build verification.
- **7zip** (required for Windows `.exe` and Linux `.deb` extraction)
  - macOS: `brew install p7zip`
  - Linux: `apt install p7zip-full`

## Repository Structure

```
├── config.json                 # Configuration settings
├── tracker.py                  # Main tracking script
├── publication.py              # Offline staged-change gate and capture-refresh titles
├── apply_diffs.py              # Utility for programmatic diff application
├── tracked_releases.json       # State file (auto-generated)
├── diff_chain.json             # Ordered version chain (auto-generated)
├── diff_chain.schema.json      # JSON Schema for diff_chain.json
├── capture_manifest.py         # Canonical hashing, validation, immutable publication
├── manifest.schema.json        # Producer manifest v1 interface
├── capture-index.json          # Generated mutable version → latest manifest reference
├── manifests/<version>/<sha256>.json # Generated immutable metadata-only captures
├── capture-artifacts/          # Local content-addressed evidence (gitignored)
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

> **Current limitations:** Existing snapshots are v1.65.3, and the last two historical comparison directories contain summaries only. Those summaries do **not** prove unchanged code or complete comparisons. Per-version `*_code/` directories and the reconstruction baseline are gitignored and absent on fresh checkout. Historical metadata is not retroactively certified. No existing release artifacts or state were regenerated by this implementation.

`current_frontend*/version.json` identifies the actual captured version, which may lag the latest release after extraction failure. A matching version alone is insufficient: both snapshots require explicit success in the current capture attempt, so missing/empty frontend input on a same-tag retry cannot reuse stale snapshots as available. Raw fallback is labeled `transformation: "raw-fallback"` and does not count as successful beautification. Snapshot pairs are staged together and rolled back on handled errors; an interrupted filesystem transaction leaving `.previous` directories requires inspection/restoration before retry.

## Setup

### Option 1: GitHub Actions (Recommended)

The repository includes a workflow that runs automatically:

1. Fork or clone this repository to your GitHub account
2. Go to **Settings → Actions → General**
3. Under "Workflow permissions", enable **"Read and write permissions"**
4. The workflow runs every Sunday at midnight UTC, or trigger manually from the **Actions** tab
5. Meaningful capture changes, including same-version repairs, are committed and pushed to `main`; heartbeat-only checks stay in Actions logs/summary

The existing scheduled capture workflow writes only this tracker repository. PR CI and scheduled runs discover the root offline pytest regressions first, including publication and recovered-evidence checks. Concurrency and artifact-storage/review opt-ins are unchanged; this gate neither enables the disabled metadata-only workflow nor changes repository variables. It does not dispatch into, download into, or replace the companion application.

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
| `--reprocess` | Explicitly clear legacy tracking state and reprocess all releases (potentially large downloads); immutable manifests remain |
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

New captures also retain content-addressed evidence locally in `capture-artifacts/`. This grows over time and is **gitignored**, not guaranteed present in a checkout. Setting repository variable `STORE_CAPTURE_ARTIFACTS=true` opts into a 30-day GitHub Actions artifact upload; first review authorization, access, retention, and rights. No external storage is configured by default. Restoring authorized predecessor code or binary assets can reduce downloads, but cached extraction identities must match the release/asset metadata. Missing prerequisites or unavailable assets remain explicit incomplete stages.

Manifests describe availability **at capture time**, not permanent artifact hosting. A complete capture means all configured architectures extracted and compared and both matching snapshots were produced. It does not mean patches were reconstructed/tested, vendor assets are signed/authentic, dependencies are safe, or BuyingAIO is compatible.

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
python apply_diffs.py reconstruct v1.7.0 ./output   # Backend-only, needs restored baseline and every patch
python apply_diffs.py --help                        # All commands
```

Reconstruction copies only declared diff directories plus `package.json`, with the same exclusions as generation. With the checked-in configuration this is **backend-only** (`dist-electron`), never a full application; stale baseline `dist/` is not copied. Missing baselines, missing/unavailable comparisons, corrupt evidence, patch failures, and unsupported paths fail explicitly. If local evidence storage is absent, a tracked diff can restore it for application only when its bytes match the recorded hash. Legacy nonempty patches may be applied without provenance verification; legacy empty files are not accepted as evidence of unchanged code. Even `--dry-run` checks input availability but does not verify patch application. `verify` compares only the declared filtered scope and fails if target source is unavailable.

Intentionally truncated zero-byte target files are preserved. Only explicit deletion headers (`/dev/null`, or legacy `diff -N` epoch metadata) authorize removal; header-like text inside a hunk is not deletion metadata.

## Manifest handoff contract (v1)

`capture-index.json` contains:

```json
{"schema_version":1,"captures":{"vX.Y.Z":{"path":"manifests/vX.Y.Z/<sha256>.json","sha256":"<sha256>"}}}
```

The index is a discovery hint, **not an approval or immutable lock**. The companion should pin a reviewed manifest path/hash and tracker git revision in its own integration lock, record source-owned patches/tests in its own ledger, and reject unsupported schemas or failed hash validation.

Manifest contents are defined by [`manifest.schema.json`](manifest.schema.json):

- `upstream`: repository, version/tag, release ID, publish time, release URL, and stable asset metadata (nullable IDs/digests are explicitly unknown).
- `producer`: capture checkout git SHA, dirty flag, script/config hashes, Python/tool information. The git SHA is the checkout before generated-output commits, not the later commit containing the manifest.
- `architectures.<name>.extraction`: `available`, `unavailable`, or `failed`; `comparison`: `changed`, `unchanged`, `unavailable`, or `failed`, predecessor/target, reason, and immutable artifact reference. An empty patch is usable only with a successful `unchanged` stage.
- `snapshots.raw` and `.beautified`: actual `version`, status/reason, and artifact reference. Older snapshots never count toward a new release's completeness.
- `last_usable_comparisons`: latest successful comparison known from manifests through this release, per architecture. Absent entries are unknown; legacy summary-only history is not promoted to evidence.
- `completeness`: exact required stage paths and aggregate boolean. No predecessor, any unavailable/failed stage, or beautification fallback means incomplete.
- `compatibility`: always `{"status":"unverified","requires_review":true}`.
- `reconstruction`: scope, included directories, exclusions, `baseline_required:true`, `verified:false`.

**Integrity:** manifests use UTF-8 JSON with sorted keys, compact separators, unescaped Unicode, and one trailing LF (`canonical_bytes`). The filename and index digest are SHA256 of these exact bytes. Retry attempts never overwrite an older manifest; identical content produces the same reference. Diffs omit runner paths and file timestamps. No capture-time clock is injected into snapshot metadata.

Manifest and file-artifact bytes are written, flushed, and verified in same-directory staging files before atomic, no-overwrite hard-link publication. Interrupted writes never expose partial final digest files. Existing corrupt final evidence is rejected rather than silently replaced; publication requires a filesystem supporting local hard links.

Artifacts have `{path, sha256, hash_algorithm, storage:"local"}`. `sha256` hashes file bytes. `sha256-tree-v1` hashes canonical JSON of a path-sorted array of `{path, size, sha256}` for **every regular file**, including `version.json`, using POSIX-relative paths, byte sizes, and file-byte SHA256. File mtimes/directories are omitted; symlinks are rejected. Recompute this digest after any authorized artifact restoration. A hash proves content identity, not authenticity, ownership, or compatibility.

**Retries:** newest incomplete or previously legacy/unmanifested captures are retried when they remain the newest known release. Changed release IDs, asset metadata, or configuration also trigger a fresh attempt for the newest capture. Required predecessors always pass through identity-aware extraction/cache validation, even when code directories already contain bytes, without being added as new releases or updating frontend aliases. Missing predecessor metadata or unsuccessful identity validation prevents a usable capture comparison. Historical incomplete captures are not automatically redownloaded. `--regenerate-diffs` is local-only comparison work and invalidates tracked completeness; it does not rewrite immutable capture records.

**Opt-in proposal:** after review and committing an actual capture, set repository variable `ENABLE_REVIEW_HANDOFF=true` and manually run **Propose reviewed upstream handoff** with its path and SHA256. It validates the metadata, then creates/updates a draft review issue in **this tracker repository**, idempotent by digest. It does not approve compatibility, copy vendor code, dispatch to the companion, or publish application artifacts. The companion owns its notification consumer, integration decisions, and tests. No remote action is needed for local development.

## Offline validation

```bash
python -m pytest -q --basetemp=.pytest-work
python capture_manifest.py
```

Tests use offline fixtures, disable network/`npx`, and cover recovery, stage truthfulness, failures/retries, schema/hash consistency, snapshot coherence, reconstruction scope, and conservative heartbeat suppression. `python publication.py` inspects already-staged changes without staging, committing, or contacting a remote; it does not inspect unstaged/untracked content. Install pytest only if the existing runner is missing. The validator checks committed manifests/index without downloads and makes no compatibility claim.

## License

The tracked software (BGTracker) is owned by its respective developers. Capture/extraction, retention, redistribution, and reverse engineering may be restricted by applicable licenses, terms, and law. Repository visibility is not permission to redistribute vendor bundles or incorporate vendor code into BuyingAIO. Retain only authorized research artifacts and metadata, review rights before enabling storage/notifications, and implement the companion using its own maintained source. This repository grants no additional rights in upstream software.
