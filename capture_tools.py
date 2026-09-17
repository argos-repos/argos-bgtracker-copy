"""Locked, local extraction/formatting tools; never execute upstream application code."""

import json
from pathlib import Path

TOOLS = {"asar": ("@electron/asar", "3.4.1"), "beautifier": ("js-beautify", "1.15.4")}


def tool_command(name, root=None):
    root = Path(__file__).parent if root is None else root
    package, version = TOOLS[name]
    directory = root / "node_modules" / package
    metadata = json.loads((directory / "package.json").read_text())
    if metadata["version"] != version:
        raise ValueError(f"{package} must be {version}; run npm ci --ignore-scripts")
    binary = "asar" if name == "asar" else "js-beautify"
    script = metadata["bin"][binary] if isinstance(metadata["bin"], dict) else metadata["bin"]
    return ["node", str((directory / script).resolve())]
