"""Parse regblock-style hwif reports emitted during struct generation."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class HwifSignal:
    struct_path: str
    width: int
    lsb: int
    array_dims: list[tuple[int, int]]
    direction: str
    prefix: str

    @classmethod
    def from_report_line(cls, line: str) -> HwifSignal:
        width = 1
        lsb = 0
        path = line

        match = re.search(r"\[(-?\d+)(?::(-?\d+))?\]$", line)
        if match:
            path = line[: match.start()]
            if match.group(2):
                msb = int(match.group(1))
                lsb = int(match.group(2))
                width = abs(msb - lsb) + 1
                lsb = min(abs(msb), abs(lsb))
            else:
                lsb = abs(int(match.group(1)))
                width = 1

        array_dims: list[tuple[int, int]] = []
        for dim in re.finditer(r"\[(\d+):(\d+)\]", path):
            array_dims.append((int(dim.group(1)), int(dim.group(2))))

        if path.startswith("hwif_in."):
            direction = "input"
            prefix = "hwif_in"
        elif path.startswith("hwif_out."):
            direction = "output"
            prefix = "hwif_out"
        else:
            raise ValueError(f"Unknown hwif prefix in: {path}")

        return cls(path, width, lsb, array_dims, direction, prefix)


def parse_hwif_report(text: str) -> tuple[list[HwifSignal], list[HwifSignal]]:
    inputs: list[HwifSignal] = []
    outputs: list[HwifSignal] = []
    seen: set[str] = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line in seen:
            continue
        seen.add(line)
        signal = HwifSignal.from_report_line(line)
        if signal.direction == "input":
            inputs.append(signal)
        else:
            outputs.append(signal)
    return inputs, outputs
