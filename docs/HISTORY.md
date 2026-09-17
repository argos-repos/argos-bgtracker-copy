# Curated tracker history and evidence recovery

`main` retains three meaningful snapshot milestones:

| Milestone | Original endpoint |
| --- | --- |
| Multi-platform release evidence archive | `fa146c1` (January 2026) |
| Frontend snapshots and captures through v1.65.3 | `a697a2e` (August 2026) |
| Reliable capture metadata and review-only handoff | `2312486` (September 2026) |

These commits reuse the exact original endpoint trees. The final history-only
baseline exactly matches the original published tree. Noise suppression,
provenance documentation, and quarantined backfill recovery are separate
forward changes; old runtime code is not merged during recovery.

`history-provenance.json` records original/curated milestone IDs, tree IDs,
retired branch heads, and the original bundle checksum. Original authorship,
messages, early release evidence removed from the live tree, and all retired
branch work remain in the external archive.

## Backfill branch

The retired `feat/backfill-v1.41.1-v1.50.0-diff` branch contained two unmerged
commits with useful historical patch sets. Selected evidence is retained in
`recovered-evidence/`, with its source identities and integrity information in
`recovered-evidence.json`.

Recovery preserves legacy bytes; it does not prove those patches reconstruct
upstream software. The files remain quarantined outside active `diffs/` and
do not change `diff_chain.json`, tracked release state, snapshot evidence, or
compatibility status. Missing source baselines must be obtained and verified
before promoting any recovered patch into an active reconstruction path.

## External archive

The maintainer's private `history-backups/buyingaio-curated-20260916/`
directory contains:

- `buyingaio-bgtracker-copy-original.bundle`
- `cleanup-plan.json`, including the full original commit-group mapping

Verify the bundle against the SHA256 in `history-provenance.json`, then run
`git bundle verify` from an initialized repository. Retain a second secure
owner-managed copy, not a bundle committed into this repo.

Inspect old published main in a separate empty recovery repo:

```sh
git init tracker-history-recovery
git -C tracker-history-recovery fetch /secure/path/buyingaio-bgtracker-copy-original.bundle \
  refs/remotes/origin/main:refs/heads/archived-main
git -C tracker-history-recovery switch archived-main
```

Other retired refs are recorded in the registry and retained under their
original `refs/remotes/origin/` names in the bundle.

## Provenance rules

Historical `producer.git_sha` and companion adoption IDs remain original
identifiers. Resolve them through the archive; never rewrite immutable
manifests to substitute new milestone SHAs. Future captures naturally record
the current curated producer commit.

Curated snapshot authorship does not replace original code attribution.
GitHub may retain old PR refs/cached commit pages even after active branch
history is replaced.

## Branches and existing clones

`main` is the only long-lived branch. Use focused, short-lived branches and
remove them after merging. Keep implementation changes separate from capture
evidence, and keep heartbeat-only checks in Actions logs instead of commits.

Back up local work before resynchronizing. Prefer a fresh clone:

```sh
git clone https://github.com/buyingaioorg/buyingaio-bgtracker-copy.git buyingaio-bgtracker-copy-clean
```

Do not merge the archived graph into the new main or use
`--allow-unrelated-histories`. Reapply only genuinely new, reviewed work.
