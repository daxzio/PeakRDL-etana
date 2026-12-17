#!/usr/bin/env python3
"""
Standalone HWIF Wrapper Generator Script

Usage:
    python3 generate_wrapper.py design.rdl -o output/ [options]

No installation required - just run this script directly!
Requires: PeakRDL-etana (PeakRDL-regblock only for ``--exporter regblock``)

Etana struct flow (reuse etana's own --struct-wrapper RTL, no export step):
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

from hwif_wrapper_tool.cpuif_map import (  # noqa: E402
    build_cpuif_map,
    core_and_wrapper_classes,
    flat_key,
)
from hwif_wrapper_tool.parser import (  # noqa: E402
    dedupe_hwif_signals,
    parse_hwif_report,
)
from hwif_wrapper_tool.wrapper_builder import (  # noqa: E402
    WrapperBuilder,
    build_cpuif_flat,
)

__all__ = ["build_cpuif_map", "main"]


def register_udps(rdlc, source: str) -> None:
    """Register the UDP set that matches the exporter being used.

    Etana's set is a superset of regblock's (extra CDC / early-read / reg-only
    UDPs), and the names they share are identical, so the extras are always
    safe to add on top.
    """
    from peakrdl_etana.udps import ALL_UDPS as ETANA_UDPS

    if source == "regblock":
        from peakrdl_regblock.udps import ALL_UDPS as REGBLOCK_UDPS

        primary, extra = REGBLOCK_UDPS, ETANA_UDPS
    else:
        primary, extra = ETANA_UDPS, ()

    for udp in primary:
        rdlc.register_udp(udp)

    names = {udp.name for udp in primary}
    for udp in extra:
        if udp.name in names:
            continue
        try:
            rdlc.register_udp(udp)
        except ValueError:
            pass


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


def _emit_wrapper(
    output_dir: str,
    module_name: str,
    package_name: str,
    inst_name: str,
    module_content: str,
    report_path: str,
    cpuif,
    flat_arrays_forward: bool = True,
) -> None:
    os.makedirs(output_dir, exist_ok=True)

    if os.path.isfile(report_path):
        input_signals, output_signals = parse_hwif_report(
            report_path, flat_arrays_forward=flat_arrays_forward
        )
        input_signals = dedupe_hwif_signals(input_signals)
        output_signals = dedupe_hwif_signals(output_signals)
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
        help="Deprecated no-op; the etana exporter always registers etana UDPs",
    )
    parser.add_argument(
        "--exporter",
        choices=["etana", "regblock"],
        default="etana",
        help=(
            "Exporter used for the RTL + hwif report step (default: etana). "
            "Pass 'regblock' to regenerate the PeakRDL-regblock parity baseline."
        ),
    )

    args = parser.parse_args()

    try:
        from systemrdl import RDLCompiler
        from peakrdl_etana.identifier_filter import kw_filter as kwf

        # The inner core RTL decides which package's CPUIF classes are valid:
        # etana's flat core needs etana's, and a regblock export renders
        # regblock's own templates.
        cpuif_source = "regblock" if args.exporter == "regblock" else "etana"
        if args.existing_module and cpuif_source == "regblock":
            raise ValueError(
                "--existing-module reuses PeakRDL-etana struct RTL; "
                "drop --exporter regblock"
            )

        cpuif_map = build_cpuif_map(cpuif_source)
        if cpuif_source == "regblock" and not cpuif_map:
            raise RuntimeError(
                "--exporter regblock requires peakrdl-regblock "
                "(pip install peakrdl-regblock)"
            )
        if args.cpuif not in cpuif_map:
            available = ", ".join(sorted(cpuif_map.keys()))
            raise ValueError(
                f"CPU interface '{args.cpuif}' is not available.\n"
                f"Available interfaces: {available}"
            )
        cpuif_cls = cpuif_map[args.cpuif]

        rdlc = RDLCompiler()
        register_udps(rdlc, cpuif_source)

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
                flat_arrays_forward=args.exporter != "regblock",
            )
            print("\n✅ Wrapper generation complete (existing struct module)!")
            return

        with tempfile.TemporaryDirectory() as temp_dir:
            if cpuif_source == "etana":
                from peakrdl_etana import RegblockExporter

                # The struct top wraps a flat core: the exporter renders the
                # flat class's template, and the bridge adds the interface.
                core_cls, wrapper_cls = core_and_wrapper_classes(cpuif_cls)
                if core_cls is None:
                    raise ValueError(
                        f"CPU interface '{args.cpuif}' has no flat variant"
                    )
                exp = RegblockExporter()
                exp.export(
                    root,
                    temp_dir,
                    cpuif_cls=core_cls,
                    module_name=args.module_name,
                    package_name=args.package_name,
                    generate_hwif_report=True,
                    reuse_hwif_typedefs=(args.type_style == "lexical"),
                    struct_wrapper=True,
                    struct_wrapper_cpuif=(
                        "intf"
                        if getattr(wrapper_cls, "is_interface", False)
                        else "flat"
                    ),
                    etana_cpuif_key=flat_key(args.cpuif),
                )
                # exp.cpuif is the flat core's CPUIF; the wrapper's port needs
                # the interface variant so the intf .sv gets copied alongside.
                wrapper_cpuif = wrapper_cls(exp)
                # Standalone generation: ship everything this export produced.
                # Wrapping RTL that was generated elsewhere (e.g. with extra
                # --default-reset/--flatten-nested-blocks) must use
                # --existing-module instead, or those options would be lost.
                extra_modules = [
                    f"{actual_package_name}.sv",
                    f"{actual_module_name}.sv",
                    f"{actual_module_name}_flat.sv",
                ]
            else:
                from peakrdl_regblock import RegblockExporter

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
                wrapper_cpuif = exp.cpuif
                # The parity baseline's RTL comes from `peakrdl regblock` with
                # the test's own options; copying our default-flavoured export
                # over it would silently drop those.
                extra_modules = []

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
                wrapper_cpuif,
            )

            os.makedirs(args.output, exist_ok=True)
            for name in extra_modules:
                src = os.path.join(temp_dir, name)
                if os.path.isfile(src):
                    shutil.copy2(src, os.path.join(args.output, name))

            print("\n✅ Wrapper generation complete!")

    except Exception as e:
        print(f"\n❌ Error: {e}", file=sys.stderr)
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
