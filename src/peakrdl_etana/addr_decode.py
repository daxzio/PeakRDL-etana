from typing import TYPE_CHECKING

from systemrdl.node import FieldNode, RegNode
from systemrdl.walker import RDLWalker, WalkerAction

from .cdc.util import cdc_uses_cell_access, is_cdc_read_trigger, is_cdc_write_trigger
from .forloop_generator import RDLForLoopGenerator
from .sv_int import SVInt
from .utils import (
    IndexedPath,
    addr_range_match_expr,
    external_policy,
    is_inside_external_block,
    unpacked_array_suffix,
)

if TYPE_CHECKING:
    from systemrdl.node import AddressableNode, AddrmapNode, MemNode, Node, RegfileNode

    from .exporter import RegblockExporter
else:
    from systemrdl.node import MemNode, RegfileNode


class AddressDecode:
    def __init__(self, exp: "RegblockExporter") -> None:
        self.exp = exp
        self.used_strobes: set[str] = set()
        self._implementation_cache: str | None = None

    @property
    def top_node(self) -> "AddrmapNode":
        return self.exp.ds.top_node

    def _record_register_strobe_used(self, node: RegNode | FieldNode) -> None:
        reg = node.parent if isinstance(node, FieldNode) else node
        p = IndexedPath(self.top_node, reg)
        self.used_strobes.add(f"decoded_reg_strb_{p.path}")

    def register_strobe_name(self, node: RegNode) -> str:
        p = IndexedPath(self.top_node, node)
        return f"decoded_reg_strb_{p.path}"

    def is_register_strobe_used(self, node: RegNode) -> bool:
        return self.register_strobe_name(node) in self.used_strobes

    def access_strobe_path(self, node: RegNode) -> IndexedPath:
        """IndexedPath for a register decode strobe without recording usage."""
        p = IndexedPath(self.top_node, node)
        p.path = self.register_strobe_name(node)
        return p

    def get_strobe_logic(self) -> str:
        logic_gen = DecodeStrbGenerator(self)
        s = logic_gen.get_logic(self.top_node)
        return s if s is not None else ""

    def get_implementation(self) -> str:
        if self._implementation_cache is not None:
            return self._implementation_cache
        gen = DecodeLogicGenerator(self)
        s = gen.get_content(self.top_node)
        self._implementation_cache = s if s is not None else ""
        return self._implementation_cache

    def get_access_strobe(
        self, node: RegNode | FieldNode, reduce_substrobes: bool = True
    ) -> IndexedPath:
        """
        Returns the IndexedPath that represents the register/field's access strobe.
        """
        self._record_register_strobe_used(node)
        if isinstance(node, FieldNode):
            field = node
            p = IndexedPath(self.top_node, node.parent)

            regwidth = node.parent.get_property("regwidth")
            accesswidth = node.parent.get_property("accesswidth")
            if regwidth > accesswidth:
                # Is wide register.
                # Determine the substrobe(s) relevant to this field
                sidx_hi = field.msb // accesswidth
                sidx_lo = field.lsb // accesswidth
                if sidx_hi == sidx_lo:
                    subword_suffix = f"[{sidx_lo}]"
                else:
                    subword_suffix = f"[{sidx_hi}:{sidx_lo}]"

                # For arrayed registers, append array indices before subword index
                # This ensures correct order: path[array_idx][subword_idx]
                p.path += p.index_str + subword_suffix
                # Clear index_str since we've already appended it
                p.index = []

                if sidx_hi != sidx_lo and reduce_substrobes:
                    p.path = "|decoded_reg_strb_" + p.path
                    return p

        elif isinstance(node.parent, RegfileNode):
            p = IndexedPath(self.top_node, node)
        elif isinstance(node.parent, MemNode):
            pass
        else:
            p = IndexedPath(self.top_node, node)

        p.path = f"decoded_reg_strb_{p.path}"
        return p

    def get_external_block_access_strobe(self, node: "AddressableNode") -> IndexedPath:
        assert node.external
        assert not isinstance(node, RegNode)
        p = IndexedPath(self.top_node, node)
        p.path = f"decoded_reg_strb_{p.path}"
        return p

    def get_external_block_early_strobe(self, node: MemNode) -> IndexedPath:
        assert node.external
        p = IndexedPath(self.top_node, node)
        p.path = f"decoded_early_strb_{p.path}"
        return p


