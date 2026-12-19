# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed
- **AHB / AHB-Lite bus HREADY input (#48)**: ``ahb-flat`` and ``ahblite-flat`` have
  a new input port, ``s_ahb_hready_in`` (``HREADY_IN`` on ``ahb_intf``), the bus
  HREADY from the interconnect. An address phase is taken only when it is high, so
  the register block can share a bus with other slaves: before, it took an address
  phase held behind another slave's wait states early, and could decode it twice.
  ``s_ahb_hready`` is still the slave's HREADYOUT output. **Existing instantiations
  must connect the new port**; tie it high if the register block is the only slave.
- **Tests track the latest cocotb**: `requirements.txt` now asks for
  `cocotb>=2.0.1`, and the `COCOTB_REV` switch is gone from `tests.mak`,
  `test_all.sh` and CI. The cocotb 1.x compatibility shims (`units=`,
  `MODULE`) are removed. The earlier cocotb 2.0.0 + AXI4-Lite known issue
  is resolved.

### Added
- **AHB stress tests**: ``test_ahb_stress``, ``test_ahblite_stress`` and
  ``test_ahb5_stress`` drive each AHB interface at pin level
  (``tests/interfaces/ahb_pin_master.py``) with overlapping address and data
  phases, random IDLE gaps, sub-word sizes, wait states and ERROR responses, and
  for AHB5 exclusive accesses from two masters. Reads are checked against a
  register model, a protocol checker runs every cycle, and the core must decode
  exactly one request per transfer. They run with the ``ahb-flat`` CI leg.
- **AHB5 SystemVerilog interface**: ``hdl-src/ahb5_intf.sv`` and
  ``AHB5_Cpuif``. ``--cpuif ahb5-flat --struct-wrapper`` now gives the struct top
  an ``ahb5_intf.slave`` port, like the other buses (it kept flat ports before),
  and the struct test flow accepts ``CPUIF=ahb5``. ``test_ahb5_stress`` uses it
  under ``STRUCT=1``.
- **STRUCT=1 cocotb flow**: etana flat core, regblock struct top, and
  ``regblock_wrapper`` flattening (``make struct`` + Verilator/xezim), mirroring
  ``REGBLOCK=1`` but using PeakRDL-etana RTL throughout.
- **`--struct-wrapper`**: Optional regblock-compatible top module and package
  wrapping the flat etana core (`<module>_flat.sv`). The struct generators are
  vendored from ``peakrdl-regblock`` (LGPL-3.0), so this no longer requires the
  ``peakrdl-regblock`` package at runtime; it is a test-only parity oracle
  (``pip install peakrdl-etana[test]``). Use
  ``--struct-wrapper-cpuif intf`` (default) or ``flat``.
- **CDC registers (``cdc_clk``)**: Cross-domain storage with the toggle handshake
  written into the generated module. UDPs ``cdc_clk``, ``cdc_fast_mode_en``,
  and ``cdc_nstages`` on the destination clock; write/read
  atomic groups via ``buffer_writes`` / ``buffer_reads`` and triggers; register and
  regfile arrays with scalar triggers. Group members may be wider than
  ``accesswidth``. ``cdc_fast_mode_en`` on the clock adds a runtime
  ``<clock>_fast_mode_en`` input. ``--sync-cell NAME`` instantiates a project
  synchronizer (ports ``q``, ``d``, ``clk``, and ``rst`` or ``rst_n`` matching
  ``--default-reset``; parameters ``NSTAGES``, ``RESET_VAL``); otherwise the
  synchronizer flops are inline. Cocotb suites under
  ``tests/test_cdc*``; elaboration rules in ``tests/test_cdc_validate.py``. Documented
  in ``docs/udps/cdc.rst``. Expanded user guide and example RDL download in that page;
  alignment with community PR #14 tracked in ``docs/dev_notes/cdc_pr14_alignment.md``.
- **CDC scan test (``--test-mode PIN``)**: Active-high input that, at 1, drives
  every generated CDC reset from the block reset (muxes outside the
  synchronizers). In ``rst`` / ``rst_n`` the muxed net is ``cdc_<clk>_bus_rst``.
  Cocotb suite ``tests/test_cdc_test_mode``; Verilator lint
  ``test_lint_test_mode``. Without the option the generated RTL is unchanged.
- **CDC integration tests (PR #14 gap closure)**: ``tests/test_cdc_sync_cell`` for
  ``--sync-cell``; ``tests/test_cdc_example``; pr14-scale ``tests/test_cdc_groups``
  (multi-domain design, D4 snapshot RTL checks); full ``tests/test_cdc`` cocotb
  harness (Makefile ``CDC_*``); ``cdc_reset_tb`` helpers and four reset-style suites
  per reset polarity. Yosys flows accept ``YOSYS_EXTRA_SOURCES`` (sync-cell
  testbench module).
- **CPU Interface Error Response Testing**: New `test_cpuif_err_rsp` test suite validating error signaling for:
  - Unmapped address access
  - Forbidden read/write operations (read-only, write-only registers)
  - External registers and memories error handling
  - Support for APB4, AXI4-Lite, AHB, and Passthrough interfaces
- **Error Response Validation**: Enhanced bus wrappers with `error_expected` parameter:
  - `AxiWrapper`: Validates `rresp`/`bresp` signals for AXI4-Lite error responses
  - `AHBMasterDX`: Validates `hresp` signals for AHB error responses
  - `PassthroughMaster`: Validates `rd_err`/`wr_err` signals
- **Version-Agnostic Wrapper Generator**: Dynamic CPU interface detection in `generate_wrapper.py`
  - Gracefully handles missing interfaces in different peakrdl-regblock versions
  - Auto-detects available interfaces (APB3, APB4, AXI4-Lite, AHB, Avalon, OBI, Passthrough)
  - Provides helpful error messages listing available interfaces
- **External Register Emulators**: Python-based emulators for external components testing
  - Auto-detection of field naming differences (regblock vs etana)
  - Support for read-write, read-only, and write-only registers
  - Support for read-write, read-only, and write-only memories

### Changed
- **HWIF wrapper tool no longer needs ``peakrdl-regblock``**: it defaults to
  PeakRDL-etana's exporter and CPUIF classes (``--exporter etana``), and generates
  from ``--struct-wrapper`` directly. ``--exporter regblock`` opts into the
  regblock parity baseline and is what ``tests.mak``'s ``regblock`` target now
  passes explicitly. The struct flow (``--existing-module``) imports neither
  package's regblock modules. ``peakrdl-hwif-wrapper`` depends on
  ``peakrdl-etana``; regblock moved to an optional ``regblock`` extra.
- ``test_standalone.sh`` no longer hardcodes an absolute regblock checkout or
  verilator path: it resolves the checkout's own ``hdl-src`` and uses
  ``$VERILATOR``/``PATH``.

### Fixed
- **AHB request decoded more than once (#18)**: ``ahb-flat``, ``ahblite-flat`` and
  ``ahb5-flat`` held ``cpuif_req`` high until the acknowledge, so a transfer with
  read latency (``--rt-read-response``, ``--rt-read-fanin``) was decoded twice.
  Read side effects (``rclr``, counters) happened twice, and the extra acknowledge
  completed the next pipelined read early with the wrong data. ``cpuif_req`` now
  pulses once per transfer and is held only while the core stalls it.
- **Two-cycle AHB ERROR response (#23)**: ``HRESP`` = ERROR was given in a single
  cycle. All three AHB interfaces now drive ``HREADY`` low with ERROR, then
  ``HREADY`` high with ERROR, and take no address phase in the first cycle.
- **AHB sub-word read data on its byte lanes (#24)**: byte and halfword reads were
  shifted to the low bits of ``HRDATA``. Read data is now returned on its AMBA
  byte lanes, as write data already was. Logic that relied on the shifted data
  must take it from the addressed lanes instead.
- **AHB-Lite back-to-back transfers (#25)**: the address phase that arrives in
  the last cycle of the previous transfer's data phase is now taken on that
  edge (accepted on the acknowledge since ``17a14ba``), and the new stress tests
  cover it with stalled data phases.
- **AHB5 exclusive monitor (#26)**: ``HMASTER`` is captured in the address phase,
  with ``HEXCL``, so the reservation and the exclusive-write check use the master
  that issued the transfer. An exclusive read that gets ERROR makes no
  reservation, and ``HEXOKAY`` is high only for a successful exclusive transfer
  (it was high for every non-exclusive transfer).
- **``ahb5-flat`` on the command line (#43)**: the AHB5 interface was documented
  but could not be selected with ``--cpuif ahb5-flat``. Its documentation page is
  now in the index.
- **Verilator-friendly generated RTL**: Omit unused decode strobes and internal write
  datapath nets on read-only designs; tie off required-but-unread CPUIF inputs with
  ``unused*`` nets; skip empty address-decode ``always @(*)`` blocks (``ALWNEVER`` on
  minimal maps such as ``tests/test_simple``).
- **Struct wrapper AHB CI**: ``generate_wrapper.py`` resolved interface RTL only
  from installed packages, so a wheel install (as in CI) could not find
  ``ahb_intf.sv``/``ahblite_intf.sv`` and every AHB struct test aborted. It now
  searches ``$PEAKRDL_ETANA_HDL_SRC``, the repo checkout that owns the script
  (``<repo>/hdl-src``), then the installed packages, and no longer requires
  ``peakrdl-regblock`` to be importable. The ``test_ahb_pipeline`` external-reg
  emulator also discovers the flattened ``hwif_out_<reg>_wr_data_<field>`` name
  instead of hard-coding a field from an unrelated RDL, and
  ``test_field_reset_hier`` is skipped for xezim AHB-Lite runs (HRDATA is X
  during a write to an unreset field, which the cocotbext-ahb BFM cannot log).
- **CDC domain reset polarity**: Domain reset follows ``--default-reset`` (``cdc_<clk>_dst_rst``
  or ``cdc_<clk>_dst_rst_n`` from the reset synchronizer). No inverter or OR on
  that assign, except the ``--test-mode`` mux, which keeps the same polarity.
  Domain flops and inline synchronizers use the same polarity; synchronous bus
  resets are registered on ``clk`` before the domain reset chain. Breaking change
  to the ``--sync-cell`` interface (``RESET_VAL``, reset port naming). Covered by
  ``test_cdc_domain_reset_polarity`` and the four ``test_cdc_rst*`` cocotb suites.
- **CDC (PR #15)**: Domain reset synchronizer clocked by the domain clock; read
  trigger readback returns only the trigger's fields; write-group reads mask
  non-readable bits; writable fields in a read trigger generate legal RTL;
  register-array handshake sized per element; write groups load members from
  bus-side shadows (trigger read crosses); fields without an RDL reset omit async
  reset in the domain and in write-member copies (matches bus-side field logic).
  ``cpuif_reset`` frees a bus stalled on a stopped domain clock (ownership flags;
  see ``docs/dev_notes/cdc_cpuif_reset_firmware.md``). Covered by
  ``tests/test_cdc*``, ``tests/test_cdc_cpuif_reset``, and
  ``tests/test_cdc_validate``.
- **Wishbone stall/capture (PR #14 F1/F2)**: Wishbone CPUIF exports of blocks with CDC
  registers use the registered ``is_active`` request path and stall-through-reset
  behavior; non-CDC designs use the combinational path again.
  ``tests/test_wishbone_pipeline`` and ``tests/test_wishbone_stream`` updated.
- **Wide multi-field external registers**: A field above the first subword was sliced from `decoded_wr_data` at its absolute bit position, past the bus, and each subword's readback assigned the undeclared register-level `rd_data`. Writes now use the field's position inside its subword, and readback reassembles the declared per-field `rd_data` ports into that subword. Covered by `tests/test_wide_ext_multifield`. (#10)
- **External regfile arrays**: Ports, the decode strobe, and the request outputs were scalar while the ack and readback logic indexed `[i0]`. Each element now has its own unpacked port, strobe, and request assignment, including the retimed path. The same array dimensions are applied to external addrmap and memory blocks, which share that request template. Array address compares, and `next_cpuif_addr`, use the CPU address width so Verilator does not widen a narrower literal to 32 bits. Covered by `tests/test_ext_regfile_array`. (#9)
- **Retimed read fanin** (`--rt-read-fanin`): The registered readback copied whole unpacked arrays, which Icarus rejects, and it read `decoded_err` when that net is only declared with `--err-if-bad-addr` or `--err-if-bad-rw`. Copies are per element, and the error flop takes `'0` without those options. Covered by `tests/test_read_fanin_rt`. (#11)
- **Retimed external register arrays** (`--rt-external reg`): The registered request path reset the whole unpacked port array from every generate iteration, and the read/write request strobe was not indexed. Reset and the strobe now target that iteration's element. Covered by `tests/test_external_rt`. (#12)
- **Inherited `field_reset`**: A `field_reset` signal declared on an addrmap, a regfile, or above the top addrmap resets the fields under it. The nearest signal wins, and an explicit `resetsignal` on a field overrides it. Covered by `tests/test_field_reset_hier`.
- **AHB/AHB5/AHB-Lite sub-word writes**: Capture full ``HWDATA`` and strobe the
  active AMBA byte lane(s) from ``HSIZE`` + address offset. Previously the
  interface replicated ``HWDATA[7:0]`` (or the low halfword/word) across all
  lanes, which dropped data that compliant masters place on the active lane
  (e.g. byte at address ``+1`` on ``HWDATA[15:8]``).
- **Passthrough Interface with External Components**: Resolved timeout issues when using Passthrough interface with external registers/memories
  - Root cause: Driver incorrectly waited for both `ack` and `req_stall` to clear
  - Fix: Only wait for `ack` signal (req_stall prevents NEW requests, not completion of current request)
  - Affects: All tests using Passthrough with external components
- **External Buffer Logic** (Upstream commit 18cf2aa): Don't emit write/read-buffer logic for external components
  - External registers/memories handle their own buffering
  - Applied to `scan_design.py` buffer flag detection
  - Note: Buffer generators already had this check
- **Code Quality**: Cleaned up lint errors across codebase
  - Removed unused imports (`is_wide_single_field_register`, `RisingEdge`)
  - Fixed f-strings without placeholders
  - All code passes `pyflakes`, `ruff`, and `mypy` checks
- **Build System**: Updated Makefile to use modern `python -m build` instead of deprecated `setup.py sdist`
- **CI/CD**: Fixed PyPI release workflow to properly build packages with `pyproject.toml`

### Changed
- **Python minimum**: Raised required Python version from 3.8 to 3.10
- **Workflow Triggers**: Test workflows now skip execution on tag pushes (run on branches/PRs only)
  - Prevents redundant test runs when creating release tags
  - Maintains weekly scheduled runs and pull request testing
- **AXI Driver Refactoring**: Cleaned up `axi_wrapper.py`
  - Removed ~26 lines of dead/commented code
  - Removed debug methods
  - Improved maintainability

### Documentation
- **CDC user guide**: ``docs/udps/cdc.rst`` covers the handshake, groups, arrays,
  fast mode, reset polarity, ``--sync-cell``, ``--test-mode``, and the example
  design. CLI options are also in ``docs/configuring.rst``.
- **CDC PR #14 tracking**: ``docs/dev_notes/cdc_pr14_alignment.md`` lists merged
  items (including AHB HREADY high in reset, commit ``e4f718e``), prior ``dk_cdc`` work,
  and intentional exclusions (CI pins).
- **COCOTB_MIGRATION_GUIDE.md**: Comprehensive updates with Oct 2025 migration lessons
  - Field naming differences between regblock and etana
  - External emulator patterns and best practices
  - Error response handling guidelines
  - Passthrough timing considerations
- **Test Documentation**: Added detailed test descriptions and verification procedures
- **Code Comments**: Enhanced inline documentation for complex logic

## [0.22.0] - 2024-10-14

### Added
- **Template Generation** (`--generate-template`): Automatic generation of integration template modules
  - Generates `{module}_example.sv` showing how to instantiate the register block
  - APB interface at top-level as module ports
  - Hardware interface signals declared internally with `w_` prefix
  - Complete instantiation with all connections using leading comma style
  - Legal, lintable SystemVerilog ready to copy into your design

- **Hardware Interface Reports** (`--hwif-report`): Re-implemented for flattened signals
  - Generates `{module}_hwif.rpt` - Markdown table format
  - Generates `{module}_hwif.csv` - CSV format for tools
  - Maps RDL register fields to generated signal names
  - Includes addresses, widths, access types, and reset values

### Changed
- **Code Quality**: All code passes `mypy` type checking and lint checks
- **Testing**: Verified with simple and complex designs (PMBUS, DCDC)

---

## Release Notes

### Version 0.22.0 Highlights

This release focuses on developer experience improvements:

1. **Integration Made Easy**: Template generation eliminates manual signal declaration and instantiation
2. **Signal Traceability**: Hardware interface reports provide complete RDL-to-signal mapping
3. **Production Ready**: All features tested and linted to high quality standards

### Unreleased Highlights

This update adds CDC registers, reintroduces the struct top level, and continues the test and
compatibility work:

1. **CDC registers**: ``cdc_clk`` storage, ``--sync-cell``, and ``--test-mode`` (see ``docs/udps/cdc.rst``)
2. **Struct top level reintroduced**: ``--struct-wrapper`` brings back the regblock-style SystemVerilog struct interface as a wrapper around the Icarus-safe flat core
3. **Enhanced Testing**: Comprehensive CPU interface error response validation
4. **Better Compatibility**: Version-agnostic wrapper generator works with any peakrdl-regblock version
5. **Passthrough Fixed**: External component support now works correctly

---

## Migration Guide

### From 0.21.x to 0.22.0

No breaking changes. New features are opt-in via command-line flags.

### Updating Tests

If you use the Passthrough interface with external components, the timeout fix is automatically applied. No test changes needed.

---

## Links

- **Repository**: https://github.com/daxzio/PeakRDL-etana
- **Documentation**: https://peakrdl-etana.readthedocs.io/
- **Issue Tracker**: https://github.com/daxzio/PeakRDL-etana/issues
- **PyPI**: https://pypi.org/project/peakrdl-etana/
