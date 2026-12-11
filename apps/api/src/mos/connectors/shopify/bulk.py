"""Streaming reassembly of Shopify bulk-operation JSONL.

Children follow their parent and carry `__parentId`, so an order is complete as soon as the
next top-level object (or end of file) appears. Memory stays flat even for ~1M orders.
"""

import json
from collections.abc import AsyncIterator, Iterable, Iterator
from typing import Any


def assemble_orders(lines: Iterable[str]) -> Iterator[dict[str, Any]]:
    current: dict[str, Any] | None = None
    for raw in lines:
        if not raw.strip():
            continue
        obj = json.loads(raw)
        parent = obj.pop("__parentId", None)
        if parent is None:
            if current is not None:
                yield current
            current = obj
            current["lineItems"] = {"nodes": []}
        else:
            if current is None or current.get("id") != parent:
                raise ValueError(f"orphan child {obj.get('id')} for parent {parent}")
            current["lineItems"]["nodes"].append(obj)
    if current is not None:
        yield current


async def assemble_orders_async(lines: AsyncIterator[str]) -> AsyncIterator[dict[str, Any]]:
    buffer: list[str] = []
    async for line in lines:
        if not line.strip():
            continue
        if "__parentId" not in line and buffer:
            # A new top-level object: everything buffered is one complete order.
            for order in assemble_orders(buffer):
                yield order
            buffer = []
        buffer.append(line)
    for order in assemble_orders(buffer):
        yield order
