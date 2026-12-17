#!/bin/bash
# source ../venv.2.0.0/bin/activate

# Parse command-line arguments
REGBLOCK=0
STRUCT=0
SIM="icarus"
YOSYS=0
CPUIF="apb4-flat"
GIT_CHECK=0
GHDL=0
NVC=0
XEZIM=0

for arg in "$@"; do
    case $arg in
        REGBLOCK=*)
            REGBLOCK="${arg#*=}"
            ;;
        STRUCT=*)
            STRUCT="${arg#*=}"
            ;;
        SIM=*)
            SIM="${arg#*=}"
            ;;
        YOSYS=*)
            YOSYS="${arg#*=}"
            ;;
        CPUIF=*)
            CPUIF="${arg#*=}"
            ;;
        GIT_CHECK=*)
            GIT_CHECK="${arg#*=}"
            ;;
        GHDL=*)
            GHDL="${arg#*=}"
            ;;
        NVC=*)
            NVC="${arg#*=}"
            ;;
        XEZIM=*)
            XEZIM="${arg#*=}"
            ;;
        *)
            echo "Unknown argument: $arg"
            echo "Usage: $0 [REGBLOCK=0|1] [STRUCT=0|1] [SIM=icarus|verilator|xezim] [YOSYS=0|1] [CPUIF=apb4-flat|apb4|axi4-lite|etc] [GIT_CHECK=0|1] [GHDL=0|1] [NVC=0|1] [XEZIM=0|1]"
            echo "xezim modes: REGBLOCK=1 SIM=xezim (regblock SV) | STRUCT=1 SIM=xezim (etana struct) | SIM=xezim (etana SV) | XEZIM=1 (VHDL)"
            echo "regblock interface CPUIF (wrapper flattens it): $0 REGBLOCK=1 CPUIF=apb4 SIM=xezim"
            echo "etana struct wrapper round-trip: $0 STRUCT=1 CPUIF=apb4 SIM=xezim"
            exit 1
            ;;
    esac
done

# Interface CPUIFs are regblock-only. The wrapper flattens apb4_intf / axi4lite_intf
# onto the cocotb top. REGBLOCK=0 keeps the etana run and does not accept these.
INTERFACE_CPUIFS="apb3 apb4 ahblite ahb axi4-lite avalon-mm obi wishbone"
case " ${INTERFACE_CPUIFS} " in
    *" ${CPUIF} "*)
        if [ "$REGBLOCK" -ne 1 ] && [ "$STRUCT" -ne 1 ]; then
            echo "CPUIF=${CPUIF} is only for regblock/struct testing. Pass REGBLOCK=1 or STRUCT=1."
            exit 1
        fi
        ;;
esac

# Determine target name for display
if [ "$REGBLOCK" -eq 1 ] && [ "$STRUCT" -eq 1 ]; then
    echo "REGBLOCK=1 and STRUCT=1 are mutually exclusive."
    exit 1
fi

if [ "$GHDL" -eq 1 ] || [ "$NVC" -eq 1 ] || [ "$XEZIM" -eq 1 ]; then
    TARGET_NAME="regblock-vhdl"
elif [ "$REGBLOCK" -eq 1 ]; then
    TARGET_NAME="regblock"
elif [ "$STRUCT" -eq 1 ]; then
    TARGET_NAME="struct"
else
    TARGET_NAME="etana"
fi

# Add synthesis indicator if YOSYS is enabled
if [ "$YOSYS" -eq 1 ]; then
    SYNTH_INDICATOR=" (synthesized)"
else
    SYNTH_INDICATOR=""
fi

echo "=== Testing All Tests with target=$TARGET_NAME$SYNTH_INDICATOR SIM=$SIM CPUIF=$CPUIF GIT_CHECK=$GIT_CHECK GHDL=$GHDL NVC=$NVC XEZIM=$XEZIM ==="
echo ""

# Upstream cocotb has no SIM=xezim; install the patched makefile beside the others.
if [ "$SIM" = "xezim" ] && command -v cocotb-config >/dev/null 2>&1; then
    repo_root="$(cd "$(dirname "$0")/.." && pwd)"
    if [ -f "${repo_root}/.github/xezim/Makefile.xezim" ]; then
        dest="$(cocotb-config --makefiles)/simulators"
        cp "${repo_root}/.github/xezim/Makefile.xezim" "${dest}/Makefile.xezim"
    fi
fi

# Define skip lists based on conditions
SKIP_TESTS=()

