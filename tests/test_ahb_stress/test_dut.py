"""Pipelined AHB stress tests, shared by the AHB, AHB-Lite and AHB5 interfaces.

Transfers are driven at pin level by AhbPinMaster: overlapping address and
data phases, random IDLE gaps, sub-word sizes, ERROR responses with the next
transfer already on the bus, transfers to a second slave that hold the bus
HREADY low, and (AHB5) exclusive accesses from two masters.
Every completed transfer is checked against a register model, and the number
of requests the core decodes must equal the number of transfers.
"""

import random
import sys
from pathlib import Path

test_dir = Path(__file__).parent.parent
sys.path.insert(0, str(test_dir))

from cocotb import start_soon, test  # noqa: E402
from cocotb.triggers import RisingEdge, Timer  # noqa: E402

from interfaces.ahb_pin_master import (  # noqa: E402
    HRESP_ERROR,
    HRESP_OKAY,
    AhbPinMaster,
    AhbTxn,
)
from interfaces.clkreset import Clk  # noqa: E402

PERIOD_NS = 10
EXT_MAX_DELAY = 4

R_BASE, R_COUNT = 0x00, 8
RC = 0x20
RO, RO_VALUE = 0x24, 0x600DCAFE
M_BASE, M_COUNT = 0x40, 16
HOLE = 0x80
LAST = 0x100


class ExtMem:
    """External memory with a random ack delay; one request at a time."""

    def __init__(self, dut, clk, prefix: str = "m", max_delay: int = EXT_MAX_DELAY):
        self.dut = dut
        self.clk = clk
        self.max_delay = max_delay
        self.mem = [0] * M_COUNT
        self.req = getattr(dut, f"hwif_out_{prefix}_req")
        self.req_is_wr = getattr(dut, f"hwif_out_{prefix}_req_is_wr")
        self.addr = getattr(dut, f"hwif_out_{prefix}_addr")
        self.wr_data = getattr(dut, f"hwif_out_{prefix}_wr_data")
        self.wr_biten = getattr(dut, f"hwif_out_{prefix}_wr_biten")
        self.rd_data = getattr(dut, f"hwif_in_{prefix}_rd_data")
        self.rd_ack = getattr(dut, f"hwif_in_{prefix}_rd_ack")
        self.wr_ack = getattr(dut, f"hwif_in_{prefix}_wr_ack")
        self.rd_ack.value = 0
        self.wr_ack.value = 0
        self.rd_data.value = 0

    async def run(self):
        pending = None  # [is_wr, rdata, cycles_left]
        sample_ps = PERIOD_NS * 1000 - 1
        await RisingEdge(self.clk)
        while True:
            acking = pending is not None and pending[2] == 0
            self.rd_ack.value = int(acking and not pending[0])
            self.wr_ack.value = int(acking and pending[0])
            if acking and not pending[0]:
                self.rd_data.value = pending[1]
            await Timer(sample_ps, "ps")
            if acking:
                pending = None
            elif pending is not None:
                pending[2] -= 1
            if self.req.value.is_resolvable and int(self.req.value):
                if pending is not None:
                    raise AssertionError("external request while one is outstanding")
                idx = (int(self.addr.value) >> 2) % M_COUNT
                if int(self.req_is_wr.value):
                    biten = int(self.wr_biten.value)
                    data = int(self.wr_data.value)
                    self.mem[idx] = (self.mem[idx] & ~biten) | (data & biten)
                    pending = [True, 0, random.randint(0, self.max_delay)]
                else:
                    pending = [False, self.mem[idx], random.randint(0, self.max_delay)]
            await RisingEdge(self.clk)


