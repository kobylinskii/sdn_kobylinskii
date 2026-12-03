"""Task 1 (6 points): monitor OpenFlow 1.3 forwarding rules.

Start from the repository root:
    osken-manager --ofp-tcp-listen-port 6653 tasks/task_1/task.py
"""
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from os_ken.controller import ofp_event
from os_ken.controller.handler import MAIN_DISPATCHER, set_ev_cls
from os_ken.lib import hub
from os_ken.lib.packet.ether_types import ETH_TYPE_IP

from common.forwarding import FORWARD_COOKIE, FULL_COOKIE_MASK, ForwardingSwitch
from common.metrics import MetricsPublisher
from common.models import FlowCounter
from common.ofp_helpers import forwarding_counters
from tasks.task_1.monitor import FlowRateTracker

CONFIG = json.loads((ROOT / 'config/monitor.json').read_text(encoding='utf-8'))


@dataclass
class _PendingStats:
    xid: int
    deadline: float
    counters: list[FlowCounter] = field(default_factory=list)


class FlowMonitorApp(ForwardingSwitch):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.tracker = FlowRateTracker()
        self.metrics = MetricsPublisher(ROOT / CONFIG['metrics_path'])
        self._pending: dict[int, _PendingStats] = {}
        self._poll_interval = float(CONFIG['poll_interval'])

    def start(self):
        super().start()
        self.threads.append(hub.spawn(self._poll_loop))

    def on_switch_reset(self, dpid):
        if hasattr(self, 'tracker'):
            self._pending.pop(dpid, None)
            self.tracker.reset(dpid)
            self.metrics.reset(dpid)

    def _poll_loop(self):
        while self.is_active:
            for dp in list(self.datapaths.values()):
                self.request_stats(dp)
            hub.sleep(self._poll_interval)

    def request_stats(self, datapath):
        """Request IPv4 forwarding counters if this switch has no live request."""
        dpid = datapath.id
        if self.datapaths.get(dpid) is not datapath:
            return
        now = time.monotonic()
        pending = self._pending.get(dpid)
        if pending is not None and now < pending.deadline:
            return

        parser = datapath.ofproto_parser
        request = parser.OFPFlowStatsRequest(
            datapath,
            cookie=FORWARD_COOKIE,
            cookie_mask=FULL_COOKIE_MASK,
            match=parser.OFPMatch(eth_type=ETH_TYPE_IP),
        )
        datapath.set_xid(request)
        pending = _PendingStats(request.xid, now + 2 * self._poll_interval)
        self._pending[dpid] = pending
        if datapath.send_msg(request) is False and self._pending.get(dpid) is pending:
            self._pending.pop(dpid)

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def flow_stats_reply_handler(self, ev):
        """Publish the complete snapshot for a matching request."""
        msg = ev.msg
        datapath = msg.datapath
        dpid = datapath.id
        if self.datapaths.get(dpid) is not datapath:
            return
        pending = self._pending.get(dpid)
        if pending is None or msg.xid != pending.xid:
            return

        timestamp = time.monotonic()
        if timestamp >= pending.deadline:
            self._pending.pop(dpid)
            return
        pending.counters.extend(forwarding_counters(msg.body))
        if msg.flags & datapath.ofproto.OFPMPF_REPLY_MORE:
            return

        self._pending.pop(dpid)
        self.publish_sample(dpid, timestamp, pending.counters)

    def publish_sample(self, dpid, timestamp, flow_counters):
        rates = self.tracker.update(dpid, timestamp, flow_counters)
        self.after_rates(dpid, timestamp, rates)
        self.metrics.update(dpid, timestamp, rates, self.blocked_sources(dpid, timestamp))
        for ip, rate in sorted(rates.items()):
            self.logger.info('dpid=%s src=%s pps=%.2f bps=%.2f',
                             dpid, ip, rate.pps, rate.bps)

    def after_rates(self, dpid, timestamp, rates):
        """Task 2 uses this hook to react to anomalous activity."""

    def blocked_sources(self, dpid, timestamp):
        """Task 2 uses this hook to export currently blocked IPs."""
        return []
