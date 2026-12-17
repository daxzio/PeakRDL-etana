"""
CPU interface resolution for the HWIF wrapper tool.

Both PeakRDL-etana and PeakRDL-regblock expose the same ``cpuif.<bus>``
module layout and class names, so one table serves either package. Etana is
the default: the wrapper tool is part of etana and must work without
``peakrdl-regblock`` installed. The regblock source exists only so the
``REGBLOCK=1`` parity baseline can be generated with regblock's own CPUIF
classes (its exporter renders those classes' templates).
"""

from __future__ import annotations

import importlib
from typing import Dict, Optional, Type

# key -> (package-relative module, class name)
_ENTRIES: tuple[tuple[str, str, str], ...] = (
    ("passthrough", "passthrough", "PassthroughCpuif"),
    ("apb3", "apb3", "APB3_Cpuif"),
    ("apb3-flat", "apb3", "APB3_Cpuif_flattened"),
    ("apb4", "apb4", "APB4_Cpuif"),
    ("apb4-flat", "apb4", "APB4_Cpuif_flattened"),
    ("axi4-lite", "axi4lite", "AXI4Lite_Cpuif"),
    ("axi4-lite-flat", "axi4lite", "AXI4Lite_Cpuif_flattened"),
    ("avalon-mm", "avalon", "Avalon_Cpuif"),
    ("avalon-mm-flat", "avalon", "Avalon_Cpuif_flattened"),
    ("ahblite", "ahblite", "AHB_Cpuif"),
    ("ahblite-flat", "ahblite", "AHB_Cpuif_flattened"),
    ("ahb", "ahb", "AHBPipeline_Cpuif"),
    ("ahb-flat", "ahb", "AHBPipeline_Cpuif_flattened"),
    ("ahb5", "ahb5", "AHB5_Cpuif"),
    ("ahb5-flat", "ahb5", "AHB5_Cpuif_flattened"),
    ("obi", "obi", "OBI_Cpuif"),
    ("obi-flat", "obi", "OBI_Cpuif_flattened"),
    ("wishbone", "wishbone", "Wishbone_Cpuif"),
    ("wishbone-flat", "wishbone", "Wishbone_Cpuif_flattened"),
)


def build_cpuif_map(source: str = "etana") -> Dict[str, Type]:
    """Return ``{cpuif key: class}`` from ``peakrdl_etana`` or ``peakrdl_regblock``.

    Entries the chosen package does not provide are skipped, so asking regblock
    for AHB simply yields no ``ahb*`` keys instead of failing.
    """
    if source not in ("etana", "regblock"):
        raise ValueError(f"Unknown CPUIF source {source!r}")
    if source == "etana":
        base = "peakrdl_etana.cpuif"
    else:
        base = "peakrdl_regblock.cpuif"

    cpuif_map: Dict[str, Type] = {}
    for key, module_name, class_name in _ENTRIES:
        try:
            module = importlib.import_module(f"{base}.{module_name}")
        except ImportError:
            continue
        cls = getattr(module, class_name, None)
        if cls is not None:
            cpuif_map[key] = cls
    return cpuif_map


def flattened_class(cls: Type) -> Optional[Type]:
    """Return ``cls``'s ``_flattened`` sibling, or ``None`` if it has none."""
    module = importlib.import_module(cls.__module__)
    return getattr(module, cls.__name__ + "_flattened", None)


def flat_key(key: str) -> str:
    """Map a CPUIF key to its flattened variant (``apb4`` -> ``apb4-flat``)."""
    if key == "passthrough" or key.endswith("-flat"):
        return key
    return key + "-flat"


def core_and_wrapper_classes(cls: Type) -> tuple[Optional[Type], Type]:
    """Split a requested CPUIF class into (flat core class, wrapper class).

    The struct wrapper needs the *flat* variant for the inner core and an
    interface variant to describe the wrapper's port. Asking for an already
    flat class means the wrapper is flat too.
    """
    if getattr(cls, "is_interface", False):
        return flattened_class(cls), cls
    return cls, cls
