"""
controller/sdn_controller.py
==============================
Ryu SDN Controller Application for Intelligent Traffic Classification.

This is the main Ryu application. It handles all OpenFlow 1.3 events:
  - Switch connection and feature handshake
  - Table-miss flow entry installation
  - Packet-In handling with L2 MAC learning
  - Periodic flow statistics collection (every 2 seconds)
  - Integration with ML classifier and QoS engine

Architecture:
  - SDNController (RyuApp) receives raw OpenFlow events
  - StatsCollector is called every poll_interval seconds
  - Classifier predicts traffic class from extracted features
  - QoSEngine assigns priority and installs FlowMod rules
  - All events are logged to logs/controller.log

Run (on Ubuntu with Ryu installed):
    ryu-manager controller/sdn_controller.py --observe-links

Note: Start Ryu BEFORE starting Mininet.
"""

from __future__ import annotations

import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# ── Ryu imports (only available on Ubuntu with Ryu installed) ──────────────
try:
    from ryu.base import app_manager
    from ryu.controller import ofp_event
    from ryu.controller.handler import (
        CONFIG_DISPATCHER,
        MAIN_DISPATCHER,
        DEAD_DISPATCHER,
        set_ev_cls,
    )
    from ryu.ofproto import ofproto_v1_3
    from ryu.lib.packet import packet, ethernet, ipv4, tcp, udp, icmp, ether_types
    from ryu.lib import hub
    RYU_AVAILABLE = True
except ImportError:
    RYU_AVAILABLE = False
    # Minimal stubs so the file imports without crashing on Windows/dev
    class app_manager:
        class RyuApp:
            OFP_VERSIONS = []
            def __init__(self, *a, **kw): pass
    class set_ev_cls:
        def __call__(self, *a, **kw):
            return lambda f: f
    CONFIG_DISPATCHER = MAIN_DISPATCHER = DEAD_DISPATCHER = None

from utils.logger import get_logger
from utils.helpers import ConfigLoader, get_timestamp, safe_divide
from monitor.live_store import live_store

log = get_logger("sdn.controller", "logs/controller.log")
cfg = ConfigLoader()


# =============================================================================
# Constants from config
# =============================================================================
POLL_INTERVAL  = cfg.get("controller.stats_poll_interval_sec", 2)
IDLE_TIMEOUT   = cfg.get("controller.idle_timeout", 30)
HARD_TIMEOUT   = cfg.get("controller.hard_timeout", 120)
DEFAULT_PRIO   = cfg.get("controller.default_priority", 100)


# =============================================================================
# SDN Controller — Main Ryu Application
# =============================================================================