class DecodeStrbGenerator(RDLForLoopGenerator):
    def __init__(self, addr_decode: AddressDecode) -> None:
        self.addr_decode = addr_decode
        super().__init__()
        self._logic_stack: list[object] = []
        self.printed = False
        self.policy = external_policy(self.addr_decode.exp.ds)

    def get_logic(self, node: "Node") -> str | None:

        walker = RDLWalker()
        walker.walk(node, self, skip_top=True)

        return self.finish()

    def build_logic(self, node: "RegNode", active=1) -> None:
        if not self.addr_decode.is_register_strobe_used(node):
            return
        p = IndexedPath(self.addr_decode.top_node, node)
        p.path = f"decoded_reg_strb_{p.path}"
        # Use IndexedPath to get ALL nested array dimensions
        full_path = IndexedPath(self.addr_decode.top_node, node)
        array_dimensions = full_path.array_dimensions

        if array_dimensions is None:
            # No array dimensions
            if active == 1:
                # Single bit: remove [0:0] range
                s = f"logic {p.path};"
            else:
                s = f"logic [{active-1}:0] {p.path};"
        else:
            # Has array dimensions
            array_suffix = "".join(f"[{dim}]" for dim in array_dimensions)
            if active == 1:
                # Single bit with array: remove [0:0] but keep unpacked array format
                s = f"logic {p.path} {array_suffix};"
            else:
                # Multi-bit with array: keep unpacked array format
                s = f"logic [{active-1}:0] {p.path} {array_suffix};"

        self._logic_stack.append(s)

    def enter_AddressableComponent(self, node: "AddressableNode") -> None:
        super().enter_AddressableComponent(node)

    def enter_Regfile(self, node: "RegfileNode") -> WalkerAction | None:
        if self.policy.is_external(node):
            # Declare strobe signal for external regfile
            p = self.addr_decode.get_external_block_access_strobe(node)
            dims = unpacked_array_suffix(p.array_dimensions)
            s = f"logic {p.path}{dims};"
            self._logic_stack.append(s)
            return WalkerAction.SkipDescendants
        return WalkerAction.Continue

    def enter_Addrmap(self, node: "AddrmapNode") -> WalkerAction | None:
        # Skip top-level
        if node == self.addr_decode.top_node:
            return WalkerAction.Continue

        if self.policy.is_external(node):
            # Declare strobe signal for external addrmap
            p = self.addr_decode.get_external_block_access_strobe(node)
            dims = unpacked_array_suffix(p.array_dimensions)
            s = f"logic {p.path}{dims};"
            self._logic_stack.append(s)
            return WalkerAction.SkipDescendants
        return WalkerAction.Continue

    def enter_Mem(self, node: "MemNode") -> None:
        if not node.external:
            raise RuntimeError("Memory nodes are external")
        # Declare strobe signal for external mem
        p = self.addr_decode.get_external_block_access_strobe(node)
        dims = unpacked_array_suffix(p.array_dimensions)
        s = f"logic {p.path}{dims};"
        self._logic_stack.append(s)
        if node.get_property("early_external_read", default=False):
            ep = self.addr_decode.get_external_block_early_strobe(node)
            early_dims = unpacked_array_suffix(ep.array_dimensions)
            self._logic_stack.append(f"logic {ep.path}{early_dims};")

    def enter_Reg(self, node: "RegNode") -> WalkerAction | None:
        # Skip registers inside external blocks
        if is_inside_external_block(
            node, self.addr_decode.top_node, self.addr_decode.exp.ds
        ):
            return WalkerAction.SkipDescendants

        n_subwords = node.get_property("regwidth") // node.get_property("accesswidth")

        self.build_logic(node, n_subwords)
        self.printed = False
        return WalkerAction.Continue

    def finish(self) -> str | None:
        s = self._logic_stack
        return "\n".join(str(item) for item in s)