class RegModel:
    """Expected behaviour of regblock.rdl as seen from the bus."""

    def __init__(self, ahb5: bool):
        self.words = {R_BASE + 4 * i: 0 for i in range(R_COUNT)}
        self.words.update({M_BASE + 4 * i: 0 for i in range(M_COUNT)})
        self.words[RC] = 0
        self.words[LAST] = 0
        self.ahb5 = ahb5
        self.excl = None  # (word address, master) of the exclusive reservation

    def check(self, txn: AhbTxn) -> bool:
        """Check a completed transfer; return whether it reached the core."""
        word = txn.addr & ~3
        lane = (txn.addr & 3) * 8
        mask = ((1 << (txn.size * 8)) - 1) << lane
        exp_exokay = 0

        mapped = word in self.words or word == RO
        bad = not mapped or (txn.write and word == RO)
        if txn.excl and txn.write:
            ok = self.excl == (word, txn.master)
            self.excl = None
            if not ok:
                # Failed exclusive store: not performed, OKAY with HEXOKAY low
                self._expect(txn, HRESP_OKAY, None, 0)
                return False
            exp_exokay = 1

        exp_resp = HRESP_ERROR if bad else HRESP_OKAY
        exp_rdata = None
        if txn.write and not bad:
            value = (txn.data << lane) & mask
            self.words[word] = (self.words[word] & ~mask) | value
            if self.excl is not None and self.excl[0] == word and not txn.excl:
                self.excl = None
        elif not txn.write and not bad:
            full = RO_VALUE if word == RO else self.words[word]
            exp_rdata = (full & mask) >> lane
            if word == RC:
                self.words[RC] = 0
            if txn.excl:
                self.excl = (word, txn.master)
                exp_exokay = 1
        self._expect(txn, exp_resp, exp_rdata, exp_exokay)
        return True

    def _expect(self, txn, resp, rdata, exokay) -> None:
        if txn.resp != resp:
            raise AssertionError(f"{txn}: HRESP={txn.resp}, expected {resp}")
        if rdata is not None and txn.rdata != rdata:
            hrdata = "X" if txn.hrdata is None else f"0x{txn.hrdata:08x}"
            raise AssertionError(
                f"{txn}: read 0x{txn.rdata or 0:x} (HRDATA {hrdata}),"
                f" expected 0x{rdata:x}"
            )
        if self.ahb5 and txn.exokay != exokay:
            raise AssertionError(f"{txn}: HEXOKAY={txn.exokay}, expected {exokay}")


class Bench:
    def __init__(self, dut):
        self.dut = dut
        self.ahb5 = hasattr(dut, "s_ahb_hready_resp")
        self.clk = Clk(dut, PERIOD_NS, clkname="clk")
        dut.rst.value = 1
        self.ext = ExtMem(dut, self.clk.clk)
        self.master = AhbPinMaster(dut, self.clk.clk, PERIOD_NS, ahb5=self.ahb5)
        self.model = RegModel(self.ahb5)

    async def start(self):
        await self.master.start()
        for _ in range(5):
            await RisingEdge(self.clk.clk)
        self.dut.rst.value = 0
        for _ in range(2):
            await RisingEdge(self.clk.clk)
        start_soon(self.ext.run())

    async def run(self, txns):
        def on_complete(txn):
            if txn.other:
                return
            # Failed exclusive stores never reach the core
            if self.model.check(txn):
                self.master.expected_reqs += 1

        done = await self.master.run(txns, on_complete)
        self.master.check_request_count()
        return done


def W(addr, data, size=4, gap=0, **kw):
    return AhbTxn(addr, True, data, size, gap, **kw)


def R(addr, size=4, gap=0, **kw):
    return AhbTxn(addr, False, 0, size, gap, **kw)


def O(wait, write=False, gap=0):
    """A transfer to another slave on the bus, which adds ``wait`` wait states."""
    return AhbTxn(LAST, write, 0, 4, gap, other=True, other_wait=wait)


@test()
async def test_back_to_back_reads(dut):
    """#18: a read with read latency must be decoded once, so the next read is not completed early."""
    tb = Bench(dut)
    await tb.start()
    await tb.run([W(R_BASE, 0xAA), R(R_BASE), R(R_BASE + 8)])
    await tb.run([W(R_BASE + 4, 0x11223344, gap=2), R(R_BASE + 4), R(R_BASE)])


@test()
async def test_read_clear_once(dut):
    """#18: a read-clear register read back to back returns its value, then zero."""
    tb = Bench(dut)
    await tb.start()
    await tb.run([W(RC, 0x5A5A0001), R(RC), R(RC)])


@test()
async def test_two_cycle_error(dut):
    """#23: an ERROR response takes two cycles, with the next transfer already on the bus."""
    tb = Bench(dut)
    await tb.start()
    await tb.run([W(R_BASE, 0x1234), R(HOLE), R(R_BASE)])
    await tb.run([W(RO, 0xFFFF), W(R_BASE + 4, 0x55), R(R_BASE + 4), R(RO)])