class SDNController(app_manager.RyuApp):
    """Ryu OpenFlow 1.3 controller for intelligent traffic classification.

    Responsibilities:
      - L2 MAC learning and packet forwarding
      - Periodic flow statistics collection
      - Integration point for ML classifier and QoS engine
    """

    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION] if RYU_AVAILABLE else []

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)

        # MAC learning table: {dpid: {mac: port}}
        self.mac_to_port: Dict[int, Dict[str, int]] = defaultdict(dict)

        # Track datapaths (switches) currently connected
        self.datapaths: Dict[int, Any] = {}

        # Flow statistics cache: {dpid: [stat_dict, ...]}
        self.flow_stats: Dict[int, list] = defaultdict(list)

        # Import sub-modules here to avoid circular imports at module level
        self._init_submodules()

        # Start background polling thread
        if RYU_AVAILABLE:
            self._monitor_thread = hub.spawn(self._monitor_loop)

        log.info("SDNController initialised | poll_interval=%ds", POLL_INTERVAL)

    # ─────────────────────────────────────────────────────────────────────────
    # Sub-module Initialisation
    # ─────────────────────────────────────────────────────────────────────────

    def _init_submodules(self) -> None:
        """Lazily import and initialise the stats collector, classifier, QoS engine."""
        try:
            from monitor.stats_collector import StatsCollector
            self.stats_collector = StatsCollector()
            log.info("StatsCollector loaded")
        except Exception as exc:
            log.warning("StatsCollector not available: %s", exc)
            self.stats_collector = None

        try:
            from ml.classifier import TrafficClassifier
            self.classifier = TrafficClassifier()
            log.info("TrafficClassifier loaded")
        except Exception as exc:
            log.warning("TrafficClassifier not available: %s", exc)
            self.classifier = None

        try:
            from qos.policy_engine import QoSPolicyEngine
            self.qos_engine = QoSPolicyEngine()
            log.info("QoSPolicyEngine loaded")
        except Exception as exc:
            log.warning("QoSPolicyEngine not available: %s", exc)
            self.qos_engine = None

        try:
            from controller.flow_manager import FlowManager
            self.flow_manager = FlowManager()
            log.info("FlowManager loaded")
        except Exception as exc:
            log.warning("FlowManager not available: %s", exc)
            self.flow_manager = None

        # Notify live_store of model state so dashboard can display it
        model_loaded = self.classifier is not None and self.classifier.is_ready()
        model_classes = self.classifier.classes if model_loaded else []
        live_store.set_controller_online(
            switch_count=0,
            model_loaded=model_loaded,
            model_classes=model_classes,
        )
        log.info("live_store updated: model_loaded=%s", model_loaded)

    # ─────────────────────────────────────────────────────────────────────────
    # OpenFlow Event Handlers
    # ─────────────────────────────────────────────────────────────────────────

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev: Any) -> None:
        """Handle switch connection and install table-miss entry.

        The table-miss entry sends ALL unmatched packets to the controller.
        Without this, packets are silently dropped.
        """
        datapath = ev.msg.datapath
        ofproto  = datapath.ofproto
        parser   = datapath.ofproto_parser
        dpid     = datapath.id

        log.info("Switch connected: dpid=0x%016x", dpid)
        self.datapaths[dpid] = datapath

        # Update live_store switch count
        live_store.update_switch_count(len(self.datapaths))

        # Install table-miss: match everything, lowest priority, send to controller
        match  = parser.OFPMatch()
        actions = [parser.OFPActionOutput(ofproto.OFPP_CONTROLLER,
                                          ofproto.OFPCML_NO_BUFFER)]
        self._add_flow(datapath, priority=0, match=match, actions=actions)
        log.info("Table-miss entry installed on switch 0x%016x", dpid)

    @set_ev_cls(ofp_event.EventOFPStateChange,
                [MAIN_DISPATCHER, DEAD_DISPATCHER])
    def state_change_handler(self, ev: Any) -> None:
        """Track switch connect / disconnect events."""
        datapath = ev.datapath
        dpid     = datapath.id
        if ev.state == MAIN_DISPATCHER:
            self.datapaths[dpid] = datapath
            log.info("Switch CONNECTED: 0x%016x", dpid)
            live_store.update_switch_count(len(self.datapaths))
        elif ev.state == DEAD_DISPATCHER:
            self.datapaths.pop(dpid, None)
            log.warning("Switch DISCONNECTED: 0x%016x", dpid)
            live_store.update_switch_count(len(self.datapaths))
            if not self.datapaths:
                live_store.set_controller_offline()

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def packet_in_handler(self, ev: Any) -> None:
        """Handle incoming packets — L2 learning + forwarding.

        This method is called for every packet that has no matching
        flow entry. After learning the source MAC, it either unicasts
        or floods.
        """
        msg      = ev.msg
        datapath = msg.datapath
        ofproto  = datapath.ofproto
        parser   = datapath.ofproto_parser
        dpid     = datapath.id
        in_port  = msg.match["in_port"]

        pkt     = packet.Packet(msg.data)
        eth_pkt = pkt.get_protocol(ethernet.ethernet)

        if eth_pkt is None:
            return
        if eth_pkt.ethertype == ether_types.ETH_TYPE_LLDP:
            return  # Ignore LLDP

        dst_mac = eth_pkt.dst
        src_mac = eth_pkt.src

        # MAC learning
        self.mac_to_port[dpid][src_mac] = in_port

        # Decide output port
        if dst_mac in self.mac_to_port[dpid]:
            out_port = self.mac_to_port[dpid][dst_mac]
        else:
            out_port = ofproto.OFPP_FLOOD

        actions = [parser.OFPActionOutput(out_port)]

        # Install a proactive flow rule (avoid Packet-In for future packets)
        if out_port != ofproto.OFPP_FLOOD:
            match = parser.OFPMatch(in_port=in_port, eth_dst=dst_mac,
                                    eth_src=src_mac)
            if msg.buffer_id != ofproto.OFP_NO_BUFFER:
                self._add_flow(datapath, DEFAULT_PRIO, match, actions,
                               msg.buffer_id, IDLE_TIMEOUT, HARD_TIMEOUT)
            else:
                self._add_flow(datapath, DEFAULT_PRIO, match, actions,
                               idle_timeout=IDLE_TIMEOUT,
                               hard_timeout=HARD_TIMEOUT)

        # Send the original packet out
        data = None if msg.buffer_id != ofproto.OFP_NO_BUFFER else msg.data
        out  = parser.OFPPacketOut(
            datapath=datapath,
            buffer_id=msg.buffer_id,
            in_port=in_port,
            actions=actions,
            data=data,
        )
        datapath.send_msg(out)

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def flow_stats_reply_handler(self, ev: Any) -> None:
        """Receive flow statistics from switch and process them.

        For each flow entry received:
          1. Extract features
          2. Run ML prediction
          3. Apply QoS policy
          4. Write to CSV
        """
        body     = ev.msg.body
        dpid     = ev.msg.datapath.id
        datapath = ev.msg.datapath

        log.debug("Flow stats received from switch 0x%016x: %d flows",
                  dpid, len(body))

        flows_processed = 0
        for stat in body:
            # Skip table-miss entry (priority 0)
            if stat.priority == 0:
                continue

            flow_features = self._extract_features(stat, dpid)
            if flow_features is None:
                continue

            # ML classification
            predicted_class = "unknown"
            confidence       = 0.0
            if self.classifier:
                try:
                    predicted_class, confidence = self.classifier.predict(flow_features)
                except Exception as exc:
                    log.error("Classifier error: %s", exc)

            # QoS policy assignment + FlowMod
            if self.qos_engine and self.flow_manager:
                try:
                    policy = self.qos_engine.get_policy(predicted_class)
                    self.flow_manager.install_qos_rule(
                        datapath=datapath,
                        match=self._build_match(datapath, stat),
                        policy=policy,
                    )
                except Exception as exc:
                    log.error("QoS/FlowMod error: %s", exc)

            # Write to CSV
            if self.stats_collector:
                try:
                    self.stats_collector.write_record(
                        flow_features, predicted_class, confidence, dpid
                    )
                except Exception as exc:
                    log.error("CSV write error: %s", exc)

            flows_processed += 1

        log.info("Processed %d flows from switch 0x%016x", flows_processed, dpid)

    # ─────────────────────────────────────────────────────────────────────────
    # Background Monitor Loop
    # ─────────────────────────────────────────────────────────────────────────

    def _monitor_loop(self) -> None:
        """Periodically request flow stats from all connected switches.

        Runs in a Ryu green-thread (hub.spawn). Requests stats every
        POLL_INTERVAL seconds (default: 2s, from config).
        """
        log.info("Monitor loop started (interval=%ds)", POLL_INTERVAL)
        while True:
            for dpid, datapath in list(self.datapaths.items()):
                self._request_stats(datapath)
            hub.sleep(POLL_INTERVAL)

    def _request_stats(self, datapath: Any) -> None:
        """Send OFPFlowStatsRequest to a single switch."""
        parser  = datapath.ofproto_parser
        req     = parser.OFPFlowStatsRequest(datapath)
        datapath.send_msg(req)
        log.debug("FlowStatsRequest sent to switch 0x%016x", datapath.id)

    # ─────────────────────────────────────────────────────────────────────────
    # Helper Methods
    # ─────────────────────────────────────────────────────────────────────────

    def _add_flow(
        self,
        datapath: Any,
        priority: int,
        match: Any,
        actions: list,
        buffer_id: Optional[int] = None,
        idle_timeout: int = 0,
        hard_timeout: int = 0,
    ) -> None:
        """Install a flow entry on the switch via OFPFlowMod.

        Parameters
        ----------
        datapath : Ryu Datapath
        priority : int
        match : OFPMatch
        actions : list of OFPAction
        buffer_id : int | None
        idle_timeout : int
        hard_timeout : int
        """
        ofproto = datapath.ofproto
        parser  = datapath.ofproto_parser

        inst = [parser.OFPInstructionActions(
            ofproto.OFPIT_APPLY_ACTIONS, actions
        )]

        kwargs: Dict[str, Any] = dict(
            datapath=datapath,
            priority=priority,
            match=match,
            instructions=inst,
            idle_timeout=idle_timeout,
            hard_timeout=hard_timeout,
        )
        if buffer_id is not None:
            kwargs["buffer_id"] = buffer_id

        mod = parser.OFPFlowMod(**kwargs)
        datapath.send_msg(mod)

    def _extract_features(self, stat: Any, dpid: int) -> Optional[dict]:
        """Extract ML features from a flow statistics object.

        Parameters
        ----------
        stat : OFPFlowStats
        dpid : int

        Returns
        -------
        dict | None
            Feature dict, or None if duration is zero (can't compute rates).
        """
        duration = stat.duration_sec + stat.duration_nsec / 1e9
        if duration <= 0:
            return None

        packet_count = stat.packet_count
        byte_count   = stat.byte_count
        pps          = safe_divide(packet_count, duration)
        bps          = safe_divide(byte_count,   duration)
        avg_pkt_size = safe_divide(byte_count,   packet_count)

        # Extract match fields safely
        match   = stat.match
        src_ip  = str(match.get("ipv4_src", "0.0.0.0"))
        dst_ip  = str(match.get("ipv4_dst", "0.0.0.0"))
        src_port = int(match.get("tcp_src", match.get("udp_src", 0)))
        dst_port = int(match.get("tcp_dst", match.get("udp_dst", 0)))
        protocol = int(match.get("ip_proto", 0))

        return {
            "src_ip":                src_ip,
            "dst_ip":                dst_ip,
            "src_port":              src_port,
            "dst_port":              dst_port,
            "protocol":              protocol,
            "packet_count":          packet_count,
            "byte_count":            byte_count,
            "flow_duration_sec":     round(duration, 4),
            "packets_per_sec":       round(pps, 4),
            "bytes_per_sec":         round(bps, 4),
            "avg_packet_size_bytes": round(avg_pkt_size, 2),
            "switch_id":             f"0x{dpid:016x}",
            "timestamp":             get_timestamp(),
        }

    def _build_match(self, datapath: Any, stat: Any) -> Any:
        """Rebuild an OFPMatch from flow stat match fields."""
        parser = datapath.ofproto_parser
        match_fields: Dict[str, Any] = {}
        raw_match = stat.match
        for field in ("in_port", "eth_src", "eth_dst",
                      "ip_proto", "ipv4_src", "ipv4_dst",
                      "tcp_src", "tcp_dst", "udp_src", "udp_dst"):
            try:
                val = raw_match.get(field)
                if val is not None:
                    match_fields[field] = val
            except Exception:
                pass
        return parser.OFPMatch(**match_fields)
