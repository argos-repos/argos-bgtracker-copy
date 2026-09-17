"""Stable-only, bounded release selection. Capture discovery is not app adoption."""

import re


def stable_version(tag):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", tag or "")
    if not match:
        raise ValueError(f"Expected stable release tag, got {tag!r}")
    return tuple(map(int, match.groups()))


def is_stable(release):
    return (not release.get("draft", False) and not release.get("prerelease", False)
            and re.fullmatch(r"v?\d+\.\d+\.\d+", release.get("tag_name", "")) is not None)


def select_latest(releases, observed=None):
    stable = [item for item in releases if is_stable(item)]
    if observed is not None:
        if not is_stable(observed):
            raise ValueError("GitHub latest must be a stable, published release")
        return observed
    return max(stable, key=lambda item: stable_version(item["tag_name"]), default=None)


def select_predecessor(releases, tag):
    earlier = [item for item in releases if is_stable(item)
               and stable_version(item["tag_name"]) < stable_version(tag)]
    return max(earlier, key=lambda item: stable_version(item["tag_name"]), default=None)


def platform_policy(architectures, primary):
    names = [item["name"] for item in architectures]
    if len(set(names)) != len(names) or not names:
        raise ValueError("Architecture names must be nonempty and unique")
    for item in architectures:
        if type(item.get("required", True)) is not bool:
            raise ValueError("Architecture required must be a boolean")
        if not re.fullmatch(r"[a-z0-9-]+", item["name"]):
            raise ValueError("Unsafe architecture name")
        if "/" in item["pattern"] or "\\" in item["pattern"] or item["pattern"] in {".", ".."}:
            raise ValueError("Asset pattern must be a filename")
    required = sorted(item["name"] for item in architectures if item.get("required", True))
    optional = sorted(set(names) - set(required))
    if primary not in required:
        raise ValueError("The primary snapshot architecture must be required")
    return {"required": required, "optional": optional, "primary": primary}
