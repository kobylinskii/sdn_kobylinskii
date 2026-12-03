"""Task 1 (6 points): compute per-source traffic rates from flow counters.

Pure Python: the tests exercise this module without Mininet or OSKen.
"""
from collections import defaultdict
from dataclasses import dataclass

from common.models import FlowCounter, SourceRate


@dataclass
class _SourceTotals:
    packets: int = 0
    bytes: int = 0
    packet_delta: int = 0
    byte_delta: int = 0


class FlowRateTracker:
    def __init__(self):
        self._previous: dict[int, tuple[float, dict[str, FlowCounter]]] = {}

    def reset(self, dpid: int) -> None:
        """Discard old measurements when a switch disconnects/reconnects."""
        self._previous.pop(dpid, None)

    def update(
        self, dpid: int, timestamp: float, flows: list[FlowCounter]
    ) -> dict[str, SourceRate]:
        """Return per-source cumulative counters and latest pps/bps.

        Rules:
        * First snapshot is a baseline (pps=bps=0).
        * Rate = delta packets/time, delta bytes*8/time.
        * Sum traffic across multiple flows of the same src_ip.
        * A newly installed flow must NOT cause a false traffic spike.
        * Handle flow deletion, counter resets and non-increasing timestamps.
        * Do not mix different switch DPIDs.
        """
        previous_time, previous_flows = self._previous.get(dpid, (timestamp, {}))
        elapsed = timestamp - previous_time
        current_flows = {flow.flow_id: flow for flow in flows}
        self._previous[dpid] = (timestamp, current_flows)

        totals = defaultdict(_SourceTotals)
        for flow_id, flow in current_flows.items():
            source = totals[flow.src_ip]
            source.packets += flow.packets
            source.bytes += flow.bytes

            previous = previous_flows.get(flow_id)
            if previous is None:
                continue
            if (flow.duration is not None and previous.duration is not None
                    and flow.duration < previous.duration):
                # The switch reinstalled the same match with fresh counters.
                continue
            source.packet_delta += max(0, flow.packets - previous.packets)
            source.byte_delta += max(0, flow.bytes - previous.bytes)

        return {
            ip: SourceRate(
                packets=source.packets,
                bytes=source.bytes,
                pps=source.packet_delta / elapsed if elapsed > 0 else 0.0,
                bps=source.byte_delta * 8 / elapsed if elapsed > 0 else 0.0,
            )
            for ip, source in totals.items()
        }
