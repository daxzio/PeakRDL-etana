.. _peakrdl_cfg:

Configuring PeakRDL-etana
=========================

If using the `PeakRDL command line tool <https://peakrdl.readthedocs.io/>`_,
some aspects of the ``etana`` exporter have additional configuration options
available via the PeakRDL TOML file.

All regblock-specific options are defined under the ``[regblock]`` TOML heading.

.. data:: cpuifs

    Mapping of additional CPU Interface implementation classes to load.
    The mapping's key indicates the cpuif's name.
    The value is a string that describes the import path and cpuif class to
    load.

    For example:

    .. code-block:: toml

        [regblock]
        cpuifs.my-cpuif-name = "my_cpuif_module:MyCPUInterfaceClass"


.. data:: default_reset

    Choose the default style of reset signal if not explicitly
    specified by the SystemRDL design. If unspecified, the default reset
    is active-high and synchronous.

    Choice of:

        * ``rst`` (default)
        * ``rst_n``
        * ``arst``
        * ``arst_n``

    For example:

    .. code-block:: toml

        [regblock]
        default_reset = "arst"


Command Line Options
====================

The following command-line options are available when using the PeakRDL command line tool:

CPU Interface Selection
-----------------------

.. option:: --cpuif <interface>

    Select the CPU interface protocol. All interfaces use **flattened signals** (individual ports)
    rather than SystemVerilog structs.

    Available options:

    * ``apb3-flat`` - AMBA APB3 interface (flattened signals)
    * ``apb4-flat`` - AMBA APB4 interface (flattened signals) **[default]**
    * ``ahblite-flat`` - AMBA AHB-Lite interface (flattened signals)
    * ``ahb-flat`` - AMBA AHB interface (flattened signals, shared bus stall support)
    * ``axi4-lite-flat`` - AMBA AXI4-Lite interface (flattened signals)
    * ``avalon-mm-flat`` - Avalon Memory-Mapped interface (flattened signals)
    * ``obi-flat`` - Open Bus Interface (flattened signals)
    * ``wishbone-flat`` - Wishbone B4 Classic interface (flattened signals)
    * ``passthrough`` - Direct internal protocol passthrough

    .. note::
        PeakRDL-etana generates a **flattened signal interface**. This is the key
        architectural difference from PeakRDL-regblock. All ``-flat`` variants use
        individual signal ports (e.g., ``s_apb_psel``, ``s_apb_pready``) instead of
        SystemVerilog interface types. A regblock-compatible **struct top level** is
        available as an opt-in wrapper via ``--struct-wrapper``; see :ref:`struct-top-level`.

Struct Top Level
----------------

.. option:: --struct-wrapper

    Reintroduce a ``peakrdl-regblock``-compatible SystemVerilog struct top level as a
    **wrapper around the flat core**. The struct top instantiates ``<module>_flat.sv``
    behind ``hwif_in`` / ``hwif_out`` struct ports, so the struct and flattened views of
    a design are functionally identical.

    This emits four files: ``<module>_flat.sv`` (the flat core), ``<module>.sv`` (the
    struct top), ``<module>_pkg.sv`` (the struct type definitions), and
    ``<module>_wrapper.sv`` (a flattening wrapper used by the cocotb testbenches).

    See :ref:`struct-top-level` for the generated file layout.

.. option:: --struct-wrapper-cpuif {intf|flat}

    Select the CPU port style on the struct top level (used with ``--struct-wrapper``).

    * ``intf`` — SystemVerilog interface CPU ports, using your user-supplied ``hdl-src``
      definitions (as upstream regblock does). This is the default.
    * ``flat`` — keep flattened CPU bus signals (e.g. ``s_apb_psel``, ``s_apb_pready``)
      on the struct top instead of interface ports.

Hardware Interface Customization
---------------------------------

.. option:: --in-str <prefix>

    Customize the prefix for hardware interface input signals. Default is ``hwif_in``.

    Example:

    .. code-block:: bash

        peakrdl etana design.rdl --in-str my_hw_in -o output/

.. option:: --out-str <prefix>

    Customize the prefix for hardware interface output signals. Default is ``hwif_out``.

    Example:

    .. code-block:: bash

        peakrdl etana design.rdl --out-str my_hw_out -o output/

Reset Configuration
-------------------

.. option:: --default-reset <style>

    Choose the default style of reset signal if not explicitly specified by the SystemRDL design.

    Choices:

    * ``rst`` - Synchronous, active-high (default)
    * ``rst_n`` - Synchronous, active-low
    * ``arst`` - Asynchronous, active-high
    * ``arst_n`` - Asynchronous, active-low

CDC
---

These options apply only when the design has registers with ``cdc_clk``.
Behavior, the synchronizer cell ports, and scan-test rules are in :ref:`cdc`.

.. option:: --sync-cell <module>

    Instantiate ``<module>`` for each CDC synchronizer instead of inline flops.
    Ports are ``q``, ``d``, ``clk``, and ``rst`` or ``rst_n`` (the one that matches
    ``--default-reset``). Parameters are ``NSTAGES`` and ``RESET_VAL``.

.. option:: --test-mode <pin>

    Add an active-high input ``<pin>``. At 1, the block reset drives every
    generated CDC reset, so a scan test can release domain flops without the
    domain clock. Hold the pin at 0 in functional operation, and treat it as a
    constant 0 in timing and CDC checks.

