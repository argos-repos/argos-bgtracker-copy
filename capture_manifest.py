"""Versioned provenance records. These are evidence inputs, never compatibility approvals."""

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from capture_tools import TOOLS
from release_selection import stable_version

SCHEMA_VERSION = 2
INDEX_SCHEMA_VERSION = 1
USABLE = {"changed", "unchanged"}
DIFF_EXCLUDES = ["node_modules", "*.node", "*.map", "*.woff", "*.woff2", "*.ttf",
                 "*.eot", "*.png", "*.jpg", "*.gif", "*.ico", "*.icns"]


def canonical_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def file_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def upstream_info(repository, release):
    return {
        "repository": repository, "version": release["tag_name"], "tag_name": release["tag_name"],
        "release_id": release.get("id"), "published_at": release.get("published_at"),
        "html_url": release.get("html_url"),
        "assets": [{key: asset.get(key) for key in ("id", "name", "size", "updated_at", "digest")}
                   for asset in sorted(release.get("assets", []), key=lambda asset: asset["name"])],
    }


def verify_asset(path, asset):
    """Verify every supplied official check, including unsupported-digest failure."""
    size = path.stat().st_size
    digest = file_sha256(path)
    if asset.get("size") is not None and size != asset["size"]:
        raise ValueError("Downloaded asset size mismatch")
    expected = asset.get("digest")
    if expected is not None:
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", expected):
            raise ValueError("Unsupported or malformed official asset digest")
        if digest != expected[7:]:
            raise ValueError("Downloaded asset digest mismatch")
    return {"asset_id": asset.get("id"), "asset_name": asset["name"], "size": size, "sha256": digest,
            "size_verified": asset.get("size") is not None, "digest_verified": expected is not None}


def tree_hash(directory):
    """Hash a sorted inventory of relative file names, byte lengths and byte hashes."""
    if directory.is_symlink():
        raise ValueError(f"Symlinks are not supported in evidence trees: {directory}")
    entries = []
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Symlinks are not supported in evidence trees: {path}")
        if path.is_file():
            data = path.read_bytes()
            entries.append({"path": path.relative_to(directory).as_posix(),
                            "size": len(data), "sha256": sha256(data)})
    if not entries:
        raise ValueError(f"Empty evidence tree: {directory}")
    return sha256(canonical_bytes(entries))


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    staging = path.with_suffix(path.suffix + ".pending")
    staging.write_bytes(canonical_bytes(value))
    staging.replace(path)


