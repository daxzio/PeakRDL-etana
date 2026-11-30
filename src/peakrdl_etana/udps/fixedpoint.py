"""Fixed-point UDPs (aligned with peakrdl-regblock for struct-wrapper parity)."""

from typing import Any

from systemrdl.component import Field
from systemrdl.node import FieldNode, Node
from systemrdl.udp import UDPDefinition


class _FixedpointWidth(UDPDefinition):
    valid_components = {Field}  # noqa: RUF012
    valid_type = int

    def validate(self, node: Node, value: Any) -> None:
        assert isinstance(node, FieldNode)

        intwidth = node.get_property("intwidth")
        fracwidth = node.get_property("fracwidth")
        assert intwidth is not None
        assert fracwidth is not None
        prop_ref = node.property_src_ref.get(self.name, node.inst_src_ref)

        if node.get_property("counter"):
            self.msg.error(
                "Fixed-point representations are not supported for counter fields.",
                prop_ref,
            )

        if node.get_property("encode") is not None:
            self.msg.error(
                "Fixed-point representations are not supported for enum fields.",
                prop_ref,
            )

        if intwidth + fracwidth != node.width:
            self.msg.error(
                f"Number of integer bits ({intwidth}) plus number of fractional bits ({fracwidth})"
                f" shall equal field width ({node.width}).",
                prop_ref,
            )


class IntWidth(_FixedpointWidth):
    name = "intwidth"

    def get_unassigned_default(self, node: Node) -> Any:
        assert isinstance(node, FieldNode)
        fracwidth = node.get_property("fracwidth", default=None)
        if fracwidth is not None:
            return node.width - fracwidth
        return None


class FracWidth(_FixedpointWidth):
    name = "fracwidth"

    def get_unassigned_default(self, node: Node) -> Any:
        assert isinstance(node, FieldNode)
        intwidth = node.get_property("intwidth", default=None)
        if intwidth is not None:
            return node.width - intwidth
        return None
