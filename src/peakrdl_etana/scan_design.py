from typing import TYPE_CHECKING

from systemrdl.node import AddrmapNode, MemNode, RegfileNode, RegNode, SignalNode
from systemrdl.walker import RDLListener, RDLWalker, WalkerAction

if TYPE_CHECKING:
    from systemrdl.node import AddressableNode, FieldNode, Node

    from .exporter import DesignState


class DesignScanner(RDLListener):
    """
    Scans through the register model and validates that any unsupported features
    are not present.

    Also collects any information that is required prior to the start of the export process.
    """

    def __init__(self, ds: "DesignState") -> None:
        self.ds = ds
        self.msg = self.top_node.env.msg

    @property
    def top_node(self) -> "AddrmapNode":
        return self.ds.top_node

    def _get_out_of_hier_field_reset(self) -> None:
        current_node = self.top_node.parent
        while current_node is not None:
            for signal in current_node.signals():
                if signal.get_property("field_reset"):
                    path = signal.get_path()
                    self.ds.out_of_hier_signals[path] = signal
                    return
            current_node = current_node.parent

    def do_scan(self) -> None:
        # Collect cpuif reset, if any.
        cpuif_reset = self.top_node.cpuif_reset
        if cpuif_reset is not None:
            path = cpuif_reset.get_path()
            rel_path = cpuif_reset.get_rel_path(self.top_node)
            if rel_path.startswith("^"):
                self.ds.out_of_hier_signals[path] = cpuif_reset
            else:
                self.ds.in_hier_signal_paths.add(path)

        # collect out-of-hier field_reset, if any
        self._get_out_of_hier_field_reset()

        # Ensure addrmap is not a bridge. This concept does not make sense for
        # terminal components.
        if self.top_node.get_property("bridge"):
            self.msg.error(
                "Regblock generator does not support exporting bridge address maps",
                self.top_node.inst.property_src_ref.get(
                    "bridge", self.top_node.inst.inst_src_ref
                ),
            )

        RDLWalker().walk(self.top_node, self)
        if self.msg.had_error:
            self.msg.fatal("Unable to export due to previous errors")

        from .cdc.scanner import CdcScanner

        CdcScanner(self.ds).do_scan()
        if self.ds.has_cdc_regs:
            self.ds.needs_decoded_wr_datapath = True
            self.ds.cpuif_wr_uses_full_bus = True

    def enter_Component(self, node: "Node") -> WalkerAction | None:
        from .utils import external_policy

        policy = external_policy(self.ds)
        if node.external and policy.is_external(node) and (node != self.top_node):
            # Do not inspect external components. None of my business
            return WalkerAction.SkipDescendants

        # Collect any signals that are referenced by a property
        for prop_name in node.list_properties():
            value = node.get_property(prop_name)
            if isinstance(value, SignalNode):
                path = value.get_path()
                rel_path = value.get_rel_path(self.top_node)
                if rel_path.startswith("^"):
                    # A domain clock gets its port from the CDC domain
                    if prop_name != "cdc_clk":
                        self.ds.out_of_hier_signals[path] = value
                else:
                    self.ds.in_hier_signal_paths.add(path)

        return WalkerAction.Continue

    def enter_AddressableComponent(self, node: "AddressableNode") -> None:
        from .utils import external_policy

        policy = external_policy(self.ds)
        if node.external and policy.is_external(node) and node != self.top_node:
            self.ds.has_external_addressable = True
            if not isinstance(node, RegNode):
                self.ds.has_external_block = True
            if isinstance(node, MemNode) and node.get_property(
                "early_external_read", default=False
            ):
                self.ds.has_early_external_read = True
            from .utils import has_sw_writable_descendants

            writable_ext = False
            if isinstance(node, RegNode):
                writable_ext = node.has_sw_writable
            elif isinstance(node, MemNode):
                writable_ext = node.is_sw_writable
            elif isinstance(node, (RegfileNode, AddrmapNode)):
                writable_ext = has_sw_writable_descendants(node)
            if writable_ext:
                self.ds.needs_decoded_wr_datapath = True
                self.ds.cpuif_wr_uses_full_bus = True

        if node != self.top_node and node.array_dimensions:
            self.ds.addr_decode_uses_next_cpuif_addr = True

    def enter_Reg(self, node: "RegNode") -> None:
        # The CPUIF's bus width is sized according to the largest accesswidth in the design
        accesswidth = node.get_property("accesswidth")
        self.ds.cpuif_data_width = max(self.ds.cpuif_data_width, accesswidth)

        # Don't emit buffer logic for external registers (they handle their own buffering)
        from .cdc.util import is_cdc_reg

        if (
            node.get_property("buffer_writes")
            and not node.external
            and not is_cdc_reg(node)
        ):
            self.ds.has_buffered_write_regs = True
            self.ds.needs_decoded_wr_datapath = True
            self.ds.cpuif_wr_uses_full_bus = True
        if (
            node.get_property("buffer_reads")
            and not node.external
            and not is_cdc_reg(node)
        ):
            self.ds.has_buffered_read_regs = True

    def enter_Signal(self, node: "SignalNode") -> None:
        if node.get_property("field_reset"):
            path = node.get_path()
            self.ds.in_hier_signal_paths.add(path)

    def enter_Field(self, node: "FieldNode") -> None:
        from .cdc.util import is_cdc_reg
        from .utils import external_policy

        policy = external_policy(self.ds)
        if node.is_sw_writable:
            if node.msb < node.lsb:
                self.ds.has_writable_msb0_fields = True
            reg = node.parent
            if not (reg.external and policy.is_external(reg)) and not is_cdc_reg(reg):
                self.ds.needs_decoded_wr_datapath = True
                accesswidth = reg.get_property("accesswidth")
                for b in range(node.low, node.high + 1):
                    self.ds.cpuif_wr_bits_used.add(b % accesswidth)

        if node.get_property("paritycheck") and node.implements_storage:
            self.ds.has_paritycheck = True

            if node.get_property("reset", default=None) is None:
                self.msg.warning(
                    f"Field '{node.inst_name}' includes parity check logic, but "
                    "its reset value was not defined. Will result in an undefined "
                    "value on the module's 'parity_error' output.",
                    self.top_node.inst.property_src_ref.get(
                        "paritycheck", self.top_node.inst.inst_src_ref
                    ),
                )

        encode = node.get_property("encode")
        if encode and encode not in self.ds.user_enums:
            self.ds.user_enums.append(encode)