SKIP_TESTS+=("test_user_cpuif" "test_pkg_params")
SKIP_TESTS+=("test_template_report")
SKIP_TESTS+=("test_ahblite")
# SKIP_TESTS+=("test_ahb_pipeline")
SKIP_TESTS+=("test_loops")
SKIP_TESTS+=("test_index")
SKIP_TESTS+=("test_wide_external")
SKIP_TESTS+=("test_array_reset")
SKIP_TESTS+=("test_early_external_read" "test_early_external_mixed")
SKIP_TESTS+=("test_ahb5")

# Skip certain tests when REGBLOCK=1
if [ "$GHDL" -eq 1 ] || [ "$NVC" -eq 1 ] || [ "$XEZIM" -eq 1 ]; then
    SKIP_TESTS+=("test_addrmap")
    SKIP_TESTS+=("test_cpuif_err_rsp")
    SKIP_TESTS+=("test_ahb_pipeline")
    # field_reset hierarchy is covered for etana and PeakRDL-regblock, not VHDL.
    SKIP_TESTS+=("test_field_reset_hier")
fi
# xezim propagates X. HRDATA is don't-care during an AHB write response, but
# cocotbext-ahb reads it when logging every transfer. Writing an unreset field
# (test_field_reset_hier has one) leaves the readback mux X, so the BFM raises
# "Can't convert LogicArray to int". Verilator/icarus zero-fill X and pass.
if [ "$SIM" = "xezim" ]; then
    case " $CPUIF " in
        *" ahblite"*)
            SKIP_TESTS+=("test_field_reset_hier")
            ;;
    esac
fi
# Skip certain tests when REGBLOCK=1
if [ "$STRUCT" -eq 1 ]; then
    # External full-span mem functional readback (under investigation for struct stack).
    SKIP_TESTS+=("test_full_span_mem")
    # AHB5 has no SystemVerilog interface variant, so the struct wrapper
    # tool cannot build an ahb5-flat top.
    SKIP_TESTS+=("test_ahb5_stress")
fi
if [ "$REGBLOCK" -eq 1 ] || [ "$STRUCT" -eq 1 ]; then
    SKIP_TESTS+=("test_addrmap")
    # PeakRDL-regblock --rt-external reg assigns the unpacked hwif_out with
    # both blocking and non-blocking statements. Verilator rejects that
    # (BLKANDNBLK). SystemRDL/PeakRDL-regblock#224. Re-check on each upstream
    # sync; see cursor_help/UPSTREAM_SYNC_STATUS.md. VHDL and xezim still run it.
    if [ "$SIM" = "verilator" ]; then
        SKIP_TESTS+=("test_external_rt")
    fi
fi
# Skip certain tests when using specific simulators
# if [ "$SIM" = "verilator" ]; then
#     SKIP_TESTS+=("test_example")
# fi

# CDC cells and UDPs are etana-only. STRUCT=1 runs them too: the struct top and
# its flattening wrapper both pass through the flat hwif names, the CDC clocks,
# fast_mode_en, and the per-domain observability ports (cdc_<domain>_dst_acc_en,
# _dst_rst, _state). Deeper core nets are reached through cdc_tb.core_sig.
if [ "$REGBLOCK" -eq 1 ] || [ "$GHDL" -eq 1 ] || [ "$NVC" -eq 1 ] || [ "$XEZIM" -eq 1 ]; then
    SKIP_TESTS+=("test_cdc" "test_cdc_fast" "test_cdc_groups")
    SKIP_TESTS+=("test_cdc_array" "test_cdc_wide" "test_cdc_sync_cell" "test_cdc_example")
    SKIP_TESTS+=("test_cdc_rst" "test_cdc_rst_n" "test_cdc_arst" "test_cdc_arst_n")
    SKIP_TESTS+=("test_wishbone_pipeline" "test_wishbone_stream")
    SKIP_TESTS+=("test_cdc_trigger" "test_cdc_rw_rtrig" "test_cdc_cpuif_reset")
    SKIP_TESTS+=("test_cdc_test_mode")
fi

if [ "$CPUIF" != "wishbone-flat" ]; then
    SKIP_TESTS+=("test_wishbone_pipeline" "test_wishbone_stream")
fi

# The AHB stress tests fix their own interface (ahb-flat, ahblite-flat,
# ahb5-flat), so they run once, with the ahb-flat leg. They are etana-only.
AHB_STRESS_TESTS=("test_ahb_stress" "test_ahblite_stress" "test_ahb5_stress")
if [ "$CPUIF" != "ahb-flat" ]; then
    # SKIP_TESTS+=("test_ahblite")
    SKIP_TESTS+=("test_ahb_pipeline")
    SKIP_TESTS+=("${AHB_STRESS_TESTS[@]}")
fi
if [ "$REGBLOCK" -eq 1 ] || [ "$GHDL" -eq 1 ] || [ "$NVC" -eq 1 ] || [ "$XEZIM" -eq 1 ]; then
    SKIP_TESTS+=("${AHB_STRESS_TESTS[@]}")
