[![Documentation Status](https://readthedocs.org/projects/peakrdl-etana/badge/?version=latest)](http://peakrdl-etana.readthedocs.io)
[![Test PeakRDL Etana verilator](https://github.com/daxzio/PeakRDL-etana/actions/workflows/test_etana_verilator.yml/badge.svg)](https://github.com/daxzio/PeakRDL-etana/actions/workflows/test_etana_verilator.yml)
[![Coverage Status](https://coveralls.io/repos/github/daxzio/PeakRDL-etana/badge.svg?branch=main)](https://coveralls.io/github/daxzio/PeakRDL-etana?branch=main)
[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/peakrdl-etana.svg)](https://pypi.org/project/peakrdl-etana)

# PeakRDL-etana

**A SystemVerilog register block generator with flattened signal interface**

PeakRDL-etana is a powerful register block generator that creates SystemVerilog modules from SystemRDL register descriptions. Its core output is a **flattened signal architecture** that provides individual signal ports for each hardware interface signal, making integration straightforward in various design flows.

PeakRDL-etana also reintroduces the ability to generate a **SystemVerilog struct-based top level** (the style that upstream `peakrdl-regblock` produces). The struct top is *not* a separate register block — it is a thin **wrapper around the same Icarus-safe flat core**, so the two views of a design are bit-for-bit equivalent. See [Struct top level](#struct-top-level) below.

## Signal Interface Architecture

The flat core is the foundation of every etana design. PeakRDL-etana uses a flattened signal interface approach instead of SystemVerilog structs:

```systemverilog
// Generated interface with individual signals
input wire [7:0] hwif_in_my_reg_my_field,
output logic [7:0] hwif_out_my_reg_my_field,
input wire hwif_in_my_reg_my_field_enable,
output logic hwif_out_my_reg_my_field_ready,

// Direct signal usage - no struct dereferencing needed
assign my_signal = hwif_in_my_reg_my_field;
assign hwif_out_my_reg_my_field_ready = processing_complete;
```

This approach eliminates the need for complex struct hierarchies and provides:
- **Direct signal access** - No struct dereferencing required
- **Tool compatibility** - Works with synthesis and simulation tools; generated RTL omits unused decode logic and avoids common Verilator ``-Wall`` noise (e.g. dead strobes on read-only blocks)
- **Clear naming** - Hierarchical signal names maintain organization
- **Easy integration** - Simple wire connections in parent modules

## Struct Top Level

The original `peakrdl-regblock` presented the hardware interface as SystemVerilog structs
(`hwif_in.reg.field`, `hwif_out.reg.field`). Etana originally dropped that in favour of flattened
signals, but the struct-based top level is now **reintroduced as an opt-in wrapper** — not as a
second, independently generated design.

With `--struct-wrapper`, etana emits a `peakrdl-regblock`-compatible top module that *instantiates
the unchanged flat core*, so you get the struct interface back without giving up the tool
compatibility of the flat core:

```
<module>_flat.sv    The flat core (unpacked arrays; Icarus Verilog-safe). This is the
                    register block. Every design, struct or not, is this module.
<module>.sv         Struct top level: wraps <module>_flat.sv behind hwif_in / hwif_out
                    struct ports (types from <module>_pkg.sv).
<module>_pkg.sv     SystemVerilog package defining the hwif_in_t / hwif_out_t structs.
<module>_wrapper.sv Flattening wrapper for cocotb testbenches (presents the flat
                    signal interface on top of the struct top).
```

```bash
# Flattened top level (default)
peakrdl etana my_registers.rdl -o out/

# Struct top level — a wrapper around the same Icarus-safe flat core
peakrdl etana my_registers.rdl -o out/ --struct-wrapper

# Struct top level with SystemVerilog interface CPU ports (user-supplied hdl-src defs)
peakrdl etana my_registers.rdl -o out/ --struct-wrapper --struct-wrapper-cpuif intf

# Struct top level with flattened CPU bus signals on the wrapper
peakrdl etana my_registers.rdl -o out/ --struct-wrapper --struct-wrapper-cpuif flat
```

Use `--struct-wrapper-cpuif intf` for SystemVerilog interface CPU ports (user-supplied `hdl-src`
definitions, as with regblock), or `flat` to keep flattened bus signals on the wrapper. The struct
top and the flat core are functionally identical — only the hardware-interface port style differs.

### Array Signal Format

PeakRDL-etana generates array signals using **unpacked array format** (dimensions after the signal name):

```systemverilog
// Unpacked array format (etana output)
output logic [31:0] hwif_out_data [7:0];  // Array of 8 32-bit values
input wire [7:0] hwif_in_ack [31:0];      // Array of 32 8-bit values
```

This format is used instead of packed arrays (`[7:0][31:0]`) due to limitations in Icarus Verilog's handling of packed multi-dimensional arrays. The unpacked format ensures compatibility with all simulation tools including Icarus Verilog, while maintaining the same functionality.

## Features

- **Flattened signal interface** - Individual ports for clean integration
- **Struct top level (opt-in)** - `--struct-wrapper` reintroduces a regblock-compatible struct top as a wrapper around the flat core (see [Struct top level](#struct-top-level))
- **Full SystemRDL 2.0 support** - Complete standard compliance
- **Multiple CPU interfaces** - AMBA APB, AHB, AXI4-Lite, Avalon, OBI, Wishbone, Passthrough, and more
- **CDC registers** - `cdc_clk` storage in another clock domain, with a toggle handshake in the generated module. See `docs/udps/cdc.rst`.
- **Integration templates** - Auto-generated example modules for easy integration
- **Signal documentation** - Comprehensive reports mapping RDL to signals
- **Comprehensive testing** - Cocotb-based test suite with CPU interface error validation
- **Error response handling** - Full support for bus error signaling (SLVERR, PSLVERR, HRESP)
- **External components** - Validated support for external registers and memories
- **Configurable pipelining** - Optimization options for high-speed designs
- **Enhanced safety checks** - Width validation and assertion guards
- **Optimized field logic** - Improved reset handling and interrupt management
- **Flexible addressing** - Support for various memory maps and alignments

## Installation

### From Source

```bash
# Clone the repository
git clone https://github.com/daxzio/PeakRDL-etana.git
cd PeakRDL-etana

# Install in development mode
pip install -e .
```

### From PyPI

```bash
pip install peakrdl-etana
```

## Quick Start

```bash
# Generate a register block from SystemRDL
peakrdl etana my_registers.rdl -o output_dir/

# Specify CPU interface type
peakrdl etana my_registers.rdl --cpuif axi4-lite-flat -o output_dir/

# Flatten nested address map components
peakrdl etana my_registers.rdl --flatten-nested-blocks -o output_dir/

# Generate integration template and signal reports
peakrdl etana my_registers.rdl --generate-template --hwif-report -o output_dir/

# Enable CPU interface error responses
peakrdl etana my_registers.rdl --cpuif apb4-flat --err-if-bad-addr --err-if-bad-rw -o output_dir/

# Complete workflow with all features
peakrdl etana my_registers.rdl \
    --cpuif apb4-flat \
    --in-str i --out-str o \
    --default-reset arst_n \
    --flatten-nested-blocks \
    --generate-template \
    --hwif-report \
    --err-if-bad-addr \
    --err-if-bad-rw \
    -o output_dir/
```

## Usage Example

Given a simple SystemRDL file:

```systemrdl
addrmap my_block {
    reg status_reg {
        field {
            hw = w;
            sw = r;
        } ready[0:0];

        field {
            hw = w;
            sw = r;
        } error[1:1];
    } status @ 0x0;

    reg control_reg {
        field {
            hw = r;
            sw = rw;
        } enable[0:0];
    } control @ 0x4;
};
```

PeakRDL-etana generates a SystemVerilog module with flattened signals:

```systemverilog
module my_block (
    // Clock and reset
    input wire clk,
    input wire rst,

    // CPU interface (APB example)
    input wire psel,
    input wire penable,
    input wire pwrite,
    input wire [31:0] paddr,
    input wire [31:0] pwdata,
    output logic pready,
    output logic [31:0] prdata,
    output logic pslverr,

    // Hardware interface - flattened signals
    input wire hwif_in_status_ready,
    input wire hwif_in_status_error,
    output logic hwif_out_control_enable
);
```

## Command Line Options

### CPU Interface
- `--cpuif <interface>` - Select flattened CPU interface (default: `apb4-flat`). Built-ins: `apb3-flat`, `apb4-flat`, `ahblite-flat`, `ahb-flat`, `ahb5-flat`, `axi4-lite-flat`, `avalon-mm-flat`, `obi-flat`, `wishbone-flat`, `passthrough`

### Struct Top Level
- `--struct-wrapper` - Reintroduce a regblock-compatible SystemVerilog struct top level as a wrapper around the flat core (see [Struct top level](#struct-top-level)).
- `--struct-wrapper-cpuif {intf|flat}` - CPU port style on the struct top: `intf` for SystemVerilog interface ports (user-supplied `hdl-src` definitions), `flat` for flattened bus signals (default: `intf`).

### Hardware Interface Customization
- `--in-str <prefix>` - Customize input signal prefix (default: `hwif_in`)
- `--out-str <prefix>` - Customize output signal prefix (default: `hwif_out`)

### Reset Configuration
- `--default-reset <style>` - Set default reset style (rst, rst_n, arst, arst_n)

### CDC
- `--sync-cell <module>` - Instantiate `<module>` for each CDC synchronizer instead of inline flops. The cell has ports `q`, `d`, `clk`, and `rst` or `rst_n` (matching `--default-reset`), plus parameters `NSTAGES` and `RESET_VAL`.
- `--test-mode <pin>` - Add an active-high input that, at 1, drives every generated CDC reset from the block reset (scan test). Hold the pin at 0 in functional mode.

### Pipeline Optimization
- `--rt-read-fanin` - Retime the readback mux (helps large read fan-in)
- `--rt-read-response` - Add a retiming register on the read path back to the CPU interface
- `--rt-external <targets>` - Retime outputs to external components (`reg`, `regfile`, `mem`, `addrmap`, `all`)

### Module Naming and Addressing
- `--module-name <name>` - Override the generated SystemVerilog module name (PeakRDL `--rename` sets the addrmap export name)
- `--package-name <name>` - Override the package name when using `--struct-wrapper`
- `--type-style {lexical,hier}` - Flattened HWIF naming style (default: `lexical`)
- `--addr-width <n>` - Override CPU address port width

### Address Map Configuration
- `--flatten-nested-blocks` - Flatten nested regfile and addrmap components into parent address space instead of treating them as external interfaces. Memory blocks remain external per SystemRDL specification. Useful for simpler integration and better tool compatibility.

### Output and Documentation
- `--generate-template` - Generate an integration template module (`{module}_example.sv`) showing how to instantiate the register block with proper signal declarations. The template includes APB interface at top-level and hardware interface signals declared internally with `w_` prefix.
- `--hwif-report` - Generate hardware interface signal reports mapping RDL fields to flattened signal names. Produces both markdown (`.rpt`) and CSV (`.csv`) formats with signal names, widths, RDL paths, addresses, and access types.

### Other Options
- `-o, --output <dir>` - Specify output directory
- `--rename <name>` - Override top-level module name
- `--allow-wide-field-subwords` - Allow non-atomic writes to wide registers

## Documentation

Detailed documentation is available in the `docs/` directory, including:
- Interface specifications
- Signal naming conventions
- Integration guidelines
- Advanced configuration options
- CDC registers (`docs/udps/cdc.rst`)

## Testing

PeakRDL-etana includes comprehensive test frameworks:

### Test Framework

- **tests/** - Cocotb tests, one directory per case
  - CPU interface error responses
  - External registers and memories
  - Multiple CPU interfaces (APB, AXI4-Lite, AHB, Avalon, OBI, Wishbone, Passthrough)
  - CDC registers (`tests/test_cdc*`, plus `pytest tests/test_cdc_validate.py`)


### Quick Start (cocotb)

```bash
cd tests/test_simple

# Etana (default)
make

# Regblock reference
make clean regblock sim SIM=verilator REGBLOCK=1

# CDC suite (etana only)
cd ../test_cdc && make
```

## Contributing

Contributions are welcome! Please see `CONTRIBUTING.md` for development guidelines and coding standards.

## License

This project is licensed under the LGPL-3.0 license. See the LICENSE file for details.

---

## Project Origins

PeakRDL-etana is derived from [PeakRDL-regblock](https://github.com/SystemRDL/PeakRDL-regblock) v0.22.0 (December 2024), with applicable logic fixes through v1.3.1 (`ed07496`). The key innovation is the replacement of SystemVerilog struct-based interfaces with individual flattened signals, so the flat core stays portable to Icarus Verilog and every other tool. Because teams still rely on the struct interface, `--struct-wrapper` reintroduces the struct-based top level as a thin wrapper around that same flat core. CDC registers (`cdc_clk`) are etana-only; see `docs/udps/cdc.rst` and the Unreleased section of `CHANGELOG.md`.

**Why the flattened interface approach?**
- **Broader tool support** - Some synthesis and simulation tools have limitations with complex structs
- **Icarus Verilog compatibility** - The flat core uses unpacked arrays, which Icarus can elaborate
- **Simplified integration** - Direct signal connections without struct knowledge
- **Legacy compatibility** - Easier integration with existing designs expecting individual signals
- **Debugging clarity** - Individual signals are easier to trace and debug

**Why reintroduce the struct top level as a wrapper?**
- **Backward compatibility** - Existing `peakrdl-regblock` integrators can keep their struct-based testbenches and glue
- **One source of truth** - The struct top is a wrapper, not a second implementation, so flattened and struct views can never diverge
- **Best of both worlds** - Struct ergonomics where you want them, Icarus-safe flat core underneath
