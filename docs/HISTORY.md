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
messages, early release evidence removed from the live tree, and retired branch
work were originally archived. The maintainer later deleted the local backup
directory, so complete original-history recovery is no longer guaranteed.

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

## Archive availability

The maintainer requested deletion of
`history-backups/buyingaio-curated-20260916/`, including both Git bundles,
verification mirrors, the mapping file, receipt and operation scripts.
The registry now records `availability: deleted-at-maintainer-request`.

The recovered evidence already committed in this repository is still present.
It is only the selected quarantined subset, not a substitute for the full
original history. Checksums and original commit IDs remain historical records;
they do not guarantee that a recoverable bundle exists.

If another copy is found, verify its checksum and original ref identities
against the registry before using it. Do not rely on GitHub caches as a backup.

## Provenance rules

Historical `producer.git_sha` and companion adoption IDs remain original
identifiers. Consult archive availability before attempting recovery; never rewrite immutable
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