fi

PASS_COUNT=0
FAIL_COUNT=0
SKIP_COUNT=0

# Arrays to track test names and their status
declare -a TEST_NAMES
declare -a TEST_STATUSES

for dir in test_*/; do
    if [ -f "$dir/Makefile" ] && [ -f "$dir/test_dut.py" ]; then
        test_name=$(basename "$dir")

        # Check if test should be skipped
        if [[ " ${SKIP_TESTS[@]} " =~ " ${test_name} " ]]; then
            echo "⏭️  Skipping $test_name (not applicable for $TARGET_NAME$SYNTH_INDICATOR)"
            SKIP_COUNT=$((SKIP_COUNT + 1))
            TEST_NAMES+=("$test_name")
            TEST_STATUSES+=("SKIP")
            echo ""
            continue
        fi

        echo "Testing $test_name..."

        # Choose target based on GHDL or REGBLOCK values
        if [ "$GHDL" -eq 1 ] || [ "$NVC" -eq 1 ] || [ "$XEZIM" -eq 1 ]; then
            target="regblock-vhdl"
        elif [ "$REGBLOCK" -eq 1 ]; then
            target="regblock"
        elif [ "$STRUCT" -eq 1 ]; then
            target="struct"
        else
            target="etana"
        fi

        # Add yosys target if enabled
        if [ "$YOSYS" -eq 1 ]; then
            target="$target yosys"
        fi

        # Two make invocations so etana-rtl/*.sv exists before sim parses it.
        make_vars="WAVES=0"
        if [ -n "$SIM" ]; then
            make_vars="$make_vars SIM=$SIM"
        fi
        if [ "$REGBLOCK" -eq 1 ]; then
            make_vars="$make_vars REGBLOCK=$REGBLOCK"
        fi
        if [ "$STRUCT" -eq 1 ]; then
            make_vars="$make_vars STRUCT=$STRUCT"
        fi
        if [ "$YOSYS" -eq 1 ]; then
            make_vars="$make_vars YOSYS=$YOSYS"
        fi
        if [ -n "$CPUIF" ]; then
            make_vars="$make_vars CPUIF=$CPUIF"
        fi
        if [ "$GIT_CHECK" -eq 1 ]; then
            make_vars="$make_vars GIT_CHECK=$GIT_CHECK"
        fi
        if [ "$GHDL" -eq 1 ]; then
            make_vars="$make_vars GHDL=$GHDL"
        fi
        if [ "$NVC" -eq 1 ]; then
            make_vars="$make_vars NVC=$NVC"
        fi
        if [ "$XEZIM" -eq 1 ]; then
            make_vars="$make_vars XEZIM=$XEZIM"
        fi

        (cd "$dir" && timeout 600 sh -c "make clean $target $make_vars && make sim $make_vars" > /tmp/${test_name}.log 2>&1)

        if grep -Eq "TESTS=[1-9][0-9]* PASS=[1-9][0-9]* FAIL=0" "/tmp/${test_name}.log" 2>/dev/null; then
            echo "  ✅ PASS"
            PASS_COUNT=$((PASS_COUNT + 1))
            TEST_NAMES+=("$test_name")
            TEST_STATUSES+=("PASS")
        else
            echo "  ❌ FAIL"
            FAIL_COUNT=$((FAIL_COUNT + 1))
            TEST_NAMES+=("$test_name")
            TEST_STATUSES+=("FAIL")
            echo ""
            echo "========== Log for $test_name =========="
            cat "/tmp/${test_name}.log"
            echo "========== End of $test_name log =========="
        fi
        echo ""
    fi
done

echo "=== Summary ==="
echo "PASS: $PASS_COUNT"
echo "FAIL: $FAIL_COUNT"
echo "SKIP: $SKIP_COUNT"
TOTAL_RUN=$((PASS_COUNT + FAIL_COUNT))
TOTAL_ALL=$((PASS_COUNT + FAIL_COUNT + SKIP_COUNT))
echo "Total: $TOTAL_RUN (of $TOTAL_ALL tests)"
echo ""
echo "=== Test Results Report ==="
for i in "${!TEST_NAMES[@]}"; do
    status="${TEST_STATUSES[$i]}"
    test_name="${TEST_NAMES[$i]}"
    case "$status" in
        PASS)
            echo "✅ PASS: $test_name"
            ;;
        FAIL)
            echo "❌ FAIL: $test_name"
            ;;
        SKIP)
            # Skip reporting skipped tests
            ;;
        *)
            echo "$status: $test_name"
            ;;
    esac
done

if [ "$FAIL_COUNT" -ne 0 ]; then
    exit 1
fi
