"""Compare --struct-wrapper output to peakrdl-regblock where applicable."""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

import pytest

pytest.importorskip("peakrdl_regblock")

REPO = Path(__file__).resolve().parents[1]


def _run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, cwd=REPO)


def _normalize_pkg(text: str) -> str:
    text = re.sub(r"//.*", "", text)
    text = re.sub(r"\s+", " ", text)
    text = text.removeprefix("package regblock_pkg;")
    text = text.removesuffix("endpackage")
    return text.strip()


def _module_ports(text: str) -> list[str]:
    match = re.search(r"module\s+\w+[^(]*\((.*?)\)\s*;", text, re.S)
    assert match
    body = re.sub(r"//.*", "", match.group(1))
    return [p.strip() for p in re.split(r",(?![^\[]*\])", body) if p.strip()]


@pytest.mark.parametrize(
    "rdl_dir,top",
    [
        ("test_basic", "regblock"),
        ("test_hw_access", "regblock"),
    ],
)
def test_struct_wrapper_matches_regblock_ports_and_pkg(rdl_dir: str, top: str) -> None:
    rdl = REPO / "tests" / rdl_dir / "regblock.rdl"
    with tempfile.TemporaryDirectory() as tmp:
        etana_dir = Path(tmp) / "etana"
        regblock_dir = Path(tmp) / "regblock"
        etana_dir.mkdir()
        regblock_dir.mkdir()

        _run(
            [
                "peakrdl",
                "etana",
                str(rdl),
                "-o",
                str(etana_dir),
                "--cpuif",
                "apb4-flat",
                "--rename",
                "regblock",
                "--struct-wrapper",
            ]
        )
        _run(
            [
                "peakrdl",
                "regblock",
                str(rdl),
                "-o",
                str(regblock_dir),
                "--cpuif",
                "apb4",
                "--rename",
                "regblock",
            ]
        )

        etana_pkg = (etana_dir / "regblock_pkg.sv").read_text(encoding="utf-8")
        regblock_pkg = (regblock_dir / "regblock_pkg.sv").read_text(encoding="utf-8")
        assert _normalize_pkg(etana_pkg) == _normalize_pkg(regblock_pkg)

        etana_ports = _module_ports(
            (etana_dir / "regblock.sv").read_text(encoding="utf-8")
        )
        regblock_ports = _module_ports(
            (regblock_dir / "regblock.sv").read_text(encoding="utf-8")
        )
        assert etana_ports == regblock_ports
        assert (etana_dir / "regblock_flat.sv").is_file()
