"""Generate SystemVerilog between hwif structs and etana flat ports."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from systemrdl.node import AddressableNode, FieldNode, RegNode

from ..identifier_filter import kw_filter as kwf
from ..utils import IndexedPath
from .cpuif import _port_signal_name
from .hwif_report import HwifSignal
from .naming import etana_port_name_candidates

if TYPE_CHECKING:
    from ..exporter import RegblockExporter

_MULTIFIELD_FLAT_RE = re.compile(
    r"^(?P<prefix>hwif_(?:in|out))_(?P<reg>.+)_(?P<kind>rd_data|wr_data|wr_biten)_(?P<field>[a-zA-Z0-9_]+)$"
)
_AGGREGATE_KINDS = frozenset({"rd_data", "wr_data", "wr_biten"})


def _unpacked_dims_from_port(line: str, port_name: str) -> list[tuple[int, int]]:
    """Unpacked array dimensions listed after the signal name on an etana port."""
    tail = line.split(port_name, 1)[-1]
    return [(int(a), int(b)) for a, b in re.findall(r"\[(\d+):(\d+)\]", tail)]


def _insert_indices_in_path(struct_path: str, index_vars: list[str]) -> str:
    idx_counter = 0

    def replace_with_index(match: re.Match[str]) -> str:
        nonlocal idx_counter
        if idx_counter < len(index_vars):
            result = f"[{index_vars[idx_counter]}]"
            idx_counter += 1
            return result
        return match.group(0)

    return re.sub(r"\[(\d+):(\d+)\]", replace_with_index, struct_path)


def _normalize_struct_bus_path(path: str) -> str:
    path = re.sub(r"\[\d+(?::\d+)?\]$", "", path)
    return re.sub(r"\[(-?\d+):(-?\d+)\]", "", path)


def _find_aggregate_bus(
    side: str, reg: str, kind: str, signals: list[HwifSignal]
) -> str | None:
    target = f"hwif_{side}.{reg}.{kind}"
    for signal in signals:
        if _normalize_struct_bus_path(signal.struct_path) == target:
            return signal.struct_path
    return None


def _decoded_subword_slice(exp: RegblockExporter, field: FieldNode) -> tuple[int, int]:
    """Low/high bit in one CPUIF accessword for an external field port."""
    parent = field.parent
    assert isinstance(parent, RegNode)
    accesswidth = parent.get_property("accesswidth")
    regwidth = parent.get_property("regwidth")
    if accesswidth < regwidth:
        field_subword = field.low // accesswidth
        if field.high // accesswidth == field_subword:
            bslice = exp.field_logic._wbus_bitslice(field, field_subword)
            match = re.match(r"\[(\d+):(\d+)\]", bslice)
            if match:
                msb = int(match.group(1))
                lsb = int(match.group(2))
                return min(lsb, msb), max(lsb, msb)
    low = min(field.lsb, field.msb)
    high = max(field.lsb, field.msb)
    return low, high


def _multifield_flat_groups(
    flat_ports: set[str],
) -> dict[tuple[str, str, str], dict[str, str]]:
    groups: dict[tuple[str, str, str], dict[str, str]] = {}
    for port in flat_ports:
        match = _MULTIFIELD_FLAT_RE.match(port)
        if not match:
            continue
        side = "in" if match.group("prefix") == "hwif_in" else "out"
        key = (side, match.group("reg"), match.group("kind"))
        groups.setdefault(key, {})[match.group("field")] = port
    return groups


def _walk_external_regs(node: AddressableNode) -> list[RegNode]:
    found: list[RegNode] = []
    if isinstance(node, RegNode) and node.external:
        found.append(node)
    for child in node.children():
        if isinstance(child, AddressableNode):
            found.extend(_walk_external_regs(child))
    return found


def _reg_struct_segment(exp: RegblockExporter, reg: RegNode) -> str:
    path = IndexedPath(exp.ds.top_node, reg).path
    return path.lower()


def _pack_bus(data_width: int, slices: list[tuple[int, int, str]]) -> str:
    """Verilog concatenation with MSB on the left (regblock accessword layout)."""
    chunks: list[str] = []
    next_hi = data_width - 1
    for lo, hi, port in sorted(slices, key=lambda item: item[0], reverse=True):
        if next_hi > hi:
            chunks.append(f"{next_hi - hi}'b0")
        width = hi - lo + 1
        chunks.append(f"{port}[{width - 1}:0]")
        next_hi = lo - 1
    if next_hi >= 0:
        chunks.append(f"{next_hi + 1}'b0")
    return "{" + ", ".join(chunks) + "}"


def _generate_multifield_bus_bridges(
    exp: RegblockExporter,
    input_signals: list[HwifSignal],
    output_signals: list[HwifSignal],
    flat_ports: set[str],
    connected: set[str],
) -> list[str]:
    """Map regblock aggregate rd/wr buses onto etana per-field external ports."""
    lines: list[str] = []
    groups = _multifield_flat_groups(flat_ports)
    for reg in _walk_external_regs(exp.ds.top_node):
        n_fields = sum(1 for f in reg.fields() if f.is_sw_readable or f.is_sw_writable)
        if n_fields <= 1:
            continue
        reg_seg = _reg_struct_segment(exp, reg)
        data_width = min(exp.cpuif.data_width, reg.get_property("regwidth"))

        for kind in _AGGREGATE_KINDS:
            for side, signals, is_struct_input in (
                ("in", input_signals, True),
                ("out", output_signals, False),
            ):
                key = (side, reg_seg, kind)
                field_ports = groups.get(key)
                if not field_ports:
                    continue
                struct_expr = _find_aggregate_bus(side, reg_seg, kind, signals)
                if struct_expr is None:
                    continue

                field_slices: list[tuple[int, int, str, str]] = []
                for field in reg.fields():
                    if kind == "rd_data" and not field.is_sw_readable:
                        continue
                    if kind in ("wr_data", "wr_biten") and not field.is_sw_writable:
                        continue
                    suffix = kwf(field.inst_name.lower())
                    port = field_ports.get(suffix)
                    if port is None or port in connected:
                        continue
                    lo, hi = _decoded_subword_slice(exp, field)
                    field_slices.append((lo, hi, port, suffix))

                if len(field_slices) < 2:
                    continue

                if kind == "rd_data" and is_struct_input:
                    for lo, _hi, port, _suffix in field_slices:
                        if lo == 0:
                            lines.append(f"    assign {port} = {struct_expr};")
                        else:
                            lines.append(f"    assign {port} = {struct_expr} >> {lo};")
                        connected.add(port)
                elif kind in ("wr_data", "wr_biten") and not is_struct_input:
                    pack = _pack_bus(
                        data_width,
                        [(lo, hi, port) for lo, hi, port, _ in field_slices],
                    )
                    lines.append(f"    assign {struct_expr} = {pack};")
                    for _lo, _hi, port, _ in field_slices:
                        connected.add(port)

    return lines


def _resolve_flat_port(
    struct_path: str,
    in_prefix: str,
    out_prefix: str,
    flat_ports: set[str],
    all_paths: list[str],
) -> str | None:
    if "_reserved_" in struct_path:
        return None
    for candidate in etana_port_name_candidates(
        struct_path, in_prefix, out_prefix, all_paths
    ):
        if candidate in flat_ports:
            return candidate
    return None


def generate_hwif_assignments(
    exp: RegblockExporter,
    input_signals: list[HwifSignal],
    output_signals: list[HwifSignal],
    flat_ports: set[str] | None = None,
) -> str:
    in_prefix = exp.ds.hwif_in_str
    out_prefix = exp.ds.hwif_out_str
    all_paths = [s.struct_path for s in input_signals + output_signals]
    port_decl_lines = [
        line.strip().rstrip(",")
        for line in exp.hwif.port_declaration.splitlines()
        if line.strip()
    ]
    if flat_ports is None:
        flat_ports = {_port_signal_name(line) for line in port_decl_lines}

    lines: list[str] = []
    connected: set[str] = set()
    for signals, is_input in (
        (input_signals, True),
        (output_signals, False),
    ):
        for signal in signals:
            port_expr = _resolve_flat_port(
                signal.struct_path, in_prefix, out_prefix, flat_ports, all_paths
            )
            if port_expr is None:
                continue
            connected.add(port_expr)
            struct_expr = signal.struct_path

            array_dims = signal.array_dims
            port_line = next(
                (
                    line
                    for line in port_decl_lines
                    if _port_signal_name(line) == port_expr
                ),
                "",
            )
            if port_line:
                unpacked = _unpacked_dims_from_port(port_line, port_expr)
                if unpacked:
                    array_dims = unpacked

            if array_dims:
                index_vars = [chr(ord("i") + idx) for idx in range(len(array_dims))]
                lines.append("    generate")
                for idx, ((first, last), var) in enumerate(
                    zip(array_dims, index_vars, strict=True)
                ):
                    size = abs(first - last)
                    indent = "    " * (idx + 2)
                    lines.append(
                        f"{indent}for (genvar {var} = 0; {var} <= {size}; {var}++) begin"
                    )
                indent = "    " * (len(array_dims) + 2)
                # Match etana flat port unpacked order (i,j,k…); regblock-style
                # reversal is only in generate_wrapper.py for the cocotb top.
                flat_indices = "".join(f"[{var}]" for var in index_vars)
                struct_path = _insert_indices_in_path(signal.struct_path, index_vars)
                if is_input:
                    lines.append(
                        f"{indent}assign {port_expr}{flat_indices} = {struct_path};"
                    )
                else:
                    lines.append(
                        f"{indent}assign {struct_path} = {port_expr}{flat_indices};"
                    )
                for idx in range(len(array_dims) - 1, -1, -1):
                    indent = "    " * (idx + 2)
                    lines.append(f"{indent}end")
                lines.append("    endgenerate")
            else:
                if is_input:
                    lines.append(f"    assign {port_expr} = {struct_expr};")
                else:
                    lines.append(f"    assign {struct_expr} = {port_expr};")

    lines.extend(
        _generate_multifield_bus_bridges(
            exp, input_signals, output_signals, flat_ports, connected
        )
    )
    return "\n".join(lines)