class DecodeLogicGenerator(RDLForLoopGenerator):
    def __init__(self, addr_decode: AddressDecode) -> None:
        self.addr_decode = addr_decode
        super().__init__()

        # List of address strides for each dimension
        self._array_stride_stack: list[int] = []
        self.policy = external_policy(self.addr_decode.exp.ds)

    def enter_AddressableComponent(
        self, node: "AddressableNode"
    ) -> WalkerAction | None:
        super().enter_AddressableComponent(node)

        if node.array_dimensions:
            # Collect strides for each array dimension
            current_stride = node.array_stride
            strides = []
            for dim in reversed(node.array_dimensions):
                strides.append(current_stride)
                current_stride *= dim  # type: ignore[operator]
            strides.reverse()
            self._array_stride_stack.extend([s for s in strides if s is not None])

        return WalkerAction.Continue

    def _get_address_str(self, node: "AddressableNode", subword_offset: int = 0) -> str:
        if len(self._array_stride_stack):
            # Cast the generate index. An uncast genvar is 32 bits, and the
            # sum then widens a narrow cpuif_addr (Verilator WIDTHEXPAND).
            expr_width = self.addr_decode.exp.ds.addr_width
            a = str(
                SVInt(
                    node.raw_absolute_address
                    - self.addr_decode.top_node.raw_absolute_address
                    + subword_offset,
                    expr_width,
                )
            )
            for i, stride in enumerate(self._array_stride_stack):
                a += f" + ({expr_width})'(i{i})*{SVInt(stride, expr_width)}"
        else:
            a = str(
                SVInt(
                    node.raw_absolute_address
                    - self.addr_decode.top_node.raw_absolute_address
                    + subword_offset,
                    self.addr_decode.exp.ds.addr_width,
                )
            )
        return a

    def _cpuif_req_in_range(self, node: "AddressableNode") -> str:
        """
        Request qualified by an address range match.

        Omits always-true bounds (unsigned ``>= 0``, or ``<=`` the maximum
        representable address) so Verilator UNSIGNED/CMPCONST stay quiet when
        a block occupies the entire CPUIF address space.
        """
        addr_str = self._get_address_str(node)
        addr_lo_int = (
            node.raw_absolute_address - self.addr_decode.top_node.raw_absolute_address
        )
        addr_width = self.addr_decode.exp.ds.addr_width
        addr_hi = f"{addr_str} + {SVInt(node.size - 1, addr_width)}"
        addr_hi_int = addr_lo_int + node.size - 1
        expr = addr_range_match_expr(
            "cpuif_addr",
            addr_str,
            addr_lo_int,
            addr_hi,
            addr_hi_int,
            addr_width,
            has_array_index=bool(self._array_stride_stack),
            and_op="&",
        )
        if expr is None:
            return "cpuif_req_masked"
        return f"cpuif_req_masked & {expr}"

    def _cpuif_early_req_in_range(self, node: "AddressableNode") -> str:
        """
        Early request qualified by an address range match.
        """
        addr_str = self._get_address_str(node)
        addr_lo_int = (
            node.raw_absolute_address - self.addr_decode.top_node.raw_absolute_address
        )
        addr_width = self.addr_decode.exp.ds.addr_width
        addr_hi = f"{addr_str} + {SVInt(node.size - 1, addr_width)}"
        addr_hi_int = addr_lo_int + node.size - 1
        expr = addr_range_match_expr(
            "cpuif_early_addr",
            addr_str,
            addr_lo_int,
            addr_hi,
            addr_hi_int,
            addr_width,
            has_array_index=bool(self._array_stride_stack),
            and_op="&",
        )
        if expr is None:
            return "cpuif_early_req"
        return f"cpuif_early_req & {expr}"

    def _emit_early_external_strobe(
        self, node: "AddressableNode", early_strb: IndexedPath
    ) -> None:
        """Emit decoded_early_strb and fold into is_early_external."""
        addr_match = self._cpuif_early_req_in_range(node)
        rhs = f"{addr_match} & ~cpuif_early_req_is_wr"
        self.add_content(f"{early_strb.path}{early_strb.index_str} = {rhs};")
        self.add_content(f"is_early_external |= {rhs};")

    #         expr_width = self.addr_decode.exp.ds.addr_width
    #         a = str(SVInt(
    #             node.raw_absolute_address - self.addr_decode.top_node.raw_absolute_address + subword_offset,
    #             expr_width
    #         ))
    #         for i, stride in enumerate(self._array_stride_stack):
    #             a += f" + ({expr_width})'(i{i}) * {SVInt(stride, expr_width)}"
    #         return a

    def enter_Regfile(self, node: "RegfileNode") -> WalkerAction | None:
        if self.policy.is_external(node):
            strb = self.addr_decode.get_external_block_access_strobe(node)
            rhs = self._cpuif_req_in_range(node)
            self.add_content(f"{strb.path}{strb.index_str} = {rhs};")

            # Also assign is_valid_addr when err_if_bad_rw is set so that it can be used to catch
            # invalid RW accesses on existing registers only.
            if (
                self.addr_decode.exp.ds.err_if_bad_addr
                or self.addr_decode.exp.ds.err_if_bad_rw
            ):
                self.add_content(f"is_valid_addr |= {rhs};")
            # For external register blocks, all accesses are valid RW
            if self.addr_decode.exp.ds.err_if_bad_rw:
                self.add_content(f"is_valid_rw |= {rhs};")

            self.add_content(f"is_external |= {rhs};")
            return WalkerAction.SkipDescendants
        return WalkerAction.Continue

    def enter_Addrmap(self, node: "AddrmapNode") -> WalkerAction | None:
        # Skip top-level addrmap
        if node == self.addr_decode.top_node:
            return WalkerAction.Continue

        if self.policy.is_external(node):
            strb = self.addr_decode.get_external_block_access_strobe(node)
            rhs = self._cpuif_req_in_range(node)
            self.add_content(f"{strb.path}{strb.index_str} = {rhs};")

            # Also assign is_valid_addr when err_if_bad_rw is set so that it can be used to catch
            # invalid RW accesses on existing registers only.
            if (
                self.addr_decode.exp.ds.err_if_bad_addr
                or self.addr_decode.exp.ds.err_if_bad_rw
            ):
                self.add_content(f"is_valid_addr |= {rhs};")
            # For external register blocks, all accesses are valid RW
            if self.addr_decode.exp.ds.err_if_bad_rw:
                self.add_content(f"is_valid_rw |= {rhs};")

            self.add_content(f"is_external |= {rhs};")
            return WalkerAction.SkipDescendants
        return WalkerAction.Continue

    def enter_Mem(self, node: MemNode) -> None:
        if not node.external:
            raise RuntimeError("Memory nodes are external")
        if node.external:
            strb = self.addr_decode.get_external_block_access_strobe(node)
            addr_match = self._cpuif_req_in_range(node)

            # Determine strobe condition based on read/write access
            readable = node.is_sw_readable
            writable = node.is_sw_writable
            if readable and writable:
                rhs = addr_match
            elif readable and not writable:
                # Read-only: strobe only for reads
                rhs = f"{addr_match} & !cpuif_req_is_wr"
            elif writable and not readable:
                # Write-only: strobe only for writes
                rhs = f"{addr_match} & cpuif_req_is_wr"
            else:
                raise RuntimeError("External memory must be readable and/or writable")

            self.add_content(f"{strb.path}{strb.index_str} = {rhs};")
            self.add_content(f"is_external |= {rhs};")

            # Also assign is_valid_addr when err_if_bad_rw is set so that it can be used to catch
            # invalid RW accesses on existing registers only.
            if (
                self.addr_decode.exp.ds.err_if_bad_addr
                or self.addr_decode.exp.ds.err_if_bad_rw
            ):
                self.add_content(f"is_valid_addr |= {addr_match};")
            if self.addr_decode.exp.ds.err_if_bad_rw:
                self.add_content(f"is_valid_rw |= {rhs};")
            if node.get_property("early_external_read", default=False) and readable:
                early_strb = self.addr_decode.get_external_block_early_strobe(node)
                self._emit_early_external_strobe(node, early_strb)
        # return WalkerAction.SkipDescendants

    def enter_Reg(self, node: RegNode) -> WalkerAction | None:
        # Skip registers inside external blocks
        if is_inside_external_block(
            node, self.addr_decode.top_node, self.addr_decode.exp.ds
        ):
            return WalkerAction.SkipDescendants

        regwidth = node.get_property("regwidth")
        accesswidth = node.get_property("accesswidth")

        if regwidth == accesswidth:
            p = self.addr_decode.access_strobe_path(node)
            if len(self._array_stride_stack):
                self.add_content(f"next_cpuif_addr = {self._get_address_str(node)};")
                addr_match = f"cpuif_req_masked & (cpuif_addr == next_cpuif_addr[{self.addr_decode.exp.ds.addr_width-1}:0])"
            else:
                addr_match = (
                    f"cpuif_req_masked & (cpuif_addr == {self._get_address_str(node)})"
                )

            # Determine strobe condition based on read/write access
            readable = node.has_sw_readable
            writable = node.has_sw_writable
            if readable and writable:
                rhs = addr_match
            elif readable and not writable:
                # Read-only: strobe only for reads
                rhs = f"{addr_match} & !cpuif_req_is_wr"
            elif writable and not readable:
                # Write-only: strobe only for writes
                rhs = f"{addr_match} & cpuif_req_is_wr"
            else:
                raise RuntimeError("Register must be readable and/or writable")

            if self.addr_decode.is_register_strobe_used(node):
                if len(self._array_stride_stack):
                    s = f"{p.path}{p.index_str} = {rhs};"
                else:
                    s = f"{p.path} = {rhs};"
                self.add_content(s)

            # Also assign is_valid_addr when err_if_bad_rw is set so that it can be used to catch
            # invalid RW accesses on existing registers only.
            if (
                self.addr_decode.exp.ds.err_if_bad_addr
                or self.addr_decode.exp.ds.err_if_bad_rw
            ):
                self.add_content(f"is_valid_addr |= {addr_match};")
            if self.addr_decode.exp.ds.err_if_bad_rw:
                self.add_content(f"is_valid_rw |= {rhs};")

            if (
                self.policy.is_external(node)
                or cdc_uses_cell_access(node)
                or is_cdc_read_trigger(node)
                or is_cdc_write_trigger(node)
            ):
                self.add_content(f"is_external |= {rhs};")
        else:
            # Register is wide. Create a substrobe for each subword
            n_subwords = regwidth // accesswidth
            subword_stride = accesswidth // 8
            for i in range(n_subwords):
                p = self.addr_decode.access_strobe_path(node)
                if len(self._array_stride_stack):
                    addr_expr = self._get_address_str(
                        node, subword_offset=(i * subword_stride)
                    )
                    self.add_content(f"next_cpuif_addr = {addr_expr};")
                    rhs = f"cpuif_req_masked & (cpuif_addr == next_cpuif_addr[{self.addr_decode.exp.ds.addr_width-1}:0])"
                else:
                    rhs = f"cpuif_req_masked & (cpuif_addr == {self._get_address_str(node, subword_offset=(i*subword_stride))})"
                if self.addr_decode.is_register_strobe_used(node):
                    if 0 == len(p.index):
                        s = f"{p.path}[{i}] = {rhs};"
                    else:
                        s = f"{p.path}{p.index_str}[{i}] = {rhs};"
                    self.add_content(s)

                # Also assign is_valid_addr when err_if_bad_rw is set so that it can be used to catch
                # invalid RW accesses on existing registers only.
                if i == 0 and (
                    self.addr_decode.exp.ds.err_if_bad_addr
                    or self.addr_decode.exp.ds.err_if_bad_rw
                ):
                    # Use address range for all subwords
                    addr_low = self._get_address_str(node, subword_offset=0)
                    addr_high = self._get_address_str(
                        node, subword_offset=(n_subwords - 1) * subword_stride
                    )
                    rhs_range = f"cpuif_req_masked & (cpuif_addr >= {addr_low}) & (cpuif_addr <= {addr_high})"
                    self.add_content(f"is_valid_addr |= {rhs_range};")

                # Error checking for valid read/write (only on first subword)
                if i == 0 and self.addr_decode.exp.ds.err_if_bad_rw:
                    readable = node.has_sw_readable
                    writable = node.has_sw_writable
                    addr_low = self._get_address_str(node, subword_offset=0)
                    addr_high = self._get_address_str(
                        node, subword_offset=(n_subwords - 1) * subword_stride
                    )
                    rhs_range = f"cpuif_req_masked & (cpuif_addr >= {addr_low}) & (cpuif_addr <= {addr_high})"
                    if readable and writable:
                        # Read-write: all accesses in range are valid
                        rhs = rhs_range
                    elif readable and not writable:
                        # Read-only: only reads are valid
                        rhs = f"{rhs_range} & !cpuif_req_is_wr"
                    elif writable and not readable:
                        # Write-only: only writes are valid
                        rhs = f"{rhs_range} & cpuif_req_is_wr"
                    else:
                        raise RuntimeError("Register must be readable or writable")
                    self.add_content(f"is_valid_rw |= {rhs};")

                if self.policy.is_external(node):
                    readable = node.has_sw_readable
                    writable = node.has_sw_writable
                    if readable and writable:
                        self.add_content(f"is_external |= {rhs};")
                    elif readable and not writable:
                        self.add_content(f"is_external |= {rhs} & !cpuif_req_is_wr;")
                    elif not readable and writable:
                        self.add_content(f"is_external |= {rhs} & cpuif_req_is_wr;")
                    else:
                        raise RuntimeError(
                            "External register must be readable or writable"
                        )
        return WalkerAction.Continue

    def exit_AddressableComponent(self, node: "AddressableNode") -> None:
        super().exit_AddressableComponent(node)

        if not node.array_dimensions:
            return

        for _ in node.array_dimensions:
            self._array_stride_stack.pop()
