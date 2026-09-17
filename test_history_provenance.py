import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def test_curated_milestones_preserve_original_endpoint_identity():
    record = json.loads((ROOT / "history-provenance.json").read_text())
    assert record["repository"] == "buyingaioorg/buyingaio-bgtracker-copy"
    assert record["historyPolicy"] == "curated-milestones-main-only"
    assert len(record["milestones"]) == 3
    assert record["milestones"][-1]["originalCommit"] == record["originalMain"]
    assert record["milestones"][-1]["tree"] == record["originalTree"]
    assert record["milestones"][-1]["curatedCommit"] == record["curatedBaseline"]
    for milestone in record["milestones"]:
        for field in ("originalCommit", "curatedCommit", "tree"):
            assert re.fullmatch(r"[0-9a-f]{40}", milestone[field])
    archive = record["archive"]
    assert archive["file"] == "buyingaio-bgtracker-copy-original.bundle"
    assert re.fullmatch(r"[0-9a-f]{64}", archive["sha256"])
    assert archive["publishedMainRef"] == "refs/remotes/origin/main"
    assert archive["fullMetadataPreserved"] is True
    assert archive["availability"] == "deleted-at-maintainer-request"
    assert "main" not in record["archivedBranches"]


def test_unmerged_backfill_head_is_retained_in_archive_metadata():
    record = json.loads((ROOT / "history-provenance.json").read_text())
    assert record["archivedBranches"]["feat/backfill-v1.41.1-v1.50.0-diff"] == (
        "1b22adf5eb17f852de7cd6480bd88819df789f5d"
    )
    assert record["archive"]["storage"] == "private-maintainer-managed-offline-bundle"


def test_ci_does_not_target_a_retired_topic_branch():
    workflow = (ROOT / ".github/workflows/tests.yml").read_text()
    assert "branches: [main]" in workflow
    assert "feat/reliable-upstream-handoff" not in workflow
