"""Task 2 (4 points): add temporary drop rules on traffic-rate anomalies.

Start from the repository root:
    osken-manager --ofp-tcp-listen-port 6653 tasks/task_2/task.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from os_ken.lib.packet.ether_types import ETH_TYPE_IP

from common.forwarding import BLOCK_PRIORITY
from tasks.task_1.task import FlowMonitorApp
from tasks.task_2.policy import PolicyEngine

POLICY = json.loads((ROOT / 'config/policies.json').read_text(encoding='utf-8'))


class AnomalyDetectionApp(FlowMonitorApp):
    def __init__(self, *args, **kwargs):
        self.policy = PolicyEngine(POLICY)
        super().__init__(*args, **kwargs)

    def on_switch_reset(self, dpid):
        super().on_switch_reset(dpid)
        if hasattr(self, 'policy'):
            self.policy.reset(dpid)

    def after_rates(self, dpid, timestamp, rates):
        """Install drop rules for sources newly exceeding their threshold."""
        datapath = self.datapaths.get(dpid)
        if datapath is None:
            return
        for decision in self.policy.evaluate(dpid, timestamp, rates):
            self.install_block(datapath, decision.src_ip, decision.block_seconds)
            self.logger.info('dpid=%s src=%s blocked for %s seconds at %.2f pps',
                             dpid, decision.src_ip, decision.block_seconds,
                             rates[decision.src_ip].pps)

    def install_block(self, datapath, src_ip, seconds):
        """Drop IPv4 traffic from this source until the switch expires the rule."""
        parser = datapath.ofproto_parser
        datapath.send_msg(parser.OFPFlowMod(
            datapath=datapath,
            priority=BLOCK_PRIORITY,
            match=parser.OFPMatch(eth_type=ETH_TYPE_IP, ipv4_src=src_ip),
            instructions=[],
            hard_timeout=seconds,
        ))

    def blocked_sources(self, dpid, timestamp):
        return self.policy.active(dpid, timestamp)