@test()
async def test_subword_read_lanes(dut):
    """#24: sub-word read data is returned on its byte lanes."""
    tb = Bench(dut)
    await tb.start()
    txns = [W(R_BASE + 8, 0x44332211)]
    txns += [R(R_BASE + 8 + i, size=1) for i in range(4)]
    txns += [R(R_BASE + 8, size=2), R(R_BASE + 10, size=2)]
    txns += [W(R_BASE + 9, 0xEE, size=1), W(R_BASE + 10, 0xCCDD, size=2)]
    txns += [R(R_BASE + 8), R(M_BASE + 3, size=1)]
    await tb.run(txns)


@test()
async def test_back_to_back_with_stalls(dut):
    """#25: an address phase in the last cycle of a stalled data phase is taken."""
    tb = Bench(dut)
    await tb.start()
    await tb.run([W(M_BASE, 0xA0), W(M_BASE + 4, 0xA1), R(M_BASE), R(M_BASE + 4)])
    await tb.run([W(R_BASE, 0xB0), R(M_BASE), R(R_BASE), W(M_BASE + 8, 0xB2)])
    await tb.run([R(M_BASE + 8), R(R_BASE + 4), R(M_BASE), R(LAST)])


@test()
async def test_other_slave_holds_hready(dut):
    """#48: an address phase held while another slave stalls HREADY is taken once, when HREADY is high."""
    tb = Bench(dut)
    await tb.start()
    # Read-clear and external reads have side effects if decoded early or twice
    await tb.run([W(RC, 0x77), O(3), R(RC), R(RC)])
    await tb.run([W(M_BASE, 0x5A), O(2, write=True), W(M_BASE, 0x6B), R(M_BASE)])
    await tb.run([W(RC, 0x99), O(4), R(RC), O(1), R(RC), O(0), R(M_BASE)])
    # An ERROR from the regblock right after the other slave's wait states
    await tb.run([O(2), R(HOLE), R(R_BASE), O(3, write=True), W(RO, 1), R(RO)])


def _random_txn(rng: random.Random) -> AhbTxn:
    gap = rng.choice([0, 0, 0, 0, 1, 2, 3])
    if rng.random() < 0.1:
        return O(rng.choice([0, 1, 2, 4]), rng.random() < 0.5, gap)
    pick = rng.random()
    if pick < 0.35:
        base = R_BASE + 4 * rng.randrange(R_COUNT)
    elif pick < 0.65:
        base = M_BASE + 4 * rng.randrange(M_COUNT)
    elif pick < 0.75:
        base = RC
    elif pick < 0.82:
        base = RO
    elif pick < 0.9:
        base = HOLE + 4 * rng.randrange(32)
    else:
        base = LAST
    size = 4 if base == RC else rng.choice([1, 2, 4, 4])
    addr = base + rng.randrange(0, 4, size)
    if rng.random() < 0.5:
        return W(addr, rng.getrandbits(8 * size), size, gap)
    return R(addr, size, gap)


@test()
async def test_random_stress(dut):
    """Random reads and writes with random gaps, sizes, stalls and errors."""
    tb = Bench(dut)
    await tb.start()
    rng = random.Random(random.getrandbits(32))
    for _ in range(4):
        await tb.run([_random_txn(rng) for _ in range(150)])


@test()
async def test_exclusive_two_masters(dut):
    """#26 (AHB5): HMASTER belongs to the address phase of the exclusive transfer."""
    tb = Bench(dut)
    if not tb.ahb5:
        dut._log.info("not AHB5: no exclusive accesses")
        return
    await tb.start()
    a, b = R_BASE + 0x10, R_BASE + 0x14
    # Master 1's exclusive read completes while master 2's read is in its
    # address phase; master 1's exclusive store, with nothing behind it on the
    # bus, must still succeed.
    await tb.run(
        [
            R(a, excl=True, master=1),
            R(b, master=2),
            W(a, 0x11, excl=True, master=1),
            R(a, gap=2),
        ]
    )
    # The same, with master 2's write in the address phase during the store's
    # data phase.
    await tb.run(
        [
            R(a, excl=True, master=1),
            W(a, 0x22, excl=True, master=1, gap=1),
            W(b, 0x23, master=2),
            R(a),
        ]
    )
    # Master 2's exclusive store right behind master 1's exclusive read must
    # not use master 1's reservation.
    await tb.run(
        [
            R(a, excl=True, master=1),
            W(a, 0x33, excl=True, master=2),
            R(a, gap=2),
        ]
    )
    # An exclusive read that gets ERROR makes no reservation
    await tb.run([R(HOLE, excl=True, master=1), W(HOLE, 0x44, excl=True, master=1)])
