"""xezim cocotb against struct top (intf CPUIF) without regblock_wrapper.

Uses tests/test_basic regblock.rdl. Verilator still runs through the wrapper.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TEST_BASIC = REPO / "tests" / "test_basic"


def _make(extra_args: str) -> None:
    make = shutil.which("make")
    assert make
    env = os.environ.copy()
    cmd = [make, "clean", "struct", "sim", *extra_args.split()]
    subprocess.run(cmd, check=True, cwd=TEST_BASIC, env=env)


@pytest.mark.skipif(shutil.which("xezim") is None, reason="xezim not on PATH")
def test_struct_top_apb4_intf_xezim_without_wrapper() -> None:
    _make("STRUCT=1 CPUIF=apb4 SIM=xezim COCOTB_REV=2.0.0")


@pytest.mark.skipif(shutil.which("verilator") is None, reason="verilator not on PATH")
def test_struct_apb4_uses_wrapper_on_verilator() -> None:
    _make("STRUCT=1 CPUIF=apb4 SIM=verilator COCOTB_REV=2.0.0")


@pytest.mark.skipif(shutil.which("xezim") is None, reason="xezim not on PATH")
def test_struct_top_ahblite_intf_xezim_without_wrapper() -> None:
    _make("STRUCT=1 CPUIF=ahblite SIM=xezim COCOTB_REV=2.0.0")


@pytest.mark.skipif(shutil.which("xezim") is None, reason="xezim not on PATH")
def test_struct_top_ahb_intf_xezim_without_wrapper() -> None:
    _make("STRUCT=1 CPUIF=ahb SIM=xezim COCOTB_REV=2.0.0")
