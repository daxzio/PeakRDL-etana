"""Hwif adapter that reuses PeakRDL-regblock struct typedef generators."""

from __future__ import annotations

import io
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from ..sv_int import SVInt
from .struct_generators import (
    EnumGenerator,
    InputStructGenerator_Hier,
    InputStructGenerator_TypeScope,
    OutputStructGenerator_Hier,
    OutputStructGenerator_TypeScope,
    RDLFlatStructGenerator,
)

if TYPE_CHECKING:
    from ..exporter import RegblockExporter


class RegblockStructHwif:
    """
    Minimal Hwif stand-in for peakrdl_regblock struct generators.

    Writes a regblock-compatible hwif report while building typedefs.
    """

    def __init__(self, exp: RegblockExporter) -> None:
        self.exp = exp
        self.hwif_report_buffer = io.StringIO()
        self.hwif_report_file = self.hwif_report_buffer
        self.has_input_struct = False
        self.has_output_struct = False

        self._gen_in_cls: Callable[[Any], RDLFlatStructGenerator]
        self._gen_out_cls: Callable[[Any], RDLFlatStructGenerator]
        if exp.ds.reuse_hwif_typedefs:
            self._gen_in_cls = InputStructGenerator_TypeScope
            self._gen_out_cls = OutputStructGenerator_TypeScope
        else:
            self._gen_in_cls = InputStructGenerator_Hier
            self._gen_out_cls = OutputStructGenerator_Hier

    @property
    def ds(self):
        return self.exp.ds

    @property
    def top_node(self):
        return self.exp.ds.top_node

    def get_extra_package_params(self) -> str:
        lines = [""]
        for param in self.top_node.inst.parameters:
            value = param.get_value()
            if isinstance(value, int):
                lines.append(f"localparam {param.name} = {SVInt(value)};")
            elif isinstance(value, str):
                lines.append(f"localparam {param.name} = {value};")
        return "\n".join(lines)

    def get_package_contents(self) -> str:
        lines: list[str] = [""]
        inst = self.top_node.inst_name

        gen_in = self._gen_in_cls(self)
        structs_in = gen_in.get_struct(self.top_node, f"{inst}__in_t")
        if structs_in is not None:
            self.has_input_struct = True
            lines.append(structs_in)
        else:
            self.has_input_struct = False

        gen_out = self._gen_out_cls(self)
        structs_out = gen_out.get_struct(self.top_node, f"{inst}__out_t")
        if structs_out is not None:
            self.has_output_struct = True
            lines.append(structs_out)
        else:
            self.has_output_struct = False

        gen_enum = EnumGenerator()
        enums = gen_enum.get_enums(self.ds.user_enums)
        if enums is not None:
            lines.append(enums)

        return "\n\n".join(lines)

    def port_declaration(self) -> str:
        lines: list[str] = []
        inst = self.top_node.inst_name
        if self.has_input_struct:
            lines.append(f"input {self.ds.package_name}::{inst}__in_t hwif_in")
        if self.has_output_struct:
            lines.append(f"output {self.ds.package_name}::{inst}__out_t hwif_out")
        return ",\n".join(lines)

    def hwif_report_text(self) -> str:
        return self.hwif_report_buffer.getvalue()

    def struct_port_declaration(self) -> str:
        return self.port_declaration()
