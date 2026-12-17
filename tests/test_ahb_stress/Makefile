# Pipelined AHB stress test. The bus interface is fixed per directory:
# test_ahblite_stress and test_ahb5_stress run the same tests on the other
# AHB variants.
override CPUIF := ahb-flat
PEAKRDL_ARGS += --rt-read-response --err-if-bad-addr --err-if-bad-rw

include ../tests.mak
