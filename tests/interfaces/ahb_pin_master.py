"""Pin-level AHB master for stress tests of the AHB, AHB-Lite and AHB5 interfaces.

cocotbext-ahb drives either fully back-to-back transfers or an IDLE after
every transfer, always NONSEQ with HSEL and HREADYIN high, and it retries a
transfer by itself after an ERROR. This master controls every cycle instead:

* address and data phases overlap: transfer N+1's address phase is on the bus
  during transfer N's data phase, and is held while HREADY is low;
* each transfer has its own gap of IDLE cycles before it. A transfer may
  start (IDLE to NONSEQ) while another transfer is in a wait state;
* sub-word transfers put write data on their byte lanes and take read data
  from their byte lanes;
* in the first cycle of a two-cycle ERROR the pipelined transfer is
  withdrawn (HTRANS to IDLE) and issued again later;
* AHB5 HEXCL / HMASTER, with HREADY (input) driven from HREADYOUT.

A protocol checker runs on every cycle, and the number of requests the
regblock core decodes is counted so that a transfer decoded twice is caught.
"""

from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from cocotb import start_soon
from cocotb.triggers import RisingEdge, Timer

HTRANS_IDLE = 0
HTRANS_NONSEQ = 2
HRESP_OKAY = 0
HRESP_ERROR = 1


@dataclass
class AhbTxn:
    """One AHB transfer. ``data`` is right-aligned (not lane-placed)."""

    addr: int
    write: bool
    data: int = 0
    size: int = 4
    gap: int = 0
    excl: bool = False
    master: int = 0
    # Filled in on completion
    resp: int | None = None
    rdata: int | None = None
    hrdata: int | None = None
    exokay: int | None = None

    def __str__(self) -> str:
        op = "W" if self.write else "R"
        extra = f" excl m{self.master}" if self.excl else ""
        data = f" 0x{self.data:x}" if self.write else ""
        return f"{op}{self.size} 0x{self.addr:x}{data}{extra}"


class AhbProtocolError(AssertionError):
    pass


