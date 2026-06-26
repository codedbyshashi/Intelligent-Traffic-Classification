"""
controller/flow_manager.py
===========================
OpenFlow Flow Rule Manager — installs QoS-aware FlowMod rules.

Responsibilities:
  - Build OFPFlowMod messages from a QoS policy dict
  - Install priority-based flow rules on OVS switches
  - Keep a simple log of installed rules

Usage (called by SDNController):
    from controller.flow_manager import FlowManager
    fm = FlowManager()
    fm.install_qos_rule(datapath, match, policy)
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from utils.logger import get_logger
from utils.helpers import ConfigLoader

log = get_logger("sdn.controller", "logs/controller.log")
cfg = ConfigLoader()

try:
    from ryu.ofproto import ofproto_v1_3
    RYU_AVAILABLE = True
except ImportError:
    RYU_AVAILABLE = False


class FlowManager:
    """Installs QoS-aware OpenFlow FlowMod rules on OVS switches.

    Design:
      - Stateless: does not cache installed rules (switch manages state)
      - Simple: one method per operation
      - Safe: all errors caught and logged; never crash the controller
    """

    def __init__(self) -> None:
        self._idle_timeout = int(cfg.get("controller.idle_timeout", 30))
        self._hard_timeout = int(cfg.get("controller.hard_timeout", 120))
        log.debug("FlowManager ready | idle=%ds hard=%ds",
                  self._idle_timeout, self._hard_timeout)

    # ──────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────

    def install_qos_rule(
        self,
        datapath: Any,
        match: Any,
        policy: Dict[str, Any],
    ) -> bool:
        """Install an OpenFlow flow rule with QoS priority from *policy*.

        Parameters
        ----------
        datapath : Ryu Datapath
        match : OFPMatch
        policy : dict
            Must contain at least ``priority`` key.
            Optional: ``max_bandwidth_kbps``, ``queue_id``.

        Returns
        -------
        bool
            True if the FlowMod was sent successfully.
        """
        if not RYU_AVAILABLE:
            log.warning("FlowManager: Ryu not available — FlowMod skipped")
            return False

        try:
            parser   = datapath.ofproto_parser
            ofproto  = datapath.ofproto
            priority = int(policy.get("priority", 100))

            # Action: output to normal pipeline (let existing forwarding work)
            actions = [parser.OFPActionOutput(ofproto.OFPP_NORMAL)]
            inst    = [parser.OFPInstructionActions(
                ofproto.OFPIT_APPLY_ACTIONS, actions
            )]

            mod = parser.OFPFlowMod(
                datapath=datapath,
                priority=priority,
                match=match,
                instructions=inst,
                idle_timeout=self._idle_timeout,
                hard_timeout=self._hard_timeout,
                flags=ofproto.OFPFF_SEND_FLOW_REM,
            )
            datapath.send_msg(mod)

            log.info(
                "FlowMod installed | switch=0x%016x | priority=%d | class=%s",
                datapath.id, priority, policy.get("description", "?"),
            )
            return True

        except Exception as exc:
            log.error("FlowMod install failed: %s", exc, exc_info=True)
            return False

    def delete_all_flows(self, datapath: Any) -> None:
        """Remove all non-table-miss flows from a switch (useful for reset)."""
        if not RYU_AVAILABLE:
            return
        try:
            parser  = datapath.ofproto_parser
            ofproto = datapath.ofproto
            match   = parser.OFPMatch()
            mod = parser.OFPFlowMod(
                datapath=datapath,
                command=ofproto.OFPFC_DELETE,
                out_port=ofproto.OFPP_ANY,
                out_group=ofproto.OFPG_ANY,
                match=match,
            )
            datapath.send_msg(mod)
            log.info("All flows deleted from switch 0x%016x", datapath.id)
        except Exception as exc:
            log.error("delete_all_flows failed: %s", exc)
