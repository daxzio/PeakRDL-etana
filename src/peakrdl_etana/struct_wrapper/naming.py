"""Map regblock hwif struct paths to etana flat port suffixes."""

from __future__ import annotations

import re

VALUE_TERMS = frozenset({"value", "next"})

TERMINAL_PROPS = frozenset(
    {
        "we",
        "wel",
        "hwclr",
        "hwset",
        "swwe",
        "swwel",
        "incr",
        "decr",
        "incrvalue",
        "decrvalue",
        "swmod",
        "swacc",
        "anded",
        "ored",
        "xored",
        "rd_swacc",
        "wr_swacc",
        "rd_swmod",
        "wr_swmod",
        "req",
        "req_is_wr",
        "intr",
        "halt",
        "addr",
        "rd_ack",
        "wr_ack",
        "rd_data",
        "wr_data",
        "wr_biten",
    }
)


def indexed_path_join(parts: list[str]) -> str:
    if len(parts) >= 2 and parts[-1] == parts[-2]:
        return "_".join(parts[:-1])
    return "_".join(parts)


def struct_path_to_etana_suffix(struct_path: str) -> str:
    path = re.sub(r"\[\d+(?::\d+)?\]$", "", struct_path)
    path = re.sub(r"\[(-?\d+):(-?\d+)\]", "", path)
    path = re.sub(r"\[(-?\d+)\]", "", path)

    if path.startswith("hwif_in."):
        rest = path[len("hwif_in.") :]
    elif path.startswith("hwif_out."):
        rest = path[len("hwif_out.") :]
    else:
        raise ValueError(f"Not a hwif struct path: {struct_path!r}")

    parts = rest.split(".")
    prop: str | None = None

    if parts[-1] in TERMINAL_PROPS:
        prop = parts[-1]
        hier = parts[:-1]
    elif parts[-1] in VALUE_TERMS:
        hier = parts[:-1]
    else:
        hier = parts

    name = indexed_path_join([part.lower() for part in hier])
    if prop:
        return f"{name}_{prop}"
    return name


def _normalize_struct_path(path: str) -> str:
    path = re.sub(r"\[\d+(?::\d+)?\]$", "", path)
    path = re.sub(r"\[(-?\d+):(-?\d+)\]", "", path)
    path = re.sub(r"\[(-?\d+)\]", "", path)
    return path


def external_reg_data_aliases(
    struct_path: str,
    in_prefix: str,
    out_prefix: str,
    all_struct_paths: list[str] | None = None,
) -> list[str]:
    path = _normalize_struct_path(struct_path)
    match = re.match(
        r"hwif_(in|out)\.([^.]+)\.(rd_data|wr_data|wr_biten)\.([^.]+)$",
        path,
    )
    if not match:
        return []

    side, reg, kind, field = match.groups()
    if field.startswith("_reserved_"):
        return []

    if all_struct_paths is not None:
        bus_prefix = f"hwif_{side}.{reg}.{kind}."
        sibling_fields: set[str] = set()
        for raw_path in all_struct_paths:
            if "_reserved_" in raw_path:
                continue
            norm = _normalize_struct_path(raw_path)
            if not norm.startswith(bus_prefix):
                continue
            tail = norm[len(bus_prefix) :]
            if tail and "." not in tail:
                sibling_fields.add(tail)
        if len(sibling_fields) != 1:
            return []

    prefix = in_prefix if side == "in" else out_prefix
    return [f"{prefix}_{indexed_path_join([reg.lower(), kind])}"]


def etana_port_name(struct_path: str, in_prefix: str, out_prefix: str) -> str:
    prefix = in_prefix if struct_path.startswith("hwif_in.") else out_prefix
    return f"{prefix}_{struct_path_to_etana_suffix(struct_path)}"


def etana_port_name_candidates(
    struct_path: str,
    in_prefix: str,
    out_prefix: str,
    all_struct_paths: list[str] | None = None,
) -> list[str]:
    primary = etana_port_name(struct_path, in_prefix, out_prefix)
    return [primary] + external_reg_data_aliases(
        struct_path, in_prefix, out_prefix, all_struct_paths
    )
