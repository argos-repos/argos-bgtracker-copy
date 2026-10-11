# BGTracker Release Tracker

[![Track BGTracker Releases](https://github.com/buyingaioorg/buyingaio-bgtracker-copy/actions/workflows/track-releases.yml/badge.svg)](https://github.com/buyingaioorg/buyingaio-bgtracker-copy/actions/workflows/track-releases.yml)

Research/provenance tracking of [twann503/bgtracker](https://github.com/twann503/bgtracker) releases with version-to-version code diffs. BuyingAIO maintains its application source separately in [buyingaioorg/buyingaio-bgtracker-comp](https://github.com/buyingaioorg/buyingaio-bgtracker-comp) (private). This repository supplies **review inputs, not automatic application replacements or verified compatibility**.

<!-- STATUS:START - Do not remove or modify this section -->
## 📊 Status

| Metric | Value |
|--------|-------|
| **Total Releases Tracked** | 42 |
| **Latest Version** | [v1.66.2](releases/v1.66.2/) |
| **Latest Release Date** | 2026-10-07 |
| **Latest Observed Stable** | v1.66.2 |
| **Latest Required Capture Complete** | v1.66.2 |
| **Latest Adopted by Application** | External app-owned ledger; not asserted here |
| **Application Compatibility** | Unverified |
| **Last Checked** | 2026-10-11 03:23 UTC |

👉 See [INDEX.md](INDEX.md) for the full release list and diffs.
<!-- STATUS:END -->

**Check freshness:** the committed **Last Checked**, INDEX **Last Updated**, and
`tracked_releases.json.last_check` record the last check retained in Git,
not necessarily the latest run or the publication time. See the
[Actions run log and publication summary](https://github.com/buyingaioorg/buyingaio-bgtracker-copy/actions/workflows/track-releases.yml)
for the latest attempt and its outcome. Failed runs remain visible in Actions.

The tracker still updates local check timestamps. Before publishing, `publication.py`
compares HEAD with the Git index and skips a commit only when there are no staged
changes or every change is a recognized generated heartbeat: the README status
section's **Last Checked**, the INDEX header's **Last Updated**, or the state
file's top-level `last_check`. JSON is compared semantically without that field;
other Markdown bytes are preserved. Missing/malformed fields, unrecognized
changes, and changes to versions, evidence, manifests, schemas, or source are
never discarded as heartbeats, even when timestamps change alongside them.
Both legacy and current rendered layouts are recognized strictly. The current
observed/captured/adopted/compatibility rows and required/optional policy paragraph
remain substantive comparison data; only their existing clock fields are ignored.
The ephemeral Actions runner need not commit a no-change check; its publication
summary records the decision and current UTC observation time instead.
Same-version repairs receive capture-refresh titles rather than an empty
“new release” message.

See [repository history and recovery provenance](docs/HISTORY.md) for the curated
milestones, current archive availability, and the boundary between historical
evidence and current publication. Retained reference IDs and checksums do not
guarantee recoverability; the original backup was deleted at the maintainer's request.

## Features

- **Automated Tracking** — GitHub Actions checks for new releases weekly (Sundays at midnight UTC)
- **Explicit Platform Policy** — macOS arm64/x64 and Windows are required; Linux remains an optional observation, including historical evidence
- **Bounded Stable Selection** — Captures only GitHub's latest stable release plus one predecessor; isolated exact-tag captures never update current aliases
- **Lean Mode** — Downloads binaries, extracts code, then deletes binaries to save space
- **Code Extraction** — Extracts JavaScript source from Electron `.asar` archives
- **Diff Generation** — Recovers required predecessor extraction on fresh runners; reports each platform as changed, unchanged, unavailable, or failed
- **Frontend Snapshot** — Keeps the latest successfully captured frontend in `current_frontend/` and a coherent beautified/raw-fallback copy in `current_frontend_beautified/`
- **Capture Manifests** — Immutable v2 records with verified download metadata, extracted-tree hashes, predecessor inputs, and required-platform completeness; v1 remains readable without rewriting historical bytes
- **Index Maintenance** — Auto-updates `INDEX.md` and `README.md` with release status

## Prerequisites

- **Python 3.9+** (CI uses 3.11)
- **Node.js 20+** (CI uses 22.1.0). `package-lock.json` locks `@electron/asar@3.4.1`, `js-beautify@1.15.4`, and their transitive dependencies. Install with `npm ci --ignore-scripts --no-audit --no-fund`. No `npx` network resolution or alternate extractor fallback occurs during capture.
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
├── manifest.schema.json        # Producer manifest v2 interface
├── manifest.v1.schema.json     # Read-only legacy v1 contract
├── capture-status.schema.json  # Observed/captured/adopted discovery status v1
├── capture-status.json         # Generated mutable status; adoption is always external
├── release_selection.py        # Stable-only selection and required/optional policy
├── capture_tools.py            # Locked local tool commands; never starts the vendor app
├── package-lock.json           # Exact first-party capture-tool dependency graph
├── capture-index.json          # Generated mutable version → latest manifest reference
├── isolated-capture-index.schema.json # Separate non-default reference-list contract v1
├── isolated-capture-index.json  # Generated version → ordered list of isolated references
├── isolated-capture-work/       # Isolated extraction/diff workspace (gitignored)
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

> **Current limitations:** `current_frontend*/version.json` records each snapshot's captured version; a version label alone does **not** prove a complete capture or application backend parity. Historical summary-only comparisons do not prove unchanged code. Per-version `*_code/` directories, content-addressed artifacts, and the reconstruction baseline are gitignored and absent on fresh checkout. Historical metadata is not retroactively certified. Implementation changes do not recapture releases or certify application adoption.

At implementation time, the official v1.65.3 release publishes macOS arm64/x64 ZIPs
and a Windows installer, but no Linux `.deb`. The v2 policy therefore records Linux
as `unavailable / asset_missing`, rather than making the required macOS/Windows
capture perpetually incomplete. An optional platform is not a supported-platform or
compatibility promise.

`current_frontend*/version.json` identifies the actual captured version, which may lag the latest release after extraction failure. A matching version alone is insufficient: both snapshots require explicit success in the current capture attempt, so missing/empty frontend input on a same-tag retry cannot reuse stale snapshots as available. Raw fallback is labeled `transformation: "raw-fallback"` and does not count as successful beautification. Snapshot pairs are staged together and rolled back on handled errors; an interrupted filesystem transaction leaving `.previous` directories requires inspection/restoration before retry.
Legacy extracted-code presence alone no longer triggers an unverified alias
backfill; a fresh identity-validated capture must populate missing aliases.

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
   git clone https://github.com/buyingaioorg/buyingaio-bgtracker-copy.git
   cd buyingaio-bgtracker-copy
   ```

2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   npm ci --ignore-scripts --no-audit --no-fund
   ```

3. Run once:

   ```bash
   python tracker.py --once --latest-only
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
| `--latest-only` | Default: latest stable release and at most one predecessor, never historical bulk capture |
| `--expect-latest TAG` | Stop before asset downloads if the latest endpoint no longer matches this exact stable tag |
| `--predecessor TAG` | Use this exact older stable release as comparison input; only two release metadata requests |
| `--capture-version TAG` | Isolated exact stable capture; publishes only a non-default reference, never modifies shared tracking, default capture index, frontend aliases, release metadata/diffs, or discovery status. Without `--predecessor`, captures baseline inputs only |
| `--architectures A,B` | Capture-only architecture subset for isolated captures; selected platforms become required, first becomes primary. Repository-wide policy and publication mappings are unchanged |
| `--force-capture` | Explicitly retry selected capture even if required stages already completed |
| `--reprocess` | Deprecated alias for `--force-capture`; no longer clears history or downloads historical releases |
| `--config PATH` | Use a custom config file |
| `--keep-binaries` | Keep binaries after extraction (override config) |
| `--regenerate-diffs` | Regenerate all diffs from existing extracted code |

### Bounded latest and migration inputs

After the implementation has been committed/reachable, these are the bounded
acquisition commands (not run as part of implementation validation):

```bash
# Authoritative latest, with exactly v1.65.5 as predecessor.
# Downloads only published configured assets for the two versions.
python tracker.py --once --latest-only --expect-latest v1.65.6 --predecessor v1.65.5
python capture_manifest.py --require-artifacts

# Isolated old baseline for source-owned three-way review; one asset only.
python tracker.py --once --capture-version v1.50.2 --architectures mac-arm64
python capture_manifest.py --require-artifacts
```

The first command checks the **current** `/releases/latest` result and stops before
downloads if it is no longer v1.65.6. To select
that exact pair regardless of a future upstream release, use
`--capture-version v1.65.6 --predecessor v1.65.5`; isolated captures intentionally
leave current aliases untouched and therefore are not complete snapshot captures.
The baseline command publishes an intentionally **incomplete release manifest**
(no predecessor comparisons or current snapshots), while retaining verified,
content-addressed extraction inputs. It exits successfully only when all requested
baseline extractions succeeded. It neither traverses v1.50.1 nor changes latest
observed/captured status. Its working trees, metadata, and optional comparisons live
under gitignored `isolated-capture-work/`, not the shared release/diff directories.
It does not replace a richer historical tracked record or default manifest—even
when capturing the same version with a smaller architecture subset.
The latest manifest's `predecessor` object seals the
v1.65.2 input trees and official metadata; it does not pretend v1.65.2 underwent its
own frontend/comparison capture.

**Retrieve isolated baseline evidence:** `isolated-capture-index.json` has its own
schema v1 and stores `captures[version]` as an ordered list of distinct immutable
`{path, sha256}` references. Default `capture-index.json` still stores one active
reference per version and is never changed by an isolated capture. References
append without removing earlier ones; repeating an identical manifest is a no-op.
For the first bounded baseline capture above:

```python
import json
from pathlib import Path
from capture_manifest import load_manifest, verify_artifacts

root = Path.cwd()
references = json.loads((root / "isolated-capture-index.json").read_text())["captures"]["v1.50.2"]
reference = references[-1]  # Most recently added distinct isolated manifest.
manifest = load_manifest(root, reference)
assert set(manifest["architectures"]) == {"mac-arm64"}
stage = manifest["architectures"]["mac-arm64"]["extraction"]
assert stage["status"] == "available"
verify_artifacts(root, manifest)
baseline_tree = root / stage["artifact"]["path"]
print(reference, baseline_tree / "dist-electron")
```

When several isolated profiles exist for a version, inspect their platform policy,
upstream identity, and predecessor before selecting/pinning a reference. The
programmatic `ReleaseTracker.run_once()` return value also supplies the exact
attempt's reference as `results[0]["capture"]`; do not infer it from the default
tracked-release record. Neither index approves application compatibility.

`--once` latest mode exits nonzero when required readiness is incomplete, even
though it preserves truthful failure evidence. The scheduled workflow validates
and publishes meaningful available evidence, then marks the run failed; it never
converts that failure into a green readiness claim.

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
  "release_selection": {"mode": "latest", "max_metadata_pages": 2},
  "architectures": [
    { "name": "mac-arm64", "pattern": "BGTracker-mac-arm64.zip", "type": "mac-zip", "required": true },
    { "name": "mac-x64", "pattern": "BGTracker-mac-x64.zip", "type": "mac-zip", "required": true },
    { "name": "windows", "pattern": "BGTracker-Setup.exe", "type": "windows-nsis", "required": true },
    { "name": "linux", "pattern": "BGTracker-linux-amd64.deb", "type": "linux-deb", "required": false }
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
| `architectures` | Unique platform names, exact asset filenames/types, and `required` boolean. Omitted `required` defaults to true for old configurations; the primary architecture must be required |
| `release_selection.max_metadata_pages` | Bound on release-list metadata requests, 1–10 pages of 100 (default 2), in addition to `/latest`. Chooses the highest earlier stable version in that window. Specify `--predecessor` when an exact pair is required |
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

The lean mode downloads published configured assets for at most the target and one
predecessor, extracts backend + frontend code, then cleans up:

| Mode | Per-Version Storage | Notes |
|------|---------------------|-------|
| **Full** | ~1.1 GB | All binaries + extracted apps + full code |
| **All code** | ~225 MB | Full extracted JavaScript (3 archs) |
| **Backend + frontend (default)** | ~7-16 MB | `dist-electron/` + `dist/` + `package.json` (3 archs) |
| **Diffs only** | ~50-200 KB | Just the diff files + metadata |

The `current_frontend/` and `current_frontend_beautified/` directories add ~1-2 MB total and are overwritten with each new release (not accumulated).

New captures also retain content-addressed evidence locally in `capture-artifacts/`, including the target **and predecessor's extracted trees**. This grows over time and is **gitignored**, not guaranteed present in a checkout. Setting repository variable `STORE_CAPTURE_ARTIFACTS=true` opts into a 30-day GitHub Actions artifact upload; first review authorization, access, retention, and rights. No external storage is configured by default. Cached extraction identities must match the release/asset metadata, extraction-tool lock hash, retention policy, and current extracted-tree hash. Legacy/unverified or tampered caches are not trusted. Required missing/failed inputs remain incomplete; optional absence remains visible without blocking required completeness.

Manifests describe availability **at capture time**, not permanent artifact hosting.
In **v2**, complete means every explicitly **required** platform extracted and
compared, and both matching snapshots were produced. **v1 retains its original
all-configured-platforms meaning**. Neither means patches were reconstructed/tested,
vendor assets are signed/authentic, dependencies are safe, or the companion app
has full backend feature/behavior parity.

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

## Manifest handoff contract (v2, with v1 read compatibility)

`capture-index.json` contains:

```json
{"schema_version":1,"captures":{"vX.Y.Z":{"path":"manifests/vX.Y.Z/<sha256>.json","sha256":"<sha256>"}}}
```

The index remains **schema v1**; it indexes both manifest v1 and v2 references.
It is a discovery hint, **not an approval or immutable lock**. The companion should
pin a reviewed manifest path/hash and tracker git revision in its own integration
lock, record source-owned patches/tests in its own ledger, and reject unsupported
schemas or failed hash validation. Raw v1 manifest bytes and producer identifiers
are never upgraded in place; the original contract is in `manifest.v1.schema.json`.
Isolated exact captures use the separate `isolated-capture-index.schema.json`
contract and do not promote their references into this default index.

Manifest contents are defined by [`manifest.schema.json`](manifest.schema.json):

- `upstream`: repository, version/tag, release ID, publish time, release URL, and stable asset metadata (nullable IDs/digests are explicitly unknown).
- `producer`: capture checkout git SHA, dirty flag, script/config/lockfile hashes, actual Python/Node/7zip/diff versions and pinned extraction/beautification tools. The git SHA is the checkout before generated-output commits, not the later commit containing the manifest. A locked parser/formatter does not establish reproducible vendor builds.
- `platform_policy`: disjoint, exhaustive `required`/`optional` architecture lists, and required `primary`.
- `architectures.<name>.extraction`: `available`, `unavailable`, or `failed`, reason, immutable extracted-tree artifact, and download `verification` (asset ID/name, observed byte size/SHA256, `size_verified`, `digest_verified`). An available extraction requires evidence bound to an upstream asset. Every supplied official size and SHA256 digest is checked **before extraction**, including cached binaries. Unsupported/malformed digests fail; missing upstream checks are explicitly false rather than invented.
- `architectures.<name>.comparison`: `changed`, `unchanged`, `unavailable`, or `failed`, predecessor/target, reason, and immutable artifact reference. A usable comparison requires both extraction inputs. An empty patch is usable only with `unchanged` and the empty-file SHA256.
- `predecessor`: null, or official `upstream` metadata and per-architecture verified extraction stages/artifacts. This retains bounded predecessor review inputs without moving aliases or traversing its own predecessor.
- `snapshots.raw` and `.beautified`: actual `version`, status/reason, and artifact reference. Older snapshots never count toward a new release's completeness.
- `last_usable_comparisons`: latest successful comparison known from manifests through this release, per architecture. Absent entries are unknown; legacy summary-only history is not promoted to evidence.
- `completeness`: exact required platform stage paths plus both snapshot paths, and aggregate boolean. No predecessor, any unavailable/failed **required** stage, or beautification fallback means incomplete. Optional stages remain explicit and are not compatibility approvals.
- `compatibility`: always `{"status":"unverified","requires_review":true}`.
- `reconstruction`: scope, included directories, exclusions, `baseline_required:true`, `verified:false`.

**Integrity:** manifests use UTF-8 JSON with sorted keys, compact separators, unescaped Unicode, and one trailing LF (`canonical_bytes`). The filename and index digest are SHA256 of these exact bytes. Retry attempts never overwrite an older manifest; identical content produces the same reference. Diffs omit runner paths and file timestamps. No capture-time clock is injected into snapshot metadata.

Manifest and file-artifact bytes are written, flushed, and verified in same-directory staging files before atomic, no-overwrite hard-link publication. Interrupted writes never expose partial final digest files. Existing corrupt final evidence is rejected rather than silently replaced; publication requires a filesystem supporting local hard links.

Artifacts have `{path, sha256, hash_algorithm, storage:"local"}`. `sha256` hashes file bytes. `sha256-tree-v1` hashes canonical JSON of a path-sorted array of `{path, size, sha256}` for **every regular file**, including `version.json`, using POSIX-relative paths, byte sizes, and file-byte SHA256. File mtimes/directories are omitted; symlinks are rejected. Recompute this digest after any authorized artifact restoration. A hash proves content identity, not authenticity, ownership, or compatibility.

**Discovery:** `capture-status.json` (schema v1) separates `latest_observed`
(official upstream identity), `latest_attempt` (manifest reference and completeness),
and `latest_captured` (most recent required-complete manifest). `latest_adopted`
is always `{"status":"external","version":null}`: only the application's reviewed
ledger may declare adoption. Compatibility stays `unverified`. A same-tag asset
replacement can make observed identity differ from the last complete capture.
Consumers must compare the **full upstream identity**, not just version strings,
and inspect the current attempt, policy, and immutable manifest. Discovery has no
timestamp heartbeat of its own. A lower upstream latest is observed but is not
captured over newer known evidence; prereleases/drafts are never auto-selected.

**Retries:** only the newest selected incomplete or legacy/unmanifested capture is
retried. Completed required platforms plus optional Linux absence/failure do not
trigger another capture, snapshot refresh, or download. Changed upstream identities,
including newly published optional assets, predecessor metadata, or configuration
trigger a fresh attempt. Required-stage failures retry on subsequent polls; valid
identity/tree caches avoid redownloading completed platforms. Use `--force-capture`
for an explicit same-input repair (including after tool/source changes). The
predecessor is always identity-validated before comparison. Historical releases
are never downloaded merely because they are untracked. `--regenerate-diffs` is
local-only comparison work and invalidates tracked completeness without rewriting
immutable records. Recovered Linux comparisons remain in `last_usable_comparisons`
when available; absence is never promoted to `unchanged`.
Extraction tree hashing, identity publication, and immutable extraction-artifact
publication are scoped per platform: an optional Linux integrity failure remains
a Linux failure instead of discarding successful required macOS/Windows stages.

**Opt-in proposal:** after review and committing an actual capture, set repository variable `ENABLE_REVIEW_HANDOFF=true` and manually run **Propose reviewed upstream handoff** with its path and SHA256. It validates the metadata, then creates/updates a draft review issue in **this tracker repository**, idempotent by digest. It does not approve compatibility, copy vendor code, dispatch to the companion, or publish application artifacts. The companion owns its notification consumer, integration decisions, and tests. No remote action is needed for local development.

## Offline validation

```bash
python -m pytest -q --basetemp=.pytest-work
python capture_manifest.py
# Optional only when all locally referenced authorized evidence is present:
python capture_manifest.py --require-artifacts
```

Tests use offline synthetic fixtures, disable network and capture-tool execution,
and cover optional Linux/required failures, bounded stable selection, checksum
rejection, v1 read compatibility, stage/hash consistency, tool provenance, snapshot
coherence, reconstruction scope, and conservative heartbeat suppression.
`python publication.py` inspects already-staged changes without staging, committing,
or contacting a remote; it does not inspect unstaged/untracked content. Install
pytest only if the existing runner is missing. The validator checks manifests,
both reference indexes, and discovery status without downloads. `--require-artifacts` additionally
rehashes every referenced local artifact, failing on missing/corrupt bytes. Neither
mode makes any application compatibility claim. Extraction only runs locked archive
parsers/formatters and system archive/diff tools, never vendor Electron, vendor
backend modules, account APIs, or user databases.

## License

The tracked software (BGTracker) is owned by its respective developers. Capture/extraction, retention, redistribution, and reverse engineering may be restricted by applicable licenses, terms, and law. Repository visibility is not permission to redistribute vendor bundles or incorporate vendor code into CooksAIO. Retain only authorized research artifacts and metadata, review rights before enabling storage/notifications, and implement the companion using its own maintained source. This repository grants no additional rights in upstream software.
