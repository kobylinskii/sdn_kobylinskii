"""Task 2 (4 points): decision engine, independent of OpenFlow/Mininet."""
from ipaddress import IPv4Address
from math import inf

from common.models import BlockDecision, SourceRate

MAX_HARD_TIMEOUT = 65535  # unsigned 16-bit field in OpenFlow 1.3


class PolicyEngine:
    def __init__(self, config: dict):
        """config format: {'rules': [{src_ip, max_pps, block_seconds}, ...]}."""
        if not isinstance(config, dict) or not isinstance(config.get('rules'), list):
            raise ValueError('rules must be a list')

        self._rules: dict[str, tuple[float, int]] = {}
        self._blocked: dict[int, dict[str, float]] = {}
        for rule in config['rules']:
            if not isinstance(rule, dict) or not isinstance(rule.get('src_ip'), str):
                raise ValueError('each rule must specify an IPv4 source address')
            src_ip = str(IPv4Address(rule['src_ip']))
            if src_ip in self._rules:
                raise ValueError(f'duplicate rule for {src_ip}')

            max_pps = rule.get('max_pps')
            if type(max_pps) not in (int, float) or not 0 <= max_pps < inf:
                raise ValueError(f'max_pps for {src_ip} must be a finite nonnegative number')
            block_seconds = rule.get('block_seconds')
            if type(block_seconds) is not int or not 1 <= block_seconds <= MAX_HARD_TIMEOUT:
                raise ValueError(f'block_seconds for {src_ip} must be an integer from 1 to {MAX_HARD_TIMEOUT}')
            self._rules[src_ip] = (max_pps, block_seconds)

    def evaluate(
        self, dpid: int, timestamp: float, rates: dict[str, SourceRate]
    ) -> list[BlockDecision]:
        """Return NEW blocks only, for sources with pps > configured threshold.

        No duplicate blocks while block_seconds has not elapsed.
        A different source or switch must not be affected.
        """
        blocked = self._current_blocks(dpid, timestamp)
        decisions = []
        for src_ip, rate in rates.items():
            rule = self._rules.get(src_ip)
            if rule is None or src_ip in blocked:
                continue
            max_pps, block_seconds = rule
            if rate.pps > max_pps:
                blocked[src_ip] = timestamp + block_seconds
                decisions.append(BlockDecision(dpid, src_ip, block_seconds))
        if decisions:
            self._blocked[dpid] = blocked
        return decisions

    def active(self, dpid: int, timestamp: float) -> list[dict]:
        """Return active blocks as [{'src_ip': ..., 'until': ...}, ...]."""
        return [
            {'src_ip': src_ip, 'until': until}
            for src_ip, until in sorted(self._current_blocks(dpid, timestamp).items())
        ]

    def reset(self, dpid: int) -> None:
        """Forget blocks after disconnect/reconnect of this switch."""
        self._blocked.pop(dpid, None)

    def _current_blocks(self, dpid: int, timestamp: float) -> dict[str, float]:
        blocked = {
            src_ip: until
            for src_ip, until in self._blocked.get(dpid, {}).items()
            if until > timestamp
        }
        if blocked:
            self._blocked[dpid] = blocked
        else:
            self.reset(dpid)
        return blocked
