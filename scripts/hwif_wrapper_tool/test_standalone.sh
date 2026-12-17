#!/bin/bash
# Test script for standalone HWIF wrapper tool

set -e

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "${script_dir}/../.." && pwd)"

# hdl-src lives in the checkout; fall back to an installed package.
HDL_SRC="${PEAKRDL_ETANA_HDL_SRC:-${repo_root}/hdl-src}"
if [ ! -d "${HDL_SRC}" ]; then
    HDL_SRC="$(python -c 'import os, peakrdl_etana; print(os.path.join(os.path.dirname(peakrdl_etana.__file__), "hdl-src"))')"
fi
if [ ! -d "${HDL_SRC}" ]; then
    echo "Could not locate hdl-src; set PEAKRDL_ETANA_HDL_SRC" >&2
    exit 1
fi

VERILATOR="${VERILATOR:-verilator}"
if ! command -v "${VERILATOR}" >/dev/null 2>&1; then
    echo "verilator not found; set VERILATOR to the binary" >&2
    exit 1
fi

echo "=== HWIF Wrapper Tool - Standalone Test Script ==="
echo ""

if ! command -v python >/dev/null 2>&1; then
    echo "python not on PATH; activate the venv that has PeakRDL-etana." >&2
    exit 1
fi

run_case() {
    local label="$1" rdl="$2" out="$3" cpuif="$4"
    shift 4
    echo "Test: ${label}"
    rm -rf "${out}"
    python "${script_dir}/generate_wrapper.py" "${rdl}" -o "${out}" --cpuif "${cpuif}"
    echo "  ✓ Generated"

    (
        cd "${out}"
        # shellcheck disable=SC2086
        if "${VERILATOR}" --lint-only -I"${HDL_SRC}" "$@" ./*.sv > /dev/null 2>&1; then
            echo "  ✓ Verilator passed"
        else
            echo "  ✗ Verilator failed"
            exit 1
        fi
    )
    echo ""
}

run_case "Simple design (test_field_types)" \
    "${repo_root}/tests/test_field_types/regblock.rdl" \
    /tmp/test_standalone_1 apb4 \
    -Wno-WIDTHEXPAND -Wno-WIDTHTRUNC -Wno-MULTIDRIVEN

run_case "Array design (test_pipelined_cpuif)" \
    "${repo_root}/tests/test_pipelined_cpuif/regblock.rdl" \
    /tmp/test_standalone_2 apb4 \
    -Wno-WIDTHEXPAND -Wno-WIDTHTRUNC

run_case "Multi-dimensional arrays (test_structural_sw_rw)" \
    "${repo_root}/tests/test_structural_sw_rw/regblock.rdl" \
    /tmp/test_standalone_3 apb4-flat \
    -Wno-WIDTHEXPAND -Wno-WIDTHTRUNC -Wno-MULTIDRIVEN

echo "=== All Tests Passed! ==="
echo ""
echo "Generated files in:"
echo "  /tmp/test_standalone_1/"
echo "  /tmp/test_standalone_2/"
echo "  /tmp/test_standalone_3/"
echo ""
echo "✅ Standalone HWIF Wrapper Tool is working correctly!"