Pipeline Optimization
---------------------

.. option:: --rt-read-fanin

    Insert a retiming stage in the readback mux tree. Useful when many readable
    registers create a large combinational OR-reduction before the CPU interface.

.. option:: --rt-read-response

    Enable an additional retiming register between readback fan-in and the CPU
    interface response path. This can improve timing for high-speed designs.

.. option:: --rt-external <targets>

    Retime outputs to external components. Specify a comma-separated list of targets:
    ``reg``, ``regfile``, ``mem``, ``addrmap``, or ``all``.

Address Map Configuration
-------------------------

.. option:: --flatten-nested-blocks

    Flatten nested ``regfile`` and ``addrmap`` components into the parent address space
    instead of treating them as external interfaces. Memory (``mem``) blocks always remain
    external per SystemRDL specification.

    When this option is enabled:

    * Nested regfile and addrmap components are integrated directly into the parent module
    * No external bus interfaces are generated for these components
    * All registers become directly accessible through the top-level CPU interface
    * Simplifies integration and improves tool compatibility
    * Reduces interface complexity for deeply nested designs

    **Example:**

    .. code-block:: systemrdl

        regfile config_regs {
            reg setting1 @ 0x0;
            reg setting2 @ 0x4;
        };

        addrmap top {
            config_regs cfg @ 0x1000;  // Without --flatten: external interface
                                        // With --flatten: integrated registers
        };

    **Use Cases:**

    * Simpler designs that don't need hierarchical external interfaces
    * Legacy tool compatibility where external interfaces cause issues
    * Flat address space requirements
    * Reduced port count in top-level module

    **Note:** Memory blocks (``mem``) are always treated as external regardless of this option,
    as they require specialized memory interfaces per SystemRDL specification.

Error Response Configuration
----------------------------

.. option:: --err-if-bad-addr

    Generate error responses for accesses to unmapped addresses.

    When enabled, the CPU interface will signal an error (e.g., SLVERR, PSLVERR, HRESP)
    when software attempts to access an address that is not mapped to any register or memory.

    **Default:** Disabled (unmapped addresses return 0 for reads, ignore writes)

    **Supported CPU Interfaces:**

    * APB4: Asserts ``pslverr``
    * AXI4-Lite: Returns ``SLVERR`` on ``rresp``/``bresp``
    * AHB: Asserts ``hresp`` (ERROR response)
    * OBI: Asserts ``err``
    * Wishbone: Asserts ``wb_err``
    * Passthrough: Asserts ``rd_err``/``wr_err``

    **Example:**

    .. code-block:: bash

        peakrdl etana design.rdl --cpuif apb4-flat --err-if-bad-addr -o output/

    **Use Cases:**

    * Debug invalid software access patterns
    * Enforce strict address map compliance
    * Detect software bugs at runtime
    * Meet safety-critical requirements

.. option:: --err-if-bad-rw

    Generate error responses for forbidden read/write operations.

    When enabled, the CPU interface will signal an error when:

    * Software attempts to **read** a write-only register
    * Software attempts to **write** a read-only register

    **Default:** Disabled (forbidden reads return 0, forbidden writes are ignored)

    **Supported CPU Interfaces:**

    * APB4: Asserts ``pslverr``
    * AXI4-Lite: Returns ``SLVERR`` on ``rresp``/``bresp``
    * AHB: Asserts ``hresp`` (ERROR response)
    * OBI: Asserts ``err``
    * Wishbone: Asserts ``wb_err``
    * Passthrough: Asserts ``rd_err``/``wr_err``

    **Example:**

    .. code-block:: bash

        peakrdl etana design.rdl --cpuif apb4-flat --err-if-bad-rw -o output/

    **Use Cases:**

    * Catch software register access violations
    * Enforce register access policies
    * Validate software against hardware constraints
    * Improve system robustness

.. option:: --err-if-bad-addr --err-if-bad-rw

    Both options can be combined for comprehensive error checking:

    .. code-block:: bash

        peakrdl etana design.rdl --cpuif apb4-flat --err-if-bad-addr --err-if-bad-rw -o output/

    This configuration provides maximum error detection, signaling:

    * Unmapped address accesses
    * Forbidden read operations (write-only registers)
    * Forbidden write operations (read-only registers)

    **Testing:** Use the ``test_cpuif_err_rsp`` test to validate error response behavior
    across different CPU interfaces.

Advanced Options
----------------

.. option:: --module-name <name>

    Override the SystemVerilog module name for the generated register block.

.. option:: --package-name <name>

    Override the SystemVerilog package name when ``--struct-wrapper`` is used.

.. option:: --type-style {lexical|hier}

    Choose how flattened hardware interface signal names are formed. ``lexical``
    reuses names where hierarchical content matches; ``hier`` uses full hierarchical
    paths. Default is ``lexical``.

.. option:: --addr-width <n>

    Override the CPU interface address width. By default, width is sized from the
    register map (and at least one byte-lane bit).

.. option:: --hwif-report

    Write hardware-interface mapping reports (``.rpt`` and ``.csv``) alongside the RTL.

.. option:: --generate-template

    Emit ``{module}_example.sv`` with a minimal instantiation example.

.. option:: --allow-wide-field-subwords

    Allow software-writable fields to span multiple subwords without write buffering.
    This bypasses SystemRDL specification rule 10.6.1-f and enables non-atomic writes
    to wide registers.
