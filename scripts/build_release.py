"""Build and validate a reproducible integration ZIP without publishing it."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "ampio"


def build(output: Path) -> dict:
    """Include runtime assets, validate imports, and exclude interpreter artifacts."""
    files = {
        path.relative_to(COMPONENT).as_posix(): path.read_bytes()
        for path in sorted(COMPONENT.rglob("*"))
        if path.is_file()
        and not path.is_symlink()
        and "__pycache__" not in path.parts
        and not path.name.startswith(".")
        and path.name != "config.yaml"
        and path.suffix not in (".pyc", ".pyo", ".zip")
    }
    required = {
        "manifest.json",
        "__init__.py",
        "config_flow.py",
        "panel_features.py",
        "frontend/ampio-panel.js",
        "frontend/ampio-panel.css",
        "frontend/branding.mjs",
        "brand/icon.png",
        "brand/icon.svg",
        "translations/en.json",
        "translations/pl.json",
    }
    if not required <= files.keys():
        message = f"Missing runtime files: {sorted(required - files.keys())}"
        raise ValueError(message)
    for name, content in files.items():
        if name.endswith(".py"):
            ast.parse(content, filename=name)
        elif name.endswith(".json"):
            json.loads(content)
        elif name.endswith((".mjs", ".js")):
            for reference in re.findall(
                r'(?:from|import)\s*["\'](\.[^"\']+)["\']', content.decode()
            ):
                target = Path(name).parent / reference.split("?", 1)[0]
                if target.as_posix() not in files:
                    message = f"Missing JavaScript dependency: {name} -> {target}"
                    raise ValueError(message)
    manifest = json.loads(files["manifest.json"])
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for name, content in files.items():
            info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content)
    return {
        "file": str(output),
        "version": manifest["version"],
        "requirements": manifest["requirements"],
        "files": len(files),
        "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    print(json.dumps(build(parser.parse_args().output), indent=2))  # noqa: T201
