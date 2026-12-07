"""
Main Wrapper Generator
"""

import os
import shutil
import tempfile
from typing import Optional

from systemrdl import RDLCompiler

from peakrdl_etana import RegblockExporter
from peakrdl_etana.identifier_filter import kw_filter as kwf
from peakrdl_etana.udps import ALL_UDPS

from .cpuif_map import build_cpuif_map, core_and_wrapper_classes, flat_key
from .parser import dedupe_hwif_signals, parse_hwif_report
from .wrapper_builder import WrapperBuilder, build_cpuif_flat


def generate_wrapper(
    rdl_files: list,
    output_dir: str,
    cpuif: str = "apb3",
    module_name: Optional[str] = None,
    package_name: Optional[str] = None,
    **export_kwargs,
) -> None:
    """
    Generate a struct top module with a flattened hwif wrapper

    Parameters:
        rdl_files: List of RDL files to compile
        output_dir: Output directory for generated files
        cpuif: CPU interface type (default: "apb3")
        module_name: Override module name
        package_name: Override package name
        **export_kwargs: Additional kwargs to pass to RegblockExporter.export()
    """
    # Compile RDL
    rdlc = RDLCompiler()

    for udp in ALL_UDPS:
        rdlc.register_udp(udp)

    for rdl_file in rdl_files:
        rdlc.compile_file(rdl_file)

    root = rdlc.elaborate()

    cpuif_map = build_cpuif_map("etana")
    if cpuif not in cpuif_map:
        available = ", ".join(sorted(cpuif_map.keys()))
        raise ValueError(
            f"CPU interface '{cpuif}' is not available.\n"
            f"Available interfaces: {available}"
        )

    # The struct top wraps a flat core, so the exporter gets the flat class and
    # the bridge decides intf-vs-flat from which class the caller asked for.
    core_cls, wrapper_cls = core_and_wrapper_classes(cpuif_map[cpuif])
    if core_cls is None:
        raise ValueError(f"CPU interface '{cpuif}' has no flattened variant")

    if module_name is None:
        actual_module_name = kwf(root.top.inst_name)
    else:
        actual_module_name = module_name

    if package_name is None:
        actual_package_name = f"{actual_module_name}_pkg"
    else:
        actual_package_name = package_name

    with tempfile.TemporaryDirectory() as temp_dir:
        exp = RegblockExporter()
        exp.export(
            root,
            temp_dir,
            cpuif_cls=core_cls,
            module_name=module_name,
            package_name=package_name,
            generate_hwif_report=True,
            struct_wrapper=True,
            struct_wrapper_cpuif=(
                "intf" if getattr(wrapper_cls, "is_interface", False) else "flat"
            ),
            etana_cpuif_key=flat_key(cpuif),
            **export_kwargs,
        )

        os.makedirs(output_dir, exist_ok=True)

        for generated in (
            f"{actual_package_name}.sv",
            f"{actual_module_name}.sv",
            f"{actual_module_name}_flat.sv",
        ):
            src = os.path.join(temp_dir, generated)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(output_dir, generated))

        report_path = os.path.join(temp_dir, f"{actual_module_name}_hwif.rpt")
        if not os.path.exists(report_path):
            print("No hwif report generated - design may not have hwif structs")
            return

        input_signals, output_signals = parse_hwif_report(
            report_path, flat_arrays_forward=True
        )
        input_signals = dedupe_hwif_signals(input_signals)
        output_signals = dedupe_hwif_signals(output_signals)
        if not input_signals and not output_signals:
            print("No hwif signals found - skipping wrapper generation")
            return

        with open(
            os.path.join(output_dir, f"{actual_module_name}.sv"), encoding="utf-8"
        ) as f:
            module_content = f.read()

        # An interface CPUIF ships its own interface definition next to the RTL.
        cpuif_flat = build_cpuif_flat(wrapper_cls(exp))
        if cpuif_flat is not None:
            shutil.copy2(
                cpuif_flat.sv_path,
                os.path.join(output_dir, os.path.basename(cpuif_flat.sv_path)),
            )

        builder = WrapperBuilder(
            module_name=actual_module_name,
            package_name=actual_package_name,
            inst_name=root.top.inst_name,
            module_content=module_content,
            input_signals=input_signals,
            output_signals=output_signals,
            cpuif_flat=cpuif_flat,
        )

        wrapper_path = os.path.join(output_dir, f"{actual_module_name}_wrapper.sv")
        with open(wrapper_path, "w", encoding="utf-8") as f:
            f.write(builder.generate())

        print(f"Generated files in {output_dir}:")
        print(f"  - {actual_package_name}.sv")
        print(f"  - {actual_module_name}.sv")
        print(f"  - {actual_module_name}_flat.sv")
        print(f"  - {actual_module_name}_wrapper.sv")