def publish_immutable_bytes(path, data):
    """Publish complete bytes atomically; a competing/corrupt final is never replaced."""
    def verify_existing():
        if path.is_symlink() or path.read_bytes() != data:
            raise ValueError(f"Immutable evidence integrity failure: {path}")

    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() or path.is_symlink():
        verify_existing()
        return
    staging = path.with_name(f".{path.name}.{uuid.uuid4().hex}.pending")
    try:
        with staging.open("xb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        if staging.read_bytes() != data:
            raise ValueError(f"Staged evidence integrity failure: {staging}")
        try:
            # Same-directory hard linking is atomic and fails if the final exists.
            os.link(staging, path)
        except FileExistsError:
            verify_existing()
    finally:
        staging.unlink(missing_ok=True)


def seal_artifact(root, source):
    """Retain local immutable evidence; optional storage is separate from manifests."""
    is_tree = source.is_dir()
    data = None if is_tree else source.read_bytes()
    digest = tree_hash(source) if is_tree else sha256(data)
    destination = root / "capture-artifacts" / (digest if is_tree else digest + ".diff")
    destination.parent.mkdir(exist_ok=True)
    if destination.exists():
        existing = tree_hash(destination) if is_tree else sha256(destination.read_bytes())
        if existing != digest:
            raise ValueError(f"Evidence integrity failure: {destination}")
    elif is_tree:
        staging = destination.with_suffix(".pending")
        if staging.exists():
            shutil.rmtree(staging)
        shutil.copytree(source, staging)
        if tree_hash(staging) != digest:
            raise ValueError("Evidence changed during capture")
        staging.rename(destination)
    else:
        publish_immutable_bytes(destination, data)
    return {"path": destination.relative_to(root).as_posix(), "sha256": digest,
            "hash_algorithm": "sha256-tree-v1" if is_tree else "sha256",
            "storage": "local"}


def producer_info(root, config):
    def git(*args):
        try:
            result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
            return result.stdout.strip() if result.returncode == 0 else None
        except OSError:
            return None
    def version(command):
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            return "unavailable"
        output = (result.stdout or result.stderr).strip()
        return output.splitlines()[0] if result.returncode == 0 and output else "unavailable"

    return {
        "name": "bgtracker-release-tracker",
        "version": "3",
        "git_sha": git("rev-parse", "HEAD"),
        "dirty": bool(git("status", "--porcelain")),
        "config_sha256": sha256(canonical_bytes(config)),
        "source_sha256": {
            name: sha256((root / name).read_bytes())
            for name in ("tracker.py", "capture_manifest.py", "capture_tools.py", "release_selection.py",
                         "manifest.schema.json", "manifest.v1.schema.json", "capture-status.schema.json",
                         "isolated-capture-index.schema.json", "requirements.txt",
                         "package.json", "package-lock.json")
            if (root / name).is_file()
        },
        "tools": {
            "python": platform.python_version(),
            "node": version(["node", "--version"]),
            "extractor": "@electron/asar@" + TOOLS["asar"][1] + " (local lockfile; no fallback)",
            "beautifier": "js-beautify@" + TOOLS["beautifier"][1] + " (local lockfile)",
            "archive": version([next((cmd for cmd in ("7z", "7za", "7zz") if shutil.which(cmd)), "7z"), "i"]),
            "comparison": version(["diff", "--version"]),
        },
    }


def validate_schema(value, schema, document=None, location="$"):
    """Validate the deliberately small JSON Schema vocabulary used by this project."""
    supported = {"$schema", "$ref", "title", "description", "definitions", "format",
                 "type", "const", "enum", "pattern", "required", "properties",
                 "additionalProperties", "minItems", "items"}
    if set(schema) - supported:
        raise ValueError(f"{location}: unsupported schema vocabulary {sorted(set(schema) - supported)}")
    document = schema if document is None else document
    if "$ref" in schema:
        resolved = document
        for part in schema["$ref"].removeprefix("#/").split("/"):
            resolved = resolved[part]
        return validate_schema(value, resolved, document, location)
    types = {"object": dict, "array": list, "string": str, "integer": int,
             "boolean": bool, "null": type(None)}
    allowed = schema.get("type", [])
    allowed = [allowed] if isinstance(allowed, str) else allowed
    if allowed and not any(type(value) is types[t] for t in allowed):
        raise ValueError(f"{location}: invalid type")
    if "const" in schema and value != schema["const"]:
        raise ValueError(f"{location}: invalid constant")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{location}: invalid enum")
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        raise ValueError(f"{location}: invalid pattern")
    if isinstance(value, dict):
        missing = set(schema.get("required", [])) - value.keys()
        if missing:
            raise ValueError(f"{location}: missing {sorted(missing)}")
        properties = schema.get("properties", {})
        for key, item in value.items():
            child = properties.get(key, schema.get("additionalProperties", {}))
            if child is False:
                raise ValueError(f"{location}: unknown field {key}")
            if isinstance(child, dict):
                validate_schema(item, child, document, f"{location}.{key}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            raise ValueError(f"{location}: too few items")
        for i, item in enumerate(value):
            validate_schema(item, schema.get("items", {}), document, f"{location}[{i}]")


def validate_manifest(manifest):
    revision = manifest.get("schema_version")
    if type(revision) is not int or revision not in {1, SCHEMA_VERSION}:
        raise ValueError("Unsupported capture manifest schema")
    schema = json.loads(Path(__file__).with_name(
        "manifest.v1.schema.json" if revision == 1 else "manifest.schema.json").read_text())
    validate_schema(manifest, schema)
    version = manifest["upstream"]["version"]
    if manifest["upstream"]["tag_name"] != version or not manifest["architectures"]:
        raise ValueError("Release identity and at least one architecture are required")
    required_architectures = set(manifest["architectures"])
    if revision == 2:
        policy = manifest["platform_policy"]
        required_architectures = set(policy["required"])
        optional = set(policy["optional"])
        if (len(required_architectures) != len(policy["required"]) or len(optional) != len(policy["optional"])
                or required_architectures & optional or required_architectures | optional != set(manifest["architectures"])
                or policy["primary"] not in required_architectures):
            raise ValueError("Invalid required/optional platform partition")
        predecessor = manifest["predecessor"]
        if predecessor:
            previous = predecessor["upstream"]
            if (previous["tag_name"] != previous["version"]
                    or previous["repository"] != manifest["upstream"]["repository"]
                    or stable_version(previous["version"]) >= stable_version(version)
                    or set(predecessor["architectures"]) != set(manifest["architectures"])):
                raise ValueError("Invalid predecessor identity/platforms")
            for extraction in predecessor["architectures"].values():
                validate_extraction(extraction, previous)
    expected = []
    for arch, stages in manifest["architectures"].items():
        if arch in required_architectures:
            expected.extend((f"architectures.{arch}.extraction", f"architectures.{arch}.comparison"))
        comparison = stages["comparison"]
        if comparison["to_version"] != version:
            raise ValueError("Comparison version mismatch")
        if comparison["status"] in USABLE and (not comparison["from_version"] or not comparison["artifact"]):
            raise ValueError("Usable comparison requires predecessor and evidence")
        if (comparison["status"] in USABLE) != bool(comparison["artifact"]):
            raise ValueError("Comparison status/evidence mismatch")
        if revision == 2:
            validate_extraction(stages["extraction"], manifest["upstream"])
            validate_comparison(comparison)
            if comparison["status"] in USABLE:
                predecessor = manifest["predecessor"]
                if (stages["extraction"]["status"] != "available" or not predecessor
                        or predecessor["upstream"]["version"] != comparison["from_version"]
                        or predecessor["architectures"][arch]["status"] != "available"):
                    raise ValueError("Usable comparison requires verified extraction inputs")
    expected += ["snapshots.raw", "snapshots.beautified"]
    if manifest["completeness"]["required_stages"] != sorted(expected):
        raise ValueError("Required stages do not match platform policy and snapshots")
    for snapshot in manifest["snapshots"].values():
        if snapshot["status"] == "available" and (snapshot["version"] != version or not snapshot["artifact"]):
            raise ValueError("Available snapshot requires matching version and evidence")
        if (snapshot["status"] == "available") != bool(snapshot["artifact"]):
            raise ValueError("Snapshot status/evidence mismatch")
        if revision == 2 and snapshot["artifact"]:
            if snapshot["artifact"]["hash_algorithm"] != "sha256-tree-v1":
                raise ValueError("Snapshot evidence must be a tree")
            if manifest["architectures"][manifest["platform_policy"]["primary"]]["extraction"]["status"] != "available":
                raise ValueError("Snapshot requires available primary extraction")
    for architecture, comparison in manifest["last_usable_comparisons"].items():
        if architecture not in manifest["architectures"] or comparison["status"] not in USABLE or not comparison["artifact"]:
            raise ValueError("Invalid last usable comparison")
        if revision == 2:
            validate_comparison(comparison)
            if stable_version(comparison["to_version"]) > stable_version(version):
                raise ValueError("Last usable comparison cannot come from the future")
    artifacts = [s["artifact"] for s in manifest["snapshots"].values()]
    artifacts += [s["comparison"]["artifact"] for s in manifest["architectures"].values()]
    artifacts += [s["artifact"] for s in manifest["last_usable_comparisons"].values()]
    if revision == 2:
        artifacts += [s["extraction"]["artifact"] for s in manifest["architectures"].values()]
        if manifest["predecessor"]:
            artifacts += [s["artifact"] for s in manifest["predecessor"]["architectures"].values()]
    for artifact in filter(None, artifacts):
        suffix = ".diff" if artifact["hash_algorithm"] == "sha256" else ""
        if artifact["path"] != f"capture-artifacts/{artifact['sha256']}{suffix}":
            raise ValueError("Artifact path/hash mismatch")
    actual_complete = all(
        item["extraction"]["status"] == "available" and item["comparison"]["status"] in USABLE
        for arch, item in manifest["architectures"].items() if arch in required_architectures
    ) and all(s["status"] == "available" for s in manifest["snapshots"].values())
    if actual_complete != manifest["completeness"]["complete"]:
        raise ValueError("Incorrect completeness claim")
    return manifest


def validate_comparison(comparison):
    usable = comparison["status"] in USABLE
    if usable:
        if comparison["reason"] is not None:
            raise ValueError("Usable comparison cannot carry a failure reason")
        if stable_version(comparison["from_version"]) >= stable_version(comparison["to_version"]):
            raise ValueError("Comparison must advance a stable version")
        artifact = comparison["artifact"]
        if artifact["hash_algorithm"] != "sha256":
            raise ValueError("Comparison evidence must be a file")
        if (comparison["status"] == "unchanged") != (artifact["sha256"] == sha256(b"")):
            raise ValueError("Comparison status/hash mismatch")


def validate_extraction(stage, upstream):
    available = stage["status"] == "available"
    if available != bool(stage["artifact"]) or available != bool(stage["verification"]):
        raise ValueError("Extraction status/evidence mismatch")
    if not available:
        if not stage["reason"]:
            raise ValueError("Unavailable extraction requires an explicit reason")
        return
    if stage["reason"] is not None:
        raise ValueError("Available extraction cannot carry a failure reason")
    if stage["artifact"]["hash_algorithm"] != "sha256-tree-v1":
        raise ValueError("Extraction evidence must be a tree")
    verified = stage["verification"]
    assets = [asset for asset in upstream["assets"]
              if asset["name"] == verified["asset_name"] and asset["id"] == verified["asset_id"]]
    if len(assets) != 1 or verified["size"] < 0:
        raise ValueError("Extraction requires unique upstream asset identity")
    asset = assets[0]
    if (verified["size_verified"] != (asset["size"] is not None)
            or verified["digest_verified"] != (asset["digest"] is not None)
            or (asset["size"] is not None and verified["size"] != asset["size"])
            or (asset["digest"] is not None and "sha256:" + verified["sha256"] != asset["digest"])):
        raise ValueError("Extraction official asset verification mismatch")


def load_manifest(root, reference):
    path = root / reference["path"]
    if path.resolve().is_relative_to(root.resolve()) is False:
        raise ValueError("Manifest path escapes repository")
    data = path.read_bytes()
    if sha256(data) != reference["sha256"] or path.stem != reference["sha256"]:
        raise ValueError("Manifest integrity failure")
    manifest = json.loads(data)
    expected_path = f"manifests/{manifest['upstream']['version']}/{reference['sha256']}.json"
    if reference["path"] != expected_path:
        raise ValueError("Manifest path/version mismatch")
    if data != canonical_bytes(manifest):
        raise ValueError("Manifest is not canonical")
    return validate_manifest(manifest)


def publish_manifest(root, manifest, *, isolated=False):
    validate_manifest(manifest)
    data = canonical_bytes(manifest)
    digest = sha256(data)
    path = root / "manifests" / manifest["upstream"]["version"] / f"{digest}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    publish_immutable_bytes(path, data)
    reference = {"path": path.relative_to(root).as_posix(), "sha256": digest}
    index_path = root / ("isolated-capture-index.json" if isolated else "capture-index.json")
    index = json.loads(index_path.read_text()) if index_path.exists() else {"schema_version": 1, "captures": {}}
    version = manifest["upstream"]["version"]
    if isolated:
        validate_isolated_index(root, index)
        references = index["captures"].setdefault(version, [])
        if reference not in references:
            references.append(reference)
    else:
        index["captures"][version] = reference
    atomic_json(index_path, index)
    return reference


def validate_isolated_index(root, index):
    schema = json.loads(Path(__file__).with_name("isolated-capture-index.schema.json").read_text())
    validate_schema(index, schema)
    for version, references in index["captures"].items():
        stable_version(version)
        if len({reference["sha256"] for reference in references}) != len(references):
            raise ValueError("Duplicate isolated capture reference")
        for reference in references:
            if load_manifest(root, reference)["upstream"]["version"] != version:
                raise ValueError("Isolated capture index version mismatch")


def manifest_artifacts(manifest):
    artifacts = [stage["artifact"] for stage in manifest["snapshots"].values()]
    artifacts += [stage["comparison"]["artifact"] for stage in manifest["architectures"].values()]
    artifacts += [stage["artifact"] for stage in manifest["last_usable_comparisons"].values()]
    if manifest["schema_version"] == 2:
        artifacts += [stage["extraction"]["artifact"] for stage in manifest["architectures"].values()]
        if manifest["predecessor"]:
            artifacts += [stage["artifact"] for stage in manifest["predecessor"]["architectures"].values()]
    return [artifact for artifact in artifacts if artifact]


def verify_artifacts(root, manifest):
    for artifact in manifest_artifacts(manifest):
        path = root / artifact["path"]
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"Artifact path escapes repository or is a symlink: {path}")
        digest = tree_hash(path) if artifact["hash_algorithm"] == "sha256-tree-v1" else file_sha256(path)
        if digest != artifact["sha256"]:
            raise ValueError(f"Artifact integrity failure: {path}")
    for name, stage in manifest["snapshots"].items():
        if stage["status"] == "available":
            metadata = json.loads((root / stage["artifact"]["path"] / "version.json").read_text())
            if metadata.get("version") != stage["version"]:
                raise ValueError("Snapshot artifact version mismatch")
            if name == "beautified" and metadata.get("transformation") != "beautified":
                raise ValueError("Snapshot artifact was not successfully beautified")


def verify_repository(root, require_artifacts=False):
    schema = json.loads(Path(__file__).with_name("manifest.schema.json").read_text())
    if schema["properties"]["schema_version"]["const"] != SCHEMA_VERSION:
        raise ValueError("Producer/schema version mismatch")
    index_path = root / "capture-index.json"
    if index_path.exists():
        index = json.loads(index_path.read_text())
        if index["schema_version"] != INDEX_SCHEMA_VERSION:
            raise ValueError("Unsupported capture index schema")
        for version, reference in index["captures"].items():
            if load_manifest(root, reference)["upstream"]["version"] != version:
                raise ValueError("Capture index version mismatch")
    isolated_index = root / "isolated-capture-index.json"
    if isolated_index.exists():
        validate_isolated_index(root, json.loads(isolated_index.read_text()))
    for path in (root / "manifests").glob("*/*.json"):
        manifest = load_manifest(root, {"path": path.relative_to(root).as_posix(), "sha256": path.stem})
        if require_artifacts:
            verify_artifacts(root, manifest)
    status_path = root / "capture-status.json"
    if status_path.exists():
        status = json.loads(status_path.read_text())
        status_schema = json.loads(Path(__file__).with_name("capture-status.schema.json").read_text())
        validate_schema(status, status_schema)
        if status["latest_observed"]:
            validate_schema(status["latest_observed"], schema["definitions"]["upstream"], schema)
        for name in ("latest_captured", "latest_attempt"):
            if status[name]:
                manifest = load_manifest(root, status[name]["manifest"])
                if manifest["upstream"]["version"] != status[name]["version"]:
                    raise ValueError("Capture status version mismatch")
                complete = manifest["completeness"]["complete"]
                if (name == "latest_captured" and not complete) or (name == "latest_attempt" and status[name]["complete"] != complete):
                    raise ValueError("Capture status completeness mismatch")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-artifacts", action="store_true", help="Also verify all referenced local evidence bytes")
    args = parser.parse_args()
    verify_repository(Path(__file__).parent.resolve(), require_artifacts=args.require_artifacts)
    print("Manifest schema, canonical bytes and index integrity verified (no compatibility claim).")
