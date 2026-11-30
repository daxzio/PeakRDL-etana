#!/usr/bin/env python3
"""
Standalone HWIF Wrapper Generator Script

Usage:
    python3 generate_wrapper.py design.rdl -o output/ [options]

No installation required - just run this script directly!
Requires: peakrdl-regblock to be installed

Etana struct flow (skip regblock RTL export):
    python3 generate_wrapper.py design.rdl -o struct-rtl/ --cpuif apb4 --rename regblock \
        --existing-module struct-rtl/regblock.sv \
        --hwif-report struct-rtl/regblock_hwif.rpt \
        --package-file struct-rtl/regblock_pkg.sv
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile

script_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, script_dir)

from hwif_wrapper_tool.parser import parse_hwif_report  # noqa: E402
from hwif_wrapper_tool.wrapper_builder import (  # noqa: E402
    WrapperBuilder,
    build_cpuif_flat,
)


def build_cpuif_map() -> dict:
    cpuif_map: dict = {}

    def register_interface(module_name: str, class_name: str, key: str) -> None:
        try:
            module = __import__(
                f"peakrdl_regblock.cpuif.{module_name}", fromlist=[class_name]
            )
            if hasattr(module, class_name):
                cpuif_map[key] = getattr(module, class_name)
        except (ImportError, AttributeError):
            pass

    register_interface("passthrough", "PassthroughCpuif", "passthrough")
    register_interface("apb3", "APB3_Cpuif", "apb3")
    register_interface("apb3", "APB3_Cpuif_flattened", "apb3-flat")
    register_interface("apb4", "APB4_Cpuif", "apb4")
    register_interface("apb4", "APB4_Cpuif_flattened", "apb4-flat")
    register_interface("axi4lite", "AXI4Lite_Cpuif", "axi4-lite")
    register_interface("axi4lite", "AXI4Lite_Cpuif_flattened", "axi4-lite-flat")
    register_interface("avalon", "Avalon_Cpuif", "avalon-mm")
    register_interface("avalon", "Avalon_Cpuif_flattened", "avalon-mm-flat")
    register_interface("ahb", "AHB_Cpuif", "ahblite")
    register_interface("ahb", "AHB_Cpuif_flattened", "ahblite-flat")
    register_interface("ahb", "AHBPipeline_Cpuif", "ahb")
    register_interface("ahb", "AHBPipeline_Cpuif_flattened", "ahb-flat")
    register_interface("obi", "OBI_Cpuif", "obi")
    register_interface("obi", "OBI_Cpuif_flattened", "obi-flat")
    register_interface("wishbone", "Wishbone_Cpuif", "wishbone")
    register_interface("wishbone", "Wishbone_Cpuif_flattened", "wishbone-flat")

    # AHB lives in PeakRDL-etana (upstream regblock no longer ships these Cpuif types).
    from peakrdl_etana.cpuif.ahb import (  # noqa: WPS433
        AHBPipeline_Cpuif,
        AHBPipeline_Cpuif_flattened,
    )
    from peakrdl_etana.cpuif.ahblite import (  # noqa: WPS433
        AHB_Cpuif,
        AHB_Cpuif_flattened,
    )

    cpuif_map.setdefault("ahblite", AHB_Cpuif)
    cpuif_map.setdefault("ahblite-flat", AHB_Cpuif_flattened)
    cpuif_map.setdefault("ahb", AHBPipeline_Cpuif)
    cpuif_map.setdefault("ahb-flat", AHBPipeline_Cpuif_flattened)

    return cpuif_map


def parse_pkg_dimensions(package_path: str) -> tuple[int, int]:
    text = open(package_path, encoding="utf-8").read()
    data_match = re.search(r"_DATA_WIDTH\s*=\s*(\d+)", text)
    addr_match = re.search(r"_MIN_ADDR_WIDTH\s*=\s*(\d+)", text)
    if not data_match or not addr_match:
        raise ValueError(f"Could not parse DATA/MIN_ADDR width from {package_path}")
    return int(addr_match.group(1)), int(data_match.group(1))


class _ExporterShim:
    """Minimal RegblockExporter stand-in for build_cpuif_flat width queries."""

    def __init__(self, addr_width: int, data_width: int) -> None:
        top_node = type("AddrmapNode", (), {"cpuif_reset": None})()
        self.ds = type(
            "DesignState",
            (),
            {
                "addr_width": addr_width,
                "cpuif_data_width": data_width,
                "top_node": top_node,
            },
        )()


def _dedupe_hwif_signals(signals: list) -> list:
    seen: set[str] = set()
    unique = []
    for signal in signals:
        if signal.struct_path in seen:
            continue
        seen.add(signal.struct_path)
        unique.append(signal)
    return unique


def _emit_wrapper(
    output_dir: str,
    module_name: str,
    package_name: str,
    inst_name: str,
    module_content: str,
    report_path: str,
    cpuif,
) -> None:
    os.makedirs(output_dir, exist_ok=True)

    if os.path.isfile(report_path):
        input_signals, output_signals = parse_hwif_report(report_path)
        input_signals = _dedupe_hwif_signals(input_signals)
        output_signals = _dedupe_hwif_signals(output_signals)
    else:
        input_signals, output_signals = [], []

    cpuif_flat = build_cpuif_flat(cpuif)
    if cpuif_flat is not None:
        shutil.copy2(
            cpuif_flat.sv_path,
            os.path.join(output_dir, os.path.basename(cpuif_flat.sv_path)),
        )

    builder = WrapperBuilder(
        module_name=module_name,
        package_name=package_name,
        inst_name=inst_name,
        module_content=module_content,
        input_signals=input_signals,
        output_signals=output_signals,
        cpuif_flat=cpuif_flat,
    )
    wrapper_path = os.path.join(output_dir, f"{module_name}_wrapper.sv")
    with open(wrapper_path, "w", encoding="utf-8") as handle:
        handle.write(builder.generate())
    print(f"Generated wrapper: {wrapper_path}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate SystemVerilog wrapper that flattens hwif structs"
    )
    parser.add_argument("rdl_files", nargs="+", help="One or more RDL files to compile")
    parser.add_argument(
        "-o", "--output", required=True, help="Output directory for generated files"
    )
    parser.add_argument(
        "--cpuif",
        default="apb3",
        help="CPU interface type for the flattening wrapper (default: apb3)",
    )
    parser.add_argument("--module-name", help="Override module name")
    parser.add_argument("--package-name", help="Override package name")
    parser.add_argument(
        "--type-style",
        choices=["lexical", "hier"],
        default="lexical",
        help="HWIF struct type name style (default: lexical)",
    )
    parser.add_argument(
        "--rename", help="Override the top-component's instantiated name"
    )
    parser.add_argument(
        "--top", help="Explicitly choose the top-level addrmap to elaborate"
    )
    parser.add_argument(
        "--existing-module",
        help="Existing struct-top .sv (PeakRDL-etana --struct-wrapper); skips regblock export",
    )
    parser.add_argument(
        "--hwif-report",
        help="Hwif report for --existing-module (default: <module>_hwif.rpt beside it)",
    )
    parser.add_argument(
        "--package-file",
        help="Package .sv for bus widths when using --existing-module",
    )
    parser.add_argument(
        "--etana-udps",
        action="store_true",
        help="Register PeakRDL-etana UDPs when compiling RDL (for struct-wrapper RTL)",
    )

    args = parser.parse_args()

    try:
        from systemrdl import RDLCompiler
        from peakrdl_regblock import RegblockExporter
        from peakrdl_regblock.udps import ALL_UDPS
        from peakrdl_regblock.identifier_filter import kw_filter as kwf

        cpuif_map = build_cpuif_map()
        if "apb3" not in cpuif_map:
            raise RuntimeError(
                "peakrdl-regblock installation is missing required APB3 interface"
            )

        if args.cpuif not in cpuif_map:
            available = ", ".join(sorted(cpuif_map.keys()))
            raise ValueError(
                f"CPU interface '{args.cpuif}' is not available.\n"
                f"Available interfaces: {available}"
            )
        cpuif_cls = cpuif_map[args.cpuif]

        rdlc = RDLCompiler()
        for udp in ALL_UDPS:
            rdlc.register_udp(udp)
        if args.etana_udps or args.existing_module:
            from peakrdl_etana.udps import ALL_UDPS as ETANA_UDPS

            regblock_udp_names = {udp.name for udp in ALL_UDPS}
            for udp in ETANA_UDPS:
                if udp.name in regblock_udp_names:
                    continue
                try:
                    rdlc.register_udp(udp)
                except ValueError:
                    pass

        for rdl_file in args.rdl_files:
            rdlc.compile_file(rdl_file)

        elaborate_kwargs = {}
        if args.top:
            elaborate_kwargs["top_def_name"] = args.top
        if args.rename:
            elaborate_kwargs["inst_name"] = args.rename
        root = rdlc.elaborate(**elaborate_kwargs)

        if args.module_name is None:
            actual_module_name = kwf(root.top.inst_name)
        else:
            actual_module_name = args.module_name

        if args.package_name is None:
            actual_package_name = f"{actual_module_name}_pkg"
        else:
            actual_package_name = args.package_name

        if args.existing_module:
            module_path = args.existing_module
            if not os.path.isfile(module_path):
                raise FileNotFoundError(module_path)
            with open(module_path, encoding="utf-8") as handle:
                module_content = handle.read()

            report_path = args.hwif_report or os.path.join(
                os.path.dirname(module_path),
                f"{actual_module_name}_hwif.rpt",
            )
            pkg_path = args.package_file or os.path.join(
                os.path.dirname(module_path),
                f"{actual_package_name}.sv",
            )
            addr_width, data_width = parse_pkg_dimensions(pkg_path)
            cpuif = cpuif_cls(_ExporterShim(addr_width, data_width))  # type: ignore[arg-type]

            _emit_wrapper(
                args.output,
                actual_module_name,
                actual_package_name,
                root.top.inst_name,
                module_content,
                report_path,
                cpuif,
            )
            print("\n✅ Wrapper generation complete (existing struct module)!")
            return

        with tempfile.TemporaryDirectory() as temp_dir:
            exp = RegblockExporter()
            exp.export(
                root,
                temp_dir,
                cpuif_cls=cpuif_cls,
                module_name=args.module_name,
                package_name=args.package_name,
                generate_hwif_report=True,
                reuse_hwif_typedefs=(args.type_style == "lexical"),
            )

            report_path = os.path.join(temp_dir, f"{actual_module_name}_hwif.rpt")
            module_path = os.path.join(temp_dir, f"{actual_module_name}.sv")
            with open(module_path, encoding="utf-8") as handle:
                module_content = handle.read()

            _emit_wrapper(
                args.output,
                actual_module_name,
                actual_package_name,
                root.top.inst_name,
                module_content,
                report_path,
                exp.cpuif,
            )
            print("\n✅ Wrapper generation complete!")

    except Exception as e:
        print(f"\n❌ Error: {e}", file=sys.stderr)
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
