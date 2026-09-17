# Repository history conventions

- `main` is the only long-lived branch. Use short-lived, focused topic branches
  and remove them after merging.
- Separate first-party implementation from generated capture evidence. Squash
  temporary fixups/formatting follow-ups before publication; avoid duplicate
  capture branches and empty "new release" commits.
- A heartbeat-only check belongs in Actions logs/summary, not a new Git commit.
  Never suppress a meaningful evidence, version, manifest, schema, or source
  change just because timestamps changed with it.
- Preserve raw evidence bytes and original producer/adoption identifiers.
  The original local archive was deleted at the maintainer's request; consult
  availability in `history-provenance.json` and do not promise recovery.
  Never rewrite immutable manifests to insert new curated Git SHAs.
- Quarantined recovered evidence is not a verified reconstruction input or an
  approved application update. Never import old tracker runtime code as part
  of an evidence recovery.
- Do not reconnect the pre-curation graph or routinely force-push `main`.
  Further history replacement requires explicit scope and verified backups.
- Run the existing offline pytest and manifest-validation commands before
  publishing changes. Do not run live captures as a side effect of history work.
