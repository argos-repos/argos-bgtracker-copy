# Quarantined legacy evidence

**Status: `legacy-unverified`; baseline verification required.**

`backfill-20260419/` preserves nine previously missing platform patches and their
three original summaries, byte-for-byte, from the retired
`feat/backfill-v1.41.1-v1.50.0-diff` branch:

| Transition | Recovered platforms |
| --- | --- |
| v1.9.0 → v1.9.1 | mac-arm64, mac-x64, windows |
| v1.9.3 → v1.10.0 | mac-arm64, mac-x64, windows |
| v1.41.1 → v1.50.0 | mac-arm64, mac-x64, windows |

The [registry](../recovered-evidence.json) records original commits, the private
original-history bundle's identity, source-to-recovery paths, byte lengths,
SHA-256 and Git blob SHA-1 identities, structural observations, and all ten
branch paths deliberately not recovered.
The scoped `.gitattributes` disables Git newline conversion and whitespace
cleanup checks only for raw artifacts, including the summaries' original mixed
line endings. Their original whitespace is evidence, not first-party source to
reformat; changing it would invalidate the recorded hashes. Normal source and
documentation outside the raw artifact subtree retain their usual checks.

## Verification limits

All nine patches decode as UTF-8 and contain paired version/platform headers,
non-package changes, and hunks with matching line counts. These are structural
checks only. There are **no source baselines in this repository**: no patch was
applied, and faithful reconstruction of upstream releases is unproven.
Compatibility, completeness, semantic accuracy, and encoding fidelity are not
established by these checks.

Each original summary's added/removed counts match its mac-arm64 patch, but its
file count omits one header pair: **1 versus 2**, **25 versus 26**, and **4 versus
5**, respectively. The observed counts include `package.json`. The original
changed-file labels also retain trailing double quotes. These discrepancies
remain in the original bytes and are recorded in the registry. Summary totals
must not be treated as aggregate or Windows-specific counts.

The v1.7.1 → v1.7.2 edits change headers and remove newline markers without new
changed content. The v1.41.0 → v1.41.1 macOS edits are header-only; its Windows
edit additionally introduces mojibake in one unchanged context line, not new
added/removed lines. Their summaries differ only in timestamps/line endings.
These eight artifacts were not copied. Neither were the obsolete tracker and
workflow edits. The complete branch was archived at recovery time, but the
maintainer subsequently deleted the local bundle directory. The selected
quarantined files remain available here; full branch recovery is not guaranteed.

## Quarantine boundary

- This directory is **not active `diffs/`**, a verified reconstruction input, or
  an approved application update.
- Do not add these paths to `tracked_releases.json`, `diff_chain.json`, or
  immutable capture manifests, or claim existing captures have been repaired.
- Original absolute Windows paths and command preambles are historical data,
  not filesystem destinations or commands to run.
- Do not execute embedded content, download vendor binaries, or apply these
  patches to a runtime as part of evidence inspection.
- Any future promotion requires separate source-baseline verification and
  explicit review. Preserve these raw artifacts rather than rewriting them.

Run the existing offline test runner from the repository root:

```sh
python3 -m pytest -q test_recovered_evidence.py
```

The verifier reads bytes and parses metadata only. It needs neither old Git
objects nor access to the private bundle and does not execute patch content.
