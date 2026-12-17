# The AHB stress tests (test_ahb_stress) on the AHB5 interface. Under STRUCT=1
# the struct top takes an ahb5_intf.slave port (hdl-src/ahb5_intf.sv), and the
# flattening wrapper gives the testbench the same s_ahb_* pins as ahb5-flat.
ifeq ($(STRUCT),1)
override CPUIF := ahb5
else
override CPUIF := ahb5-flat
endif
PEAKRDL_ARGS += --rt-read-response --err-if-bad-addr --err-if-bad-rw

include ../tests.mak
