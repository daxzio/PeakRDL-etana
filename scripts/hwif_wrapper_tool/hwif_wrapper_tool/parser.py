"""
HWIF Report Parser
Parses hwif report files to extract signal information
"""

import re
from typing import List, Tuple


class HwifSignal:
    """Represents a single hwif signal"""

    def __init__(
        self,
        struct_path: str,
        width: int,
        lsb: int,
        array_dims: List[Tuple[int, int]],
        flat_arrays_forward: bool = False,
    ):
        self.struct_path = struct_path
        self.width = width
        self.lsb = lsb
        self.array_dims = (
            array_dims  # List of (msb, lsb) tuples for each array dimension
        )
        # Etana's flat core declares unpacked dimensions in RDL path order
        # (outermost first). PeakRDL-regblock's flat core reverses them, so the
        # wrapper must match whichever core it wraps.
        self.flat_arrays_forward = flat_arrays_forward

        # Determine direction from struct_path
        if struct_path.startswith("hwif_in."):
            self.direction = "input"
            self.prefix = "hwif_in"
        elif struct_path.startswith("hwif_out."):
            self.direction = "output"
            self.prefix = "hwif_out"
        else:
            raise ValueError(f"Unknown hwif prefix in: {struct_path}")

        # Generate flat name
        self.flat_name = self._generate_flat_name()
        self.port_name = self._generate_port_name()

    def _generate_flat_name(self) -> str:
        """Generate flattened signal name from struct path"""
        # Remove prefix
        name = self.struct_path.replace(f"{self.prefix}.", "")

        # Remove array ranges [N:M] including negative indices (e.g., [7:-8])
        name = re.sub(r"\[(-?\d+):(-?\d+)\]", "", name)

        # Convert single indices [N] to _N (including negative like [-7] to _7)
        name = re.sub(r"\[(-?\d+)\]", lambda m: f"_{abs(int(m.group(1)))}", name)

        # Replace dots with underscores
        name = name.replace(".", "_")

        return name

    def _path_segments(self) -> List[str]:
        """Return the dotted hwif path elements, without array or vector ranges.

        ``hwif_out.fast_cfg.cfg.value[31:0]`` becomes ``["fast_cfg", "cfg"]``.
        """
        rel = self.struct_path.replace(f"{self.prefix}.", "", 1)
        # Drop a trailing vector range and any array dimensions.
        rel = re.sub(r"\[\d+(?::\d+)?\]$", "", rel)
        rel = re.sub(r"\[[^\]]*\]", "", rel)
        segments = [seg for seg in rel.split(".") if seg]
        # ``.value``/``.next`` are struct members, not RDL path elements.
        if segments and segments[-1] in ("value", "next"):
            segments = segments[:-1]
        return segments

    def _generate_port_name(self) -> str:
        """Generate port name with suffix removal ONLY if struct path ends with .next or .value
        Converts to lowercase to match etana's naming convention
        """
        name = self.flat_name

        # Only remove suffix if the struct path actually ends with .next or .value
        # (not if it's part of the field name like f_next_value)

        # Check if struct path (without bit range) ends with .next
        path_no_bitrange = re.sub(r"\[\d+(?::\d+)?\]$", "", self.struct_path)

        if path_no_bitrange.endswith(".next"):
            # Remove _next suffix from flat name
            if name.endswith("_next"):
                name = name[:-5]
        elif path_no_bitrange.endswith(".value"):
            # Remove _value suffix from flat name
            if name.endswith("_value"):
                name = name[:-6]

        # Match etana's IndexedPath rule: when a register and its field share a
        # name the field segment is redundant, so ``x.x`` becomes ``x`` while
        # ``fast_cfg.cfg`` keeps both segments.
        segments = self._path_segments()
        if len(segments) >= 2 and segments[-1] == segments[-2]:
            name = name.removesuffix(f"_{segments[-1]}")

        # Convert to lowercase to match etana's naming convention
        return name.lower()

    def get_port_declaration(self) -> str:
        """Generate port declaration string with unpacked array format

        Format: <direction> logic [packed] <name> [unpacked...]
        Example: output logic [31:0] signal_name [7:0]
        """
        # Build unpacked dimensions (arrays) in the order the wrapped core uses.
        # Etana declares them in RDL path order (outermost first); regblock
        # declares them reversed. These go AFTER the signal name.
        unpacked_dims = ""
        dims = self.array_dims
        if not self.flat_arrays_forward:
            dims = list(reversed(dims))
        for first, last in dims:
            size = abs(first - last) + 1
            unpacked_dims += f" [{size-1}:0]"

        # Build packed dimension (bit width) - goes BEFORE signal name
        if self.width == 1 and self.lsb == 0:
            packed_dim = ""
        else:
            packed_dim = f"[{self.lsb + self.width - 1}:{self.lsb}] "

        # Format: <direction> logic [packed] <name> [unpacked...]
        return f"{self.direction} logic {packed_dim}{self.prefix}_{self.port_name}{unpacked_dims}"


def parse_hwif_report(
    report_path: str, flat_arrays_forward: bool = False
) -> Tuple[List[HwifSignal], List[HwifSignal]]:
    """
    Parse an hwif report file and return input and output signals

    ``flat_arrays_forward`` selects the unpacked-dimension order of the core
    being wrapped: True for etana's flat core, False for PeakRDL-regblock's.

    Returns:
        (input_signals, output_signals)
    """
    input_signals = []
    output_signals = []

    with open(report_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue

            signal = parse_signal_line(line, flat_arrays_forward)

            if signal.direction == "input":
                input_signals.append(signal)
            else:
                output_signals.append(signal)

    return input_signals, output_signals


def dedupe_hwif_signals(signals: List[HwifSignal]) -> List[HwifSignal]:
    """Drop repeated ``struct_path`` entries, keeping the first occurrence.

    A report lists one row per field, but the flattened wrapper declares one
    port per struct member, so repeats must collapse before port generation.
    """
    seen: set[str] = set()
    unique: List[HwifSignal] = []
    for signal in signals:
        if signal.struct_path in seen:
            continue
        seen.add(signal.struct_path)
        unique.append(signal)
    return unique


def parse_signal_line(line: str, flat_arrays_forward: bool = False) -> HwifSignal:
    """
    Parse a single line from hwif report

    Format: hwif_in.path.to.signal[MSB:LSB]
    or:     hwif_in.path.to.signal

    Returns HwifSignal object
    """
    # Extract bit range if present at the end
    width = 1
    lsb = 0
    path = line

    # Check if line ends with a bit range [MSB:LSB] or [BIT]
    # Handle both positive and negative numbers (e.g., [7:-8], [31:12], [-9:-32])
    match = re.search(r"\[(-?\d+)(?::(-?\d+))?\]$", line)
    if match:
        # Extract the path without the bit range
        path = line[: match.start()]

        if match.group(2):
            # Range [MSB:LSB] - can have negative values
            msb = int(match.group(1))
            lsb = int(match.group(2))
            width = abs(msb - lsb) + 1
            # Use the smaller absolute value as lsb for port declaration
            lsb = min(abs(msb), abs(lsb))
        else:
            # Single bit [BIT] - can be negative
            lsb = abs(int(match.group(1)))
            width = 1

    # Extract array dimensions from the path
    array_dims = []

    # Find all array ranges in the path (e.g., [0:63])
    for match in re.finditer(r"\[(\d+):(\d+)\]", path):
        msb = int(match.group(1))
        lsb_idx = int(match.group(2))
        array_dims.append((msb, lsb_idx))

    return HwifSignal(path, width, lsb, array_dims, flat_arrays_forward)
