"""Map etana flat CPU interfaces onto regblock-style top-level ports."""

from __future__ import annotations

import re
from dataclasses import dataclass
from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..cpuif.base import CpuifBase
    from ..exporter import RegblockExporter


@dataclass
class CpuifBridge:
    """Wrapper CPUIF ports and connection into the flat core."""

    port_declaration: str
    parameter_list: str
    interface_instance: str | None
    core_port_names: list[str]
    core_flat_wire_decls: str | None = None


_CPUIF_MAP: dict[str, tuple[str, str, str]] = {
    "apb3-flat": ("peakrdl_etana.cpuif.apb3", "APB3_Cpuif", "APB3_Cpuif_flattened"),
    "apb4-flat": ("peakrdl_etana.cpuif.apb4", "APB4_Cpuif", "APB4_Cpuif_flattened"),
    "axi4-lite-flat": (
        "peakrdl_etana.cpuif.axi4lite",
        "AXI4Lite_Cpuif",
        "AXI4Lite_Cpuif_flattened",
    ),
    "avalon-mm-flat": (
        "peakrdl_etana.cpuif.avalon",
        "Avalon_Cpuif",
        "Avalon_Cpuif_flattened",
    ),
    "obi-flat": ("peakrdl_etana.cpuif.obi", "OBI_Cpuif", "OBI_Cpuif_flattened"),
    "wishbone-flat": (
        "peakrdl_etana.cpuif.wishbone",
        "Wishbone_Cpuif",
        "Wishbone_Cpuif_flattened",
    ),
}

# Etana ships AHB SystemVerilog intf + Cpuif.
_ETANA_CPUIF_MAP: dict[str, tuple[str, str, str]] = {
    "ahblite-flat": (
        "peakrdl_etana.cpuif.ahblite",
        "AHBLite_Cpuif",
        "AHBLite_Cpuif_flattened",
    ),
    "ahb-flat": (
        "peakrdl_etana.cpuif.ahb",
        "AHBPipeline_Cpuif",
        "AHBPipeline_Cpuif_flattened",
    ),
    "ahb5-flat": (
        "peakrdl_etana.cpuif.ahb5",
        "AHB5_Cpuif",
        "AHB5_Cpuif_flattened",
    ),
}


class _RegblockCpuifShim:
    """CpuifBase expects exp.ds, data_width, and addr_width."""

    def __init__(self, exp: RegblockExporter):
        self.exp = exp
        self.ds = exp.ds

    @property
    def addr_width(self) -> int:
        return self.ds.addr_width

    @property
    def data_width(self) -> int:
        return self.ds.cpuif_data_width

    @property
    def data_width_bytes(self) -> int:
        return self.data_width // 8


def _flat_bus_wire_decls(etana_cpuif: CpuifBase) -> str:
    """Internal wires between the SystemVerilog interface and the flat core."""
    lines: list[str] = []
    for line in etana_cpuif.port_declaration.splitlines():
        decl = line.strip().rstrip(",")
        if not decl:
            continue
        wire_decl = re.sub(r"^(input|output)\s+(wire|logic)\s+", "logic ", decl)
        lines.append(f"    {wire_decl};")
    return "\n".join(lines)


def _port_signal_name(port_decl: str) -> str:
    decl = port_decl.strip().rstrip(",")
    while True:
        trailing = re.search(r"\s+(\[[^\]]+\])\s*$", decl)
        if not trailing:
            break
        decl = decl[: trailing.start()].strip()
    tokens = decl.split()
    if not tokens:
        return decl
    name = tokens[-1]
    # Allow ``input wire [3:0]sig`` without a space before the identifier.
    match = re.match(r"\[[^\]]+\](\w+)$", name)
    if match:
        return match.group(1)
    return name


def resolve_regblock_cpuif(exp: RegblockExporter, etana_cpuif_key: str):
    entry = _CPUIF_MAP.get(etana_cpuif_key) or _ETANA_CPUIF_MAP.get(etana_cpuif_key)
    if entry is None:
        return None
    module_name, class_name, _ = entry
    module = import_module(module_name)
    return getattr(module, class_name)


def build_cpuif_bridge(
    exp: RegblockExporter,
    etana_cpuif: CpuifBase,
    etana_cpuif_key: str,
    use_interface: bool,
) -> CpuifBridge:
    core_ports = [
        _port_signal_name(line.strip().rstrip(","))
        for line in etana_cpuif.port_declaration.splitlines()
        if line.strip()
    ]

    if not use_interface:
        return CpuifBridge(
            port_declaration=etana_cpuif.port_declaration,
            parameter_list=",\n".join(etana_cpuif.parameters),
            interface_instance=None,
            core_port_names=core_ports,
        )

    regblock_cpuif_cls = resolve_regblock_cpuif(exp, etana_cpuif_key)
    if regblock_cpuif_cls is None or not getattr(
        regblock_cpuif_cls, "is_interface", False
    ):
        return CpuifBridge(
            port_declaration=etana_cpuif.port_declaration,
            parameter_list=",\n".join(etana_cpuif.parameters),
            interface_instance=None,
            core_port_names=core_ports,
        )

    shim = _RegblockCpuifShim(exp)
    regblock_cpuif = regblock_cpuif_cls(shim)

    port_decl = regblock_cpuif.port_declaration.strip()
    match = re.fullmatch(r"(\w+)\.\w+\s+(\w+)", port_decl)
    if not match:
        raise RuntimeError(f"Unexpected regblock CPUIF port: {port_decl}")
    port_name = match.group(2)

    assigns: list[str] = []
    prefix = port_name + "_"
    for line in etana_cpuif.port_declaration.splitlines():
        decl = line.strip().rstrip(",")
        if not decl:
            continue
        sig_name = _port_signal_name(decl)
        if not sig_name.startswith(prefix):
            raise ValueError(f"Flattened port {sig_name} does not start with {prefix}")
        member = regblock_cpuif.signal(sig_name[len(prefix) :])
        # Wrapper exposes the interface; the flat core uses s_* ports.
        if decl.startswith("input"):
            assigns.append(f"    assign {sig_name} = {member};")
        elif decl.startswith("output"):
            assigns.append(f"    assign {member} = {sig_name};")

    # The wrapper module already declares ``intf.slave port_name``; only wire
    # the flattened core ports to that modport.
    flat_wires = _flat_bus_wire_decls(etana_cpuif)
    intf_lines = [flat_wires, "", *assigns, ""]

    return CpuifBridge(
        port_declaration=regblock_cpuif.port_declaration,
        parameter_list=",\n".join(etana_cpuif.parameters),
        interface_instance="\n".join(intf_lines),
        core_port_names=core_ports,
        core_flat_wire_decls=flat_wires,
    )
