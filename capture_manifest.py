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

SCHEMA_VERSION = 1
USABLE = {"changed", "unchanged"}
DIFF_EXCLUDES = ["node_modules", "*.node", "*.map", "*.woff", "*.woff2", "*.ttf",
                 "*.eot", "*.png", "*.jpg", "*.gif", "*.ico", "*.icns"]


def canonical_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def tree_hash(directory):
    """Hash a sorted inventory of relative file names, byte lengths and byte hashes."""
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
    return {
        "name": "bgtracker-release-tracker",
        "version": "2",
        "git_sha": git("rev-parse", "HEAD"),
        "dirty": bool(git("status", "--porcelain")),
        "config_sha256": sha256(canonical_bytes(config)),
        "source_sha256": {
            name: sha256((root / name).read_bytes())
            for name in ("tracker.py", "capture_manifest.py", "manifest.schema.json", "requirements.txt")
            if (root / name).is_file()
        },
        "tools": {
            "python": platform.python_version(),
            "extractor": "npx @electron/asar; fallback npx asar (versions not pinned)",
            "beautifier": "npx js-beautify (version not pinned)",
            "comparison": "system diff -ruN",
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
    schema = json.loads(Path(__file__).with_name("manifest.schema.json").read_text())
    validate_schema(manifest, schema)
    version = manifest["upstream"]["version"]
    if manifest["upstream"]["tag_name"] != version or not manifest["architectures"]:
        raise ValueError("Release identity and at least one architecture are required")
    expected = []
    for arch, stages in manifest["architectures"].items():
        expected.extend((f"architectures.{arch}.extraction", f"architectures.{arch}.comparison"))
        comparison = stages["comparison"]
        if comparison["to_version"] != version:
            raise ValueError("Comparison version mismatch")
        if comparison["status"] in USABLE and (not comparison["from_version"] or not comparison["artifact"]):
            raise ValueError("Usable comparison requires predecessor and evidence")
        if (comparison["status"] in USABLE) != bool(comparison["artifact"]):
            raise ValueError("Comparison status/evidence mismatch")
    expected += ["snapshots.raw", "snapshots.beautified"]
    if manifest["completeness"]["required_stages"] != sorted(expected):
        raise ValueError("Required stages do not cover every architecture and snapshot")
    for snapshot in manifest["snapshots"].values():
        if snapshot["status"] == "available" and (snapshot["version"] != version or not snapshot["artifact"]):
            raise ValueError("Available snapshot requires matching version and evidence")
        if (snapshot["status"] == "available") != bool(snapshot["artifact"]):
            raise ValueError("Snapshot status/evidence mismatch")
    for architecture, comparison in manifest["last_usable_comparisons"].items():
        if architecture not in manifest["architectures"] or comparison["status"] not in USABLE or not comparison["artifact"]:
            raise ValueError("Invalid last usable comparison")
    artifacts = [s["artifact"] for s in manifest["snapshots"].values()]
    artifacts += [s["comparison"]["artifact"] for s in manifest["architectures"].values()]
    artifacts += [s["artifact"] for s in manifest["last_usable_comparisons"].values()]
    for artifact in filter(None, artifacts):
        suffix = ".diff" if artifact["hash_algorithm"] == "sha256" else ""
        if artifact["path"] != f"capture-artifacts/{artifact['sha256']}{suffix}":
            raise ValueError("Artifact path/hash mismatch")
    actual_complete = all(
        item["extraction"]["status"] == "available" and item["comparison"]["status"] in USABLE
        for item in manifest["architectures"].values()
    ) and all(s["status"] == "available" for s in manifest["snapshots"].values())
    if actual_complete != manifest["completeness"]["complete"]:
        raise ValueError("Incorrect completeness claim")
    return manifest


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


def publish_manifest(root, manifest):
    validate_manifest(manifest)
    data = canonical_bytes(manifest)
    digest = sha256(data)
    path = root / "manifests" / manifest["upstream"]["version"] / f"{digest}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    publish_immutable_bytes(path, data)
    reference = {"path": path.relative_to(root).as_posix(), "sha256": digest}
    index_path = root / "capture-index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {"schema_version": 1, "captures": {}}
    index["captures"][manifest["upstream"]["version"]] = reference
    atomic_json(index_path, index)
    return reference


def verify_repository(root):
    schema = json.loads(Path(__file__).with_name("manifest.schema.json").read_text())
    if schema["properties"]["schema_version"]["const"] != SCHEMA_VERSION:
        raise ValueError("Producer/schema version mismatch")
    index_path = root / "capture-index.json"
    if index_path.exists():
        index = json.loads(index_path.read_text())
        if index["schema_version"] != SCHEMA_VERSION:
            raise ValueError("Unsupported capture index schema")
        for version, reference in index["captures"].items():
            if load_manifest(root, reference)["upstream"]["version"] != version:
                raise ValueError("Capture index version mismatch")
    for path in (root / "manifests").glob("*/*.json"):
        load_manifest(root, {"path": path.relative_to(root).as_posix(), "sha256": path.stem})


if __name__ == "__main__":
    verify_repository(Path(__file__).parent.resolve())
    print("Manifest schema, canonical bytes and index integrity verified (no compatibility claim).")