class AhbPinMaster:
    def __init__(
        self,
        dut,
        clk,
        period_ns: float,
        prefix: str = "s_ahb",
        ahb5: bool = False,
        timeout_cycles: int = 200,
    ):
        self.dut = dut
        self.clk = clk
        self.prefix = prefix
        self.ahb5 = ahb5
        self.timeout_cycles = timeout_cycles
        self.sample_ps = round(period_ns * 1000) - 1
        self.data_width = len(self._sig("hwdata"))
        self.data_bytes = self.data_width // 8
        # The slave's own ready: HREADYOUT. Plain AHB / AHB-Lite only have that.
        self.hreadyout = self._sig("hready_resp" if ahb5 else "hready")
        self.hready_in = self._sig("hready") if ahb5 else None
        # Requests the core decoded, to catch one transfer decoded twice
        self.req_signal = getattr(dut, "cpuif_req_masked", None)
        self.req_count = 0
        self.expected_reqs = 0
        self.cycle = 0
        self._init_bus()

    def _sig(self, name: str):
        return getattr(self.dut, f"{self.prefix}_{name}")

    def _has(self, name: str) -> bool:
        return hasattr(self.dut, f"{self.prefix}_{name}")

    def _init_bus(self) -> None:
        for name in ("hsel", "hwrite", "htrans", "hsize", "haddr", "hwdata"):
            self._sig(name).value = 0
        for name in ("hburst", "hprot", "hmastlock", "hnonsec", "hexcl", "hmaster"):
            if self._has(name):
                self._sig(name).value = 0
        if self.hready_in is not None:
            self.hready_in.value = 1

    async def start(self) -> None:
        if self.hready_in is not None:
            start_soon(self._mirror_hready())

    async def _mirror_hready(self) -> None:
        """Single-slave bus: HREADY seen by the slave is its own HREADYOUT."""
        while True:
            value = self.hreadyout.value
            self.hready_in.value = int(value) if value.is_resolvable else 1
            await self.hreadyout.value_change

    def _drive(self, addr_ph: AhbTxn | None, data_ph: AhbTxn | None) -> None:
        if addr_ph is None:
            self._sig("htrans").value = HTRANS_IDLE
            self._sig("hsel").value = 0
        else:
            self._sig("hsel").value = 1
            self._sig("htrans").value = HTRANS_NONSEQ
            self._sig("haddr").value = addr_ph.addr
            self._sig("hwrite").value = int(addr_ph.write)
            self._sig("hsize").value = addr_ph.size.bit_length() - 1
            if self._has("hexcl"):
                self._sig("hexcl").value = int(addr_ph.excl)
                self._sig("hmaster").value = addr_ph.master
        if data_ph is not None and data_ph.write:
            lane = (data_ph.addr % self.data_bytes) * 8
            mask = (1 << (data_ph.size * 8)) - 1
            self._sig("hwdata").value = (data_ph.data & mask) << lane

    def _read_int(self, name: str) -> int | None:
        value = self._sig(name).value
        return int(value) if value.is_resolvable else None

    def _fail(self, msg: str, txn: AhbTxn | None = None) -> None:
        where = f" during {txn}" if txn is not None else ""
        raise AhbProtocolError(f"cycle {self.cycle}: {msg}{where}")

    async def run(
        self,
        txns: Iterable[AhbTxn],
        on_complete: Callable[[AhbTxn], None] | None = None,
    ) -> list:
        """Drive the transfers and return them, completed, in bus order."""
        queue = deque(txns)
        done: list = []
        addr_ph: AhbTxn | None = None
        data_ph: AhbTxn | None = None
        gap_left = queue[0].gap if queue else 0
        prev_err_first = False
        wait_cycles = 0

        await RisingEdge(self.clk)
        while queue or addr_ph is not None or data_ph is not None:
            # Just after a rising edge: drive this cycle's bus state
            self._drive(addr_ph, data_ph)
            await Timer(self.sample_ps, "ps")
            # Just before the next rising edge: sample the slave
            self.cycle += 1
            hready = self._read_int("hready_resp" if self.ahb5 else "hready")
            hresp = self._read_int("hresp")
            if hready is None or hresp is None:
                self._fail(f"HREADY={hready} HRESP={hresp} not resolvable", data_ph)
            if self.req_signal is not None and self.req_signal.value.is_resolvable:
                self.req_count += int(self.req_signal.value)

            # Protocol checks
            if data_ph is None and (not hready or hresp != HRESP_OKAY):
                self._fail(
                    f"no transfer in data phase but HREADY={hready} HRESP={hresp};"
                    " an IDLE needs a zero-wait OKAY"
                )
            if hresp == HRESP_ERROR and hready and not prev_err_first:
                self._fail(
                    "ERROR response in a single cycle; it needs a first cycle"
                    " with HREADY low",
                    data_ph,
                )
            if prev_err_first and hresp != HRESP_ERROR:
                self._fail("ERROR response not held into its second cycle", data_ph)
            prev_err_first = hresp == HRESP_ERROR and not hready

            if hready:
                wait_cycles = 0
                if data_ph is not None:
                    self._complete(data_ph, hresp)
                    done.append(data_ph)
                    if on_complete is not None:
                        on_complete(data_ph)
                data_ph = addr_ph
                addr_ph = None
            else:
                wait_cycles += 1
                if wait_cycles > self.timeout_cycles:
                    self._fail(f"HREADY low for {wait_cycles} cycles", data_ph)
                if prev_err_first and addr_ph is not None:
                    # First ERROR cycle: withdraw the pipelined transfer
                    queue.appendleft(addr_ph)
                    addr_ph = None
                    gap_left = 1

            # Next address phase. While HREADY is low a held transfer stays;
            # an IDLE may become NONSEQ (AHB-Lite 3.6.1).
            if addr_ph is None and queue:
                if gap_left > 0:
                    gap_left -= 1
                else:
                    addr_ph = queue.popleft()
                    gap_left = queue[0].gap if queue else 0

            await RisingEdge(self.clk)

        self._drive(None, None)
        return done

    def _complete(self, txn: AhbTxn, hresp: int) -> None:
        txn.resp = hresp
        if self._has("hexokay"):
            txn.exokay = self._read_int("hexokay")
        if not txn.write:
            txn.hrdata = self._read_int("hrdata")
            if txn.hrdata is not None:
                lane = (txn.addr % self.data_bytes) * 8
                txn.rdata = (txn.hrdata >> lane) & ((1 << (txn.size * 8)) - 1)

    def check_request_count(self) -> None:
        """Every transfer that reaches the core must be decoded exactly once."""
        if self.req_signal is None:
            self.dut._log.warning("cpuif_req_masked not visible; request count skipped")
            return
        if self.req_count != self.expected_reqs:
            raise AssertionError(
                f"core decoded {self.req_count} requests for"
                f" {self.expected_reqs} transfers"
            )
