include ../tests.mak

# Struct stack: flat core + regblock struct top + cocotb.
#
# Verilator still needs the flattening wrapper (regblock_wrapper).
# xezim can attach cocotb directly to the struct top when the CPUIF is an
# interface (apb4, not apb4-flat).
#
#   make clean struct sim STRUCT=1 CPUIF=apb4 SIM=verilator
#   make clean struct sim STRUCT=1 CPUIF=apb4 SIM=xezim

.PHONY: sim-struct-verilator sim-struct-xezim-direct
sim-struct-verilator:
	$(MAKE) clean struct sim STRUCT=1 CPUIF=apb4 SIM=verilator

sim-struct-xezim-direct:
	$(MAKE) clean struct sim STRUCT=1 CPUIF=apb4 SIM=xezim

sim-struct-xezim-ahblite:
	$(MAKE) clean struct sim STRUCT=1 CPUIF=ahblite SIM=xezim

sim-struct-xezim-ahb:
	$(MAKE) clean struct sim STRUCT=1 CPUIF=ahb SIM=xezim
