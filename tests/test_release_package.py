"""Keep local configuration out of distributable integration packages."""

import shutil
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts import build_release


def test_local_configuration_does_not_change_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Produce identical archives with and without ignored local YAML."""
    component = tmp_path / "ampio"
    shutil.copytree(
        build_release.COMPONENT,
        component,
        ignore=shutil.ignore_patterns("__pycache__", "config.yaml"),
    )
    monkeypatch.setattr(build_release, "COMPONENT", component)
    clean = tmp_path / "clean.zip"
    local = tmp_path / "local.zip"
    build_release.build(clean)
    (component / "config.yaml").write_text("password: must-stay-local\n")
    build_release.build(local)

    assert clean.read_bytes() == local.read_bytes()
    with ZipFile(local) as archive:
        assert "config.yaml" not in archive.namelist()
