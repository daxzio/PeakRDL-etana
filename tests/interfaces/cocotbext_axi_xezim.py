"""cocotbext-axi tweaks for xezim (X/Z on handshake lines at early cycles)."""

from __future__ import annotations

import os

import cocotb
from cocotb.triggers import RisingEdge


def sim_is_xezim() -> bool:
    name = getattr(cocotb, "SIM_NAME", "") or ""
    return (
        name.lower().startswith("xezim") or os.environ.get("SIM", "").lower() == "xezim"
    )


def _handshake_active(sig) -> bool:
    if sig is None:
        return True
    try:
        return int(sig.value) != 0
    except (ValueError, TypeError):
        return False


def apply_handshake_patch() -> None:
    if not sim_is_xezim():
        return

    from cocotbext.axi.stream import StreamMonitor, StreamSink, StreamSource

    async def stream_source_run(self) -> None:
        clock_edge_event = RisingEdge(self.clock)

        while True:
            await clock_edge_event

            ready_sample = _handshake_active(self.ready)
            valid_sample = _handshake_active(self.valid)

            if (ready_sample and valid_sample) or (not valid_sample):
                if not self.queue.empty() and not self.pause:
                    self.bus.drive(self.queue.get_nowait())
                    self.dequeue_event.set()
                    if self.valid is not None:
                        self.valid.value = 1
                    self.active = True
                else:
                    if self.valid is not None:
                        self.valid.value = 0
                    self.active = not self.queue.empty()
                    if self.queue.empty():
                        self.idle_event.set()
                        self.active_event.clear()

                        await self.active_event.wait()

    async def stream_monitor_run(self) -> None:
        clock_edge_event = RisingEdge(self.clock)

        wake_event = self.wake_event.wait()

        while True:
            await clock_edge_event

            ready_sample = _handshake_active(self.ready)
            valid_sample = _handshake_active(self.valid)

            if ready_sample and valid_sample:
                obj = self._transaction_obj()
                self.bus.sample(obj)
                self.queue.put_nowait(obj)
                self.active_event.set()
            else:
                self.wake_event.clear()
                await wake_event

    async def stream_sink_run(self) -> None:
        clock_edge_event = RisingEdge(self.clock)

        wake_event = self.wake_event.wait()

        while True:
            pause_sample = self.pause

            await clock_edge_event

            ready_sample = _handshake_active(self.ready)
            valid_sample = _handshake_active(self.valid)

            if ready_sample and valid_sample:
                obj = self._transaction_obj()
                self.bus.sample(obj)
                self.queue.put_nowait(obj)
                self.active_event.set()

            if self.ready is not None:
                self.ready.value = not self.full() and not pause_sample

            if not valid_sample or (self.pause and pause_sample) or self.full():
                self.wake_event.clear()
                await wake_event

    StreamSource._run = stream_source_run  # type: ignore[method-assign]
    StreamMonitor._run = stream_monitor_run  # type: ignore[method-assign]
    StreamSink._run = stream_sink_run  # type: ignore[method-assign]
