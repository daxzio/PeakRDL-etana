"""Wishbone without CDC registers (the combinational cpuif path).

Covers pipelined write throughput, that STB outside a CYC cycle is ignored,
and sub-word accesses whose address carries byte-offset bits.
"""

import sys
from pathlib import Path

test_dir = Path(__file__).parent.parent
sys.path.insert(0, str(test_dir))

from cocotb import test
from cocotb.triggers import RisingEdge, Timer
from cocotb.utils import get_sim_time

from cdc_tb import BUS_PERIOD_PS
from tb_base import testbench
from test_wishbone_pipeline.test_dut import PinMaster

R0, R1 = 0x0, 0x4
N_WRITES = 16
MAX_CYCLES = N_WRITES + 1


class TimedMaster(PinMaster):
    """PinMaster that also records the time of each acknowledge."""

    def __init__(self, dut):
        super().__init__(dut)
        self.ack_times: list[int] = []

    async def _monitor(self):
        while True:
            await Timer(BUS_PERIOD_PS - 1, "ps")
            if int(self.dut.wb_ack.value):
                self.acks.append(
                    (int(self.dut.wb_idat.value), int(self.dut.wb_err.value))
                )
                self.ack_times.append(get_sim_time("ps"))
            await Timer(1, "ps")


@test()
async def test_write_stream(dut):
    tb = testbench(dut)
    master = TimedMaster(dut)
    await master.start()

    start = int(get_sim_time("ps"))
    for i in range(N_WRITES):
        await master.request(1, 4 * (i % 2), 0x100 + i)
    await master.drain(N_WRITES)

    cycles = (int(master.ack_times[-1]) - start) // BUS_PERIOD_PS + 1
    dut._log.info(f"RESULT writes={N_WRITES} cycles={cycles}")
    assert (
        cycles <= MAX_CYCLES
    ), f"{N_WRITES} writes took {cycles} cycles, max {MAX_CYCLES}"

    await tb.intf.read(0x0, 0x100 + N_WRITES - 2)
    await tb.intf.read(0x4, 0x100 + N_WRITES - 1)


@test()
async def test_stb_without_cyc_ignored(dut):
    """STB with CYC low is not a transfer: no write, no ack."""
    tb = testbench(dut)
    master = PinMaster(dut)
    await master.start()

    dut.wb_cyc.value = 0
    dut.wb_stb.value = 1
    dut.wb_we.value = 1
    dut.wb_adr.value = R0
    dut.wb_odat.value = 0xDEADBEEF
    for _ in range(4):
        await RisingEdge(dut.clk)
    dut.wb_stb.value = 0
    dut.wb_we.value = 0
    for _ in range(4):
        await RisingEdge(dut.clk)

    assert not master.acks, f"ack outside a cycle: {master.acks}"
    await tb.intf.read(R0, 0)


@test()
async def test_subword_byte_offset(dut):
    """Byte-offset address bits select a lane via SEL, not a different register."""
    tb = testbench(dut)
    master = PinMaster(dut)
    await master.start()

    # Upper half-word of r1, addressed at its byte offset
    dut.wb_sel.value = 0xC
    await master.request(1, R1 + 2, 0xBEEF0000)
    # Byte 1 of r0
    dut.wb_sel.value = 0x2
    await master.request(1, R0 + 1, 0x00005A00)
    # Full-word read of r1 at a byte-offset address
    dut.wb_sel.value = 0xF
    await master.request(0, R1 + 3)
    await master.drain(3)
    assert master.acks[2][0] == 0xBEEF0000, f"read r1+3: {master.acks[2][0]:#x}"

    await tb.intf.read(R0, 0x00005A00)
    await tb.intf.read(R1, 0xBEEF0000)
