from .cdc import CdcClk, CdcFastModeEn, CdcNstages
from .early_external_read import EarlyExternalRead
from .extended_swacc import ReadSwacc, WriteSwacc
from .fixedpoint import FracWidth, IntWidth
from .reg_only import VerilogRegOnly
from .rw_buffering import BufferReads, BufferWrites, RBufferTrigger, WBufferTrigger
from .signed import IsSigned

ALL_UDPS = [
    BufferWrites,
    WBufferTrigger,
    BufferReads,
    RBufferTrigger,
    ReadSwacc,
    WriteSwacc,
    IntWidth,
    FracWidth,
    IsSigned,
    VerilogRegOnly,
    EarlyExternalRead,
    CdcClk,
    CdcFastModeEn,
    CdcNstages,
]
