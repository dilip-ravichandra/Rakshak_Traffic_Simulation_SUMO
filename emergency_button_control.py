#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════════════════╗
║   PROJECT RAKSHAK v5 — Smart Ambulance Green Corridor                  ║
║   City: Solapur, Maharashtra, India                                     ║
║                                                                          ║
║   CONTROLS:                                                              ║
║     E  — Trigger emergency dispatch (nearest ambulance responds)        ║
║     Q  — Quit simulation                                                ║
║                                                                          ║
║   USAGE:                                                                 ║
║     python emergency_button_control.py                   (GUI mode)     ║
║     python emergency_button_control.py --nogui           (headless)     ║
║     python emergency_button_control.py --auto-emergency 15 --end 180   ║
╚══════════════════════════════════════════════════════════════════════════╝
"""

import argparse
import math
import os
import random
import sys
import time


# ── SUMO HOME DETECTION ───────────────────────────────────────────────────
def _setup_sumo_home():
    if "SUMO_HOME" not in os.environ:
        for c in [
            r"D:\tools",
            r"C:\Program Files (x86)\Eclipse\Sumo",
            r"C:\Program Files\Eclipse\Sumo",
            r"C:\Sumo",
            r"/usr/share/sumo",
            r"/opt/sumo",
        ]:
            if os.path.exists(os.path.join(c, "tools")):
                os.environ["SUMO_HOME"] = c
                break

    if "SUMO_HOME" not in os.environ:
        print("[ERROR] SUMO_HOME not set. Install SUMO or set SUMO_HOME manually.")
        sys.exit(1)

    tools = os.path.join(os.environ["SUMO_HOME"], "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)


_setup_sumo_home()

import sumolib   # noqa: E402
import traci     # noqa: E402

# ── COLOUR HELPERS (ANSI, Windows-safe) ──────────────────────────────────
try:
    import ctypes
    ctypes.windll.kernel32.SetConsoleMode(
        ctypes.windll.kernel32.GetStdHandle(-11), 7)
except Exception:
    pass

RESET   = "\033[0m"
BOLD    = "\033[1m"
RED     = "\033[91m"
GREEN   = "\033[92m"
YELLOW  = "\033[93m"
BLUE    = "\033[94m"
MAGENTA = "\033[95m"
CYAN    = "\033[96m"
WHITE   = "\033[97m"
DIM     = "\033[2m"


def cprint(colour, tag, msg):
    ts = time.strftime("%H:%M:%S")
    print(f"{DIM}[{ts}]{RESET} {colour}{BOLD}[{tag:12s}]{RESET} {msg}")


# ── CONFIG ────────────────────────────────────────────────────────────────
WORKSPACE   = r"D:\tools\2026-03-18-22-53-42"
CONFIG      = os.path.join(WORKSPACE, "emergency_part.sumocfg")
SIM_STEP    = 0.5

# Map area focus
AREA_CENTER      = (3500.0, 2100.0)
AREA_RADIUS_M    = 1800.0

# Ambulance behaviour
AMBULANCE_COUNT         = 4
PATROL_REASSIGN_DIST    = 35.0
PATROL_SPEED_FACTOR     = 0.85
EMERGENCY_SPEED_FACTOR  = 2.00
ACCIDENT_WAIT_MIN_S     = 17.0
ACCIDENT_WAIT_MAX_S     = 17.0
HOSPITAL_DWELL_S        = 15.0
HOSPITAL_REACH_RADIUS_M = 14.0
PATH_REDRAW_INTERVAL_S  = 1.0
ACCIDENT_REROUTE_INTERVAL_S = 2.0

# GUI pacing
DEFAULT_GUI_DELAY_MS    = 50
EMERGENCY_GUI_DELAY_MS  = 15

# Corridor & yielding constants
ROUTE_LOOKAHEAD_EDGES   = 12          # edges ahead for TL preemption
ROUTE_CLEAR_LOOKAHEAD   = 14          # edges ahead for traffic clearing
TRAFFIC_STOP_RADIUS_M   = 28.0        # hard stop zone around ambulance
TRAFFIC_SLOW_RADIUS_M   = 135.0       # slow zone
TRAFFIC_CREEP_MPS       = 1.0         # speed when forced to creep
TRAFFIC_SLOW_MPS        = 5.0         # speed when slowing
FORCE_SIDE_MPS          = 8.5         # speed when pushed aside
SAME_DIR_MAX_DEG        = 85.0        # max angle diff = "same direction"
CRITICAL_AHEAD_M        = 95.0        # critical front-blocker distance
HARD_REMOVE_AHEAD_M     = 80.0        # remove hard blocker directly in front
PRIORITY_FRONT_M        = 50.0        # strict high-priority zone ahead of ambulance
FRONT_WIDTH_M           = 12.0        # lateral half-width for front-blocker check
LANE_CHANGE_DUR_S       = 5.0         # duration for forced lane change

# Visual
VIEW_ID             = "View #0"
PATH_POLY_ID        = "RAKSHAK_PATH"
ACC_POI_ID          = "RAKSHAK_ACCIDENT"
PATIENT_POI_ID      = "RAKSHAK_PATIENT"
SUCCESS_POI_ID      = "RAKSHAK_SUCCESS"
HUMAN_POI_PREFIX    = "RAKSHAK_HUMAN_"
SIGNAL_POI_PREFIX   = "RAKSHAK_SIG_"
FLASH_POLY_PREFIX   = "RAKSHAK_FLASH_"

# Hospitals (x, y, name, nearest_edge_hint)
HOSPITAL_CHOICES = [
    (3727.73, 1301.58, "Hospital Main"),
    (3359.47, 2028.34, "District Hospital"),
    (3237.14, 2068.09, "Devini Eye Hospital"),
    (3338.49, 1922.46, "General Hospital"),
    (3472.00, 2190.00, "City Care Hospital"),
    (3590.00, 1845.00, "Westside Trauma Center"),
    (3415.00, 1695.00, "Community Medical Center"),
    (3260.00, 2245.00, "North Emergency Clinic"),
]

# TL junctions with exact programIDs (from net analysis)
TL_EMERGENCY_PROGRAM  = "emergency"
TL_NORMAL_PROGRAM     = "0"

# All 8 real TL junction IDs in this network
ALL_TL_IDS = [
    "11277132081", "1474299153", "3345763619", "3760364148",
    "4373919700",  "4376877470", "4408064911", "672520193",
]


# ═══════════════════════════════════════════════════════════════════════════
#   EMERGENCY CONTROLLER
# ═══════════════════════════════════════════════════════════════════════════
class EmergencyController:
    def __init__(self, net, use_gui=True):
        self.net        = net
        self.use_gui    = use_gui

        # Ambulance registry: vid -> {status, target_edge}
        self.ambulances: dict = {}

        # Routing
        self.area_edges:     list  = self._collect_area_edges()
        self.route_counter:  int   = 0
        self.ambulance_type: str   = "emergency_button_ambulance"

        # Emergency state machine
        self.emergency_active:    bool  = False
        self.assigned_veh:        str   = None
        self.mission_phase:       str   = None   # "TO_ACCIDENT" | "AT_ACCIDENT_WAIT" | "TO_HOSPITAL" | "AT_HOSPITAL_WAIT"
        self.accident_edge:       str   = None
        self.accident_xy:         tuple = None
        self.accident_wait_until: float = 0.0
        self.hospital_wait_until: float = 0.0
        self.target_hospital:     dict  = None
        self.target_hospital_xy:  tuple = None
        self.hospital_path:       list  = []
        self.last_hospital_rankings: list = []
        self.mission_start_t:     float = 0.0
        self._last_path_draw_t:   float = -1.0
        self._last_accident_reroute_t: float = -1.0

        # TL corridor management
        self.tl_prev_program: dict = {}   # tl_id -> program restored on deactivation
        self.tl_green_active: set  = set()
        self.last_corridor_tls: set = set()

        # Traffic control
        self.controlled_vehicles: set = set()
        self.signal_markers: set = set()

        # Pulse/flash animation
        self.flash_step: int = 0

        # Stats
        self.total_emergencies: int   = 0
        self.total_responses:   int   = 0
        self.response_times:    list  = []

    def _set_gui_delay_safe(self, delay_ms):
        # Compatibility no-op.
        # Some SUMO/TraCI builds reject GUI delay changes at runtime
        # ("unsupported variable 0x7e"). Keep simulation stable by skipping it.
        return

    # ──────────────────────────────────────────────────────────────────────
    # GEOMETRY
    # ──────────────────────────────────────────────────────────────────────
    @staticmethod
    def _dist(a, b):
        return math.hypot(a[0] - b[0], a[1] - b[1])

    def _edge_mid(self, edge):
        shape = edge.getShape()
        return shape[len(shape) // 2] if shape else None

    def _collect_area_edges(self):
        cands = []
        for e in self.net.getEdges():
            eid = e.getID()
            if eid.startswith(":"):
                continue
            if not (e.allows("passenger") or e.allows("emergency")):
                continue
            mid = self._edge_mid(e)
            if mid and self._dist(mid, AREA_CENTER) <= AREA_RADIUS_M:
                cands.append(eid)
        if len(cands) < 20:
            raise RuntimeError(f"Only {len(cands)} area edges — check AREA_CENTER/RADIUS")
        cprint(CYAN, "INIT", f"Area edges in focus zone: {len(cands)}")
        return cands

    def _rand_edge(self):
        return random.choice(self.area_edges)

    def _nearest_driveable_edge_to_xy(self, x, y):
        """Find nearest non-internal driveable edge around a coordinate.

        Precision strategy:
        1) TraCI convertRoad (emergency class) at exact and nearby offsets
        2) Nearest lane search (more precise than edge midpoint distance)
        3) Edge-neighbor fallback
        """
        # 1) convertRoad exact + local offsets to avoid landing on internal ':' edges.
        probe_offsets = [
            (0.0, 0.0),
            (4.0, 0.0), (-4.0, 0.0), (0.0, 4.0), (0.0, -4.0),
            (8.0, 0.0), (-8.0, 0.0), (0.0, 8.0), (0.0, -8.0),
        ]
        for dx, dy in probe_offsets:
            try:
                edge_id, _, _ = traci.simulation.convertRoad(float(x) + dx, float(y) + dy, False, "emergency")
            except traci.TraCIException:
                edge_id = None
            if edge_id and not edge_id.startswith(":"):
                try:
                    e = self.net.getEdge(edge_id)
                    if e.allows("emergency") or e.allows("passenger"):
                        return edge_id
                except Exception:
                    pass

        # 2) nearest lane search (most precise geometry distance to drivable lane)
        for radius in (40.0, 80.0, 150.0, 300.0, 600.0, 1000.0):
            try:
                lanes = self.net.getNeighboringLanes(float(x), float(y), radius)
            except Exception:
                lanes = []
            if not lanes:
                continue

            best = None
            best_d = float("inf")
            for lane, dist in lanes:
                try:
                    lid = lane.getID()
                    if lid.startswith(":"):
                        continue
                    edge = lane.getEdge()
                    eid = edge.getID()
                    if not eid or eid.startswith(":"):
                        continue
                    if not (edge.allows("emergency") or edge.allows("passenger")):
                        continue
                except Exception:
                    continue

                if dist < best_d:
                    best = eid
                    best_d = dist

            if best:
                return best

        # 3) edge-neighbor fallback
        for radius in (80.0, 150.0, 300.0, 600.0, 1000.0):
            try:
                neighbors = self.net.getNeighboringEdges(float(x), float(y), radius)
            except Exception:
                neighbors = []
            if not neighbors:
                continue

            best = None
            best_d = float("inf")
            for edge, dist in neighbors:
                try:
                    eid = edge.getID()
                except Exception:
                    continue
                if not eid or eid.startswith(":"):
                    continue
                try:
                    if not (edge.allows("emergency") or edge.allows("passenger")):
                        continue
                except Exception:
                    continue
                if dist < best_d:
                    best = eid
                    best_d = dist

            if best:
                return best

        return None

    def _route_id(self, prefix):
        self.route_counter += 1
        return f"{prefix}_{self.route_counter:06d}"

    # ──────────────────────────────────────────────────────────────────────
    # DIJKSTRA / ROUTING
    # ──────────────────────────────────────────────────────────────────────
    def _find_path(self, from_edge, to_edge):
        """Try sumolib Dijkstra first, fall back to TraCI findRoute."""
        if not from_edge or not to_edge:
            return None
        if from_edge.startswith(":") or to_edge.startswith(":"):
            return None
        if from_edge == to_edge:
            return [from_edge]
        # 1) sumolib Dijkstra (accurate, uses full network graph)
        try:
            f = self.net.getEdge(from_edge)
            t = self.net.getEdge(to_edge)
            path, _ = self.net.getShortestPath(f, t, vClass="emergency")
            if path:
                return [e.getID() for e in path]
        except Exception:
            pass
        # 2) TraCI server-side route
        try:
            rr = traci.simulation.findRoute(from_edge, to_edge, vType=self.ambulance_type)
            if rr and rr.edges:
                return list(rr.edges)
        except traci.TraCIException:
            pass
        return None

    def _path_len(self, path):
        total = 0.0
        for eid in path:
            try:
                total += traci.lane.getLength(f"{eid}_0")
            except traci.TraCIException:
                pass
        return total

    # ──────────────────────────────────────────────────────────────────────
    # VEHICLE TYPE
    # ──────────────────────────────────────────────────────────────────────
    def _ensure_ambulance_type(self):
        try:
            known = set(traci.vehicletype.getIDList())
        except traci.TraCIException:
            return

        if "emergency_button_ambulance" in known:
            self.ambulance_type = "emergency_button_ambulance"
            return

        # Runtime fallback: copy from closest available type
        bases = ["DEFAULT_VEHTYPE", "veh_passenger"]
        base = next((b for b in bases if b in known), next(iter(known), None))
        if base is None:
            return
        try:
            traci.vehicletype.copy(base, "emergency_button_ambulance")
            traci.vehicletype.setColor("emergency_button_ambulance", (255, 255, 255, 255))
            traci.vehicletype.setLength("emergency_button_ambulance", 6.9)
            traci.vehicletype.setWidth("emergency_button_ambulance", 2.45)
            traci.vehicletype.setMaxSpeed("emergency_button_ambulance", 24.0)
            traci.vehicletype.setEmergencyDecel("emergency_button_ambulance", 9.0)
            traci.vehicletype.setAccel("emergency_button_ambulance", 2.8)
            traci.vehicletype.setDecel("emergency_button_ambulance", 6.0)
            self.ambulance_type = "emergency_button_ambulance"
            cprint(YELLOW, "INIT", "Runtime ambulance type created from copy.")
        except traci.TraCIException:
            self.ambulance_type = base
            cprint(YELLOW, "INIT", f"Ambulance type fallback: {base}")

    # ──────────────────────────────────────────────────────────────────────
    # HOSPITAL INITIALISATION
    # ──────────────────────────────────────────────────────────────────────
    def init_hospitals(self):
        self.hospitals = []
        for i, (x, y, name) in enumerate(HOSPITAL_CHOICES, start=1):
            edge_id = None
            try:
                edge_id, _, _ = traci.simulation.convertRoad(float(x), float(y))
            except traci.TraCIException:
                edge_id = None

            if not edge_id or edge_id.startswith(":"):
                edge_id = self._nearest_driveable_edge_to_xy(float(x), float(y))

            if not edge_id or edge_id.startswith(":"):
                continue
            self.hospitals.append({"id": f"H{i:02d}", "name": name,
                                    "xy": (float(x), float(y)), "edge": edge_id})
            if self.use_gui:
                self._add_hospital_poi(i, x, y, name)
        cprint(CYAN, "INIT", f"Hospitals ready: {len(self.hospitals)}")

    def _add_hospital_poi(self, i, x, y, name):
        pid = f"HOSP_DYN_{i:02d}"
        try:
            if pid in traci.poi.getIDList():
                traci.poi.remove(pid)
            traci.poi.add(pid, float(x), float(y), (255, 0, 128, 255),
                          "hospital", 28, "", 26, 26, 0, "")
            traci.poi.setParameter(pid, "name", f"🏥 {name}")
        except traci.TraCIException:
            pass

    def _choose_hospital(self, from_edge):
        # Dijkstra-based nearest hospital: choose minimum road-network path length.
        candidates = []
        for h in self.hospitals:
            path = self._find_path(from_edge, h["edge"])
            if not path:
                continue
            plen = self._path_len(path)
            candidates.append((h, path, plen))

        if not candidates:
            self.last_hospital_rankings = []
            return None, None, float("inf")

        candidates.sort(key=lambda x: x[2])
        self.last_hospital_rankings = [(c[0]["name"], c[2]) for c in candidates]
        best_h, best_path, best_len = candidates[0]
        return best_h, best_path, best_len

    # ──────────────────────────────────────────────────────────────────────
    # AMBULANCE PATROL
    # ──────────────────────────────────────────────────────────────────────
    def spawn_ambulances(self):
        self._ensure_ambulance_type()
        count = 0
        for i in range(max(AMBULANCE_COUNT, 4)):
            vid = f"AMB_{i+1:02d}"
            start, target = self._rand_edge(), self._rand_edge()
            path = self._find_path(start, target)
            if not path:
                continue
            rid = self._route_id("PATROL")
            try:
                traci.route.add(rid, path)
                traci.vehicle.add(vid, rid, typeID=self.ambulance_type,
                                  depart="now", departLane="best", departSpeed="max")
                traci.vehicle.setColor(vid, (255, 255, 255, 255))
                traci.vehicle.setSpeedFactor(vid, PATROL_SPEED_FACTOR)
                self.ambulances[vid] = {"status": "PATROL", "target_edge": target}
                count += 1
            except traci.TraCIException:
                continue
        cprint(CYAN, "INIT", f"Ambulances spawned: {count}")

    def patrol_step(self):
        alive = set(traci.vehicle.getIDList())
        for vid, st in list(self.ambulances.items()):
            if st["status"] != "PATROL":
                continue
            if vid not in alive:
                # Respawn if lost
                self._respawn_ambulance(vid)
                continue
            try:
                pos = traci.vehicle.getPosition(vid)
                tx, ty = traci.simulation.convert2D(st["target_edge"], 0.0)
                if self._dist(pos, (tx, ty)) <= PATROL_REASSIGN_DIST:
                    self._assign_patrol(vid)
            except traci.TraCIException:
                continue

    def _respawn_ambulance(self, vid):
        start, target = self._rand_edge(), self._rand_edge()
        path = self._find_path(start, target)
        if not path:
            return
        rid = self._route_id("PATROL")
        try:
            traci.route.add(rid, path)
            traci.vehicle.add(vid, rid, typeID=self.ambulance_type,
                              depart="now", departLane="best", departSpeed="max")
            traci.vehicle.setColor(vid, (255, 255, 255, 255))
            traci.vehicle.setSpeedFactor(vid, PATROL_SPEED_FACTOR)
            self.ambulances[vid] = {"status": "PATROL", "target_edge": target}
        except traci.TraCIException:
            pass

    def _assign_patrol(self, vid):
        try:
            cur = traci.vehicle.getRoadID(vid)
            if not cur or cur.startswith(":"):
                return
            nxt = self._rand_edge()
            path = self._find_path(cur, nxt)
            if not path:
                return
            traci.vehicle.setRoute(vid, path)
            traci.vehicle.setColor(vid, (255, 255, 255, 255))
            traci.vehicle.setSpeedFactor(vid, PATROL_SPEED_FACTOR)
            self.ambulances[vid]["target_edge"] = nxt
        except traci.TraCIException:
            pass

    def _find_nearest_ambulance(self, acc_edge):
        best_vid, best_path, best_len = None, None, float("inf")
        alive = set(traci.vehicle.getIDList())
        for vid, st in self.ambulances.items():
            if vid not in alive:
                continue
            if st["status"] == "RESPONDING":
                continue  # already on mission
            try:
                cur = traci.vehicle.getRoadID(vid)
                if not cur or cur.startswith(":"):
                    continue
                path = self._find_path(cur, acc_edge)
                if not path:
                    continue
                plen = self._path_len(path)
                if plen < best_len:
                    best_vid, best_path, best_len = vid, path, plen
            except traci.TraCIException:
                continue
        return best_vid, best_path, best_len

    # ──────────────────────────────────────────────────────────────────────
    # TRAFFIC LIGHT CORRIDOR — programme-switch approach (safe restore)
    # ──────────────────────────────────────────────────────────────────────
    def _activate_tl_corridor(self, route_edges):
        route_set = set(route_edges)
        needed = set()

        for tl_id in ALL_TL_IDS:
            try:
                lanes = traci.trafficlight.getControlledLanes(tl_id)
                for lane in lanes:
                    edge = lane.rsplit("_", 1)[0]
                    if edge in route_set:
                        needed.add(tl_id)
                        break
            except traci.TraCIException:
                continue

        # Switch new ones to emergency
        for tl_id in needed - self.tl_green_active:
            try:
                # Save current programme so we can restore it exactly
                cur_prog = traci.trafficlight.getProgram(tl_id)
                self.tl_prev_program[tl_id] = cur_prog
                traci.trafficlight.setProgram(tl_id, TL_EMERGENCY_PROGRAM)
                cprint(GREEN, "TL-GREEN",
                       f"Signal {tl_id} → EMERGENCY (was prog={cur_prog})")
            except traci.TraCIException as e:
                cprint(YELLOW, "TL-WARN", f"{tl_id}: {e}")
                continue

        # Restore ones no longer needed
        for tl_id in self.tl_green_active - needed:
            self._restore_single_tl(tl_id)

        if needed != self.last_corridor_tls:
            if needed:
                cprint(GREEN, "CORRIDOR", f"{len(needed)} TL(s) on GREEN corridor")
            else:
                cprint(DIM + WHITE, "CORRIDOR", "No TLs matched current route segment")
            self.last_corridor_tls = set(needed)

        self.tl_green_active = needed
        self._refresh_signal_green_marks(needed)

    def _restore_single_tl(self, tl_id):
        prog = self.tl_prev_program.get(tl_id, TL_NORMAL_PROGRAM)
        try:
            traci.trafficlight.setProgram(tl_id, prog)
            cprint(DIM + WHITE, "TL-RESTORE",
                   f"Signal {tl_id} → NORMAL (prog={prog})")
        except traci.TraCIException:
            pass
        self.tl_green_active.discard(tl_id)

    def _restore_all_tls(self):
        for tl_id in list(self.tl_green_active):
            self._restore_single_tl(tl_id)
        self.tl_green_active.clear()
        self.last_corridor_tls.clear()

    # ──────────────────────────────────────────────────────────────────────
    # DIRECTION HELPERS
    # ──────────────────────────────────────────────────────────────────────
    @staticmethod
    def _angle_diff(a, b):
        """Smallest unsigned difference between two SUMO headings (0=N, 90=E)."""
        d = abs(a - b) % 360.0
        return d if d <= 180.0 else 360.0 - d

    def _same_direction(self, amb_angle, other_angle):
        return self._angle_diff(amb_angle, other_angle) <= SAME_DIR_MAX_DEG

    def _opposite_direction(self, amb_angle, other_angle):
        diff = self._angle_diff(amb_angle, other_angle)
        return diff >= (180.0 - SAME_DIR_MAX_DEG)

    @staticmethod
    def _forward_component(ax, ay, ang_deg, ox, oy):
        """Signed forward distance of (ox,oy) relative to ambulance facing."""
        rad = math.radians(ang_deg)
        vx, vy = math.sin(rad), math.cos(rad)
        return (ox - ax) * vx + (oy - ay) * vy

    @staticmethod
    def _lateral_component(ax, ay, ang_deg, ox, oy):
        rad = math.radians(ang_deg)
        vx, vy = math.sin(rad), math.cos(rad)
        return abs((ox - ax) * (-vy) + (oy - ay) * vx)

    def _is_blocker(self, ax, ay, amb_ang, ox, oy, other_ang):
        """True only for same-direction vehicles directly ahead of ambulance."""
        if self._opposite_direction(amb_ang, other_ang):
            return False  # NEVER touch opposite-lane traffic
        if not self._same_direction(amb_ang, other_ang):
            return False  # crossing traffic — do not block
        fwd = self._forward_component(ax, ay, amb_ang, ox, oy)
        lat = self._lateral_component(ax, ay, amb_ang, ox, oy)
        return 0.0 < fwd <= CRITICAL_AHEAD_M and lat <= FRONT_WIDTH_M

    def _target_clear_lane(self, cur_lane, n_lanes, amb_lane=None):
        """Move vehicle toward a side lane to clear the ambulance path."""
        if n_lanes <= 1:
            return cur_lane
        right, left = 0, n_lanes - 1
        if n_lanes == 2:
            return left if cur_lane == right else right
        # 3+ lanes: push to nearest side away from ambulance
        if amb_lane is not None:
            return left if amb_lane <= n_lanes // 2 else right
        return right if cur_lane > 0 else left

    # ──────────────────────────────────────────────────────────────────────
    # TRAFFIC CONTROL — only same-direction blockers
    # ──────────────────────────────────────────────────────────────────────
    def _corridor_edges_ahead(self, vid):
        try:
            route = traci.vehicle.getRoute(vid)
            idx   = traci.vehicle.getRouteIndex(vid)
            if idx < 0 or not route:
                return set()
            look = route[idx: idx + ROUTE_CLEAR_LOOKAHEAD]
            return {e for e in look if e and not e.startswith(":")}
        except traci.TraCIException:
            return set()

    def _control_corridor_traffic(self, vid):
        try:
            ax, ay   = traci.vehicle.getPosition(vid)
            amb_ang  = traci.vehicle.getAngle(vid)
            amb_spd  = traci.vehicle.getSpeed(vid)
            amb_edge = traci.vehicle.getRoadID(vid)
            amb_lane = traci.vehicle.getLaneIndex(vid)
            amb_lpos = traci.vehicle.getLanePosition(vid)
        except traci.TraCIException:
            return

        corridor = self._corridor_edges_ahead(vid)
        controlled_now = set()
        alive = set(traci.vehicle.getIDList())

        for other in alive:
            if other == vid or other in self.ambulances:
                continue
            try:
                ox, oy     = traci.vehicle.getPosition(other)
                other_ang  = traci.vehicle.getAngle(other)
                other_edge = traci.vehicle.getRoadID(other)
                if not other_edge:
                    continue

                d = self._dist((ax, ay), (ox, oy))

                # ── OPPOSITE-LANE GUARD ──────────────────────────────────
                # If vehicle is going the opposite direction, NEVER touch it.
                if self._opposite_direction(amb_ang, other_ang):
                    continue

                on_corridor = other_edge in corridor
                if not on_corridor and d > TRAFFIC_SLOW_RADIUS_M:
                    continue

                # Check same direction before any control
                if not self._same_direction(amb_ang, other_ang):
                    continue  # crossing — leave alone

                # Any same-direction vehicle ahead on corridor that can slow ambulance
                # gets strict priority treatment in first 50m (stop or vanish).
                fwd = self._forward_component(ax, ay, amb_ang, ox, oy)
                lat = self._lateral_component(ax, ay, amb_ang, ox, oy)
                if (on_corridor or other_edge == amb_edge) and (0.0 < fwd <= PRIORITY_FRONT_M) and (lat <= FRONT_WIDTH_M * 2.0):
                    try:
                        other_spd = traci.vehicle.getSpeed(other)
                        if other_spd <= amb_spd + 0.5:
                            n_lanes = traci.edge.getLaneNumber(other_edge)
                            cur_l = traci.vehicle.getLaneIndex(other)
                            moved_aside = False

                            if n_lanes > 1:
                                tgt = self._target_clear_lane(cur_l, n_lanes, amb_lane)
                                if tgt != cur_l:
                                    traci.vehicle.changeLane(other, tgt, LANE_CHANGE_DUR_S)
                                    moved_aside = True

                            # Stop if we can push aside; otherwise vanish to guarantee priority.
                            if moved_aside:
                                traci.vehicle.setSpeed(other, 0.0)
                                controlled_now.add(other)
                            else:
                                traci.vehicle.remove(other)
                            continue
                    except traci.TraCIException:
                        pass

                # ── DIRECT SAME-LANE BLOCKER ─────────────────────────────
                same_lane_ahead = False
                same_lane_gap = None
                if other_edge == amb_edge:
                    try:
                        if traci.vehicle.getLaneIndex(other) == amb_lane:
                            gap = traci.vehicle.getLanePosition(other) - amb_lpos
                            same_lane_ahead = 0.0 < gap <= CRITICAL_AHEAD_M
                            same_lane_gap = gap
                    except traci.TraCIException:
                        pass

                is_front_block = self._is_blocker(ax, ay, amb_ang, ox, oy, other_ang)

                if same_lane_ahead or is_front_block:
                    # Force aside or creep
                    try:
                        # Hard guarantee: if a same-lane blocker is very close in front,
                        # remove it to instantly clear ambulance path.
                        if same_lane_gap is not None and same_lane_gap <= HARD_REMOVE_AHEAD_M:
                            traci.vehicle.remove(other)
                            continue

                        n_lanes = traci.edge.getLaneNumber(other_edge)
                        cur_l   = traci.vehicle.getLaneIndex(other)
                        moved_aside = False
                        if n_lanes > 1:
                            tgt = self._target_clear_lane(cur_l, n_lanes, amb_lane)
                            if tgt != cur_l:
                                traci.vehicle.changeLane(other, tgt, LANE_CHANGE_DUR_S)
                                moved_aside = True
                        traci.vehicle.setSpeed(other, FORCE_SIDE_MPS if moved_aside else TRAFFIC_CREEP_MPS)
                        controlled_now.add(other)
                        continue
                    except traci.TraCIException:
                        pass

                # ── GENERAL CORRIDOR SLOW ────────────────────────────────
                if on_corridor and d <= TRAFFIC_SLOW_RADIUS_M:
                    try:
                        if d <= TRAFFIC_STOP_RADIUS_M:
                            traci.vehicle.setSpeed(other, TRAFFIC_CREEP_MPS)
                        else:
                            spd = traci.vehicle.getSpeed(other)
                            traci.vehicle.setSpeed(other, min(spd, TRAFFIC_SLOW_MPS))
                        controlled_now.add(other)
                    except traci.TraCIException:
                        pass

            except traci.TraCIException:
                continue

        # Release vehicles that left the controlled set
        released = self.controlled_vehicles - controlled_now
        still_alive = set(traci.vehicle.getIDList())
        for other in released:
            if other not in still_alive:
                continue
            try:
                traci.vehicle.setSpeed(other, -1)
            except traci.TraCIException:
                pass

        self.controlled_vehicles = controlled_now

    def _release_all_traffic(self):
        alive = set(traci.vehicle.getIDList())
        for other in list(self.controlled_vehicles):
            if other not in alive:
                continue
            try:
                traci.vehicle.setSpeed(other, -1)
            except traci.TraCIException:
                pass
        self.controlled_vehicles.clear()

    # ──────────────────────────────────────────────────────────────────────
    # VISUAL DRAWING
    # ──────────────────────────────────────────────────────────────────────
    def _draw_route_path(self, route_edges):
        if not self.use_gui:
            return
        try:
            if PATH_POLY_ID in traci.polygon.getIDList():
                traci.polygon.remove(PATH_POLY_ID)
        except traci.TraCIException:
            pass

        pts = []
        for eid in route_edges:
            try:
                shp = traci.lane.getShape(f"{eid}_0")
                for p in shp:
                    if not pts or pts[-1] != p:
                        pts.append(p)
            except traci.TraCIException:
                continue
        if len(pts) < 2:
            return
        try:
            traci.polygon.add(PATH_POLY_ID, pts,
                              color=(0, 120, 255, 235),
                              fill=False, layer=50, lineWidth=7.0)
        except traci.TraCIException:
            pass

    def _draw_accident(self, x, y):
        if not self.use_gui:
            return
        try:
            if ACC_POI_ID in traci.poi.getIDList():
                traci.poi.remove(ACC_POI_ID)
            traci.poi.add(ACC_POI_ID, x, y, (255, 40, 40, 255),
                          "accident", 30, "", 34, 34, 0, "")
            traci.poi.setParameter(ACC_POI_ID, "name", "⚠ ACCIDENT SCENE")
        except traci.TraCIException:
            pass

        # Red patient marker (person pickup point)
        try:
            if PATIENT_POI_ID in traci.poi.getIDList():
                traci.poi.remove(PATIENT_POI_ID)
            traci.poi.add(PATIENT_POI_ID, x + 6.0, y + 4.0, (255, 0, 0, 255),
                          "person", 35, "", 28, 28, 0, "")
            traci.poi.setParameter(PATIENT_POI_ID, "name", "🔴 PATIENT PICKUP")
        except traci.TraCIException:
            pass

        # Human marks on road near accident
        human_offsets = [(-8.0, 7.0), (9.0, -6.0), (-6.0, -8.0), (7.0, 9.0)]
        for i, (dx, dy) in enumerate(human_offsets, start=1):
            pid = f"{HUMAN_POI_PREFIX}{i}"
            try:
                if pid in traci.poi.getIDList():
                    traci.poi.remove(pid)
                traci.poi.add(pid, x + dx, y + dy, (255, 0, 0, 255),
                              "person", 33, "", 20, 20, 0, "")
                traci.poi.setParameter(pid, "name", "🧍")
            except traci.TraCIException:
                pass

    def _draw_success_message(self, x, y):
        if not self.use_gui:
            return
        try:
            if SUCCESS_POI_ID in traci.poi.getIDList():
                traci.poi.remove(SUCCESS_POI_ID)
            traci.poi.add(SUCCESS_POI_ID, x, y + 18.0, (0, 255, 0, 255),
                          "success", 60, "", 56, 56, 0, "")
            traci.poi.setParameter(SUCCESS_POI_ID, "name", "✅✅  MISSION SUCCESS  ✅✅")
        except traci.TraCIException:
            pass

    def _refresh_signal_green_marks(self, active_tls):
        if not self.use_gui:
            return

        want_ids = set()
        for tl_id in active_tls:
            pid = f"{SIGNAL_POI_PREFIX}{tl_id}"
            want_ids.add(pid)
            try:
                if pid in traci.poi.getIDList():
                    continue
                x, y = traci.junction.getPosition(tl_id)
                traci.poi.add(pid, x, y, (0, 255, 0, 255),
                              "signal-green", 45, "", 24, 24, 0, "")
                traci.poi.setParameter(pid, "name", "🟢 GREEN")
            except traci.TraCIException:
                pass

        # Remove stale markers
        stale = self.signal_markers - want_ids
        for pid in stale:
            try:
                if pid in traci.poi.getIDList():
                    traci.poi.remove(pid)
            except traci.TraCIException:
                pass

        self.signal_markers = want_ids

    def _clear_signal_green_marks(self):
        if not self.use_gui:
            return
        for pid in list(self.signal_markers):
            try:
                if pid in traci.poi.getIDList():
                    traci.poi.remove(pid)
            except traci.TraCIException:
                pass
        self.signal_markers.clear()

    def _clear_visuals(self):
        if not self.use_gui:
            return
        for pid in [PATH_POLY_ID, ACC_POI_ID, PATIENT_POI_ID, SUCCESS_POI_ID]:
            try:
                ids = traci.polygon.getIDList() if "PATH" in pid else traci.poi.getIDList()
                if pid in ids:
                    (traci.polygon if "PATH" in pid else traci.poi).remove(pid)
            except traci.TraCIException:
                pass

        for i in range(1, 5):
            pid = f"{HUMAN_POI_PREFIX}{i}"
            try:
                if pid in traci.poi.getIDList():
                    traci.poi.remove(pid)
            except traci.TraCIException:
                pass

        self._clear_signal_green_marks()

    # ──────────────────────────────────────────────────────────────────────
    # EMERGENCY TRIGGER
    # ──────────────────────────────────────────────────────────────────────
    def trigger_emergency(self, sim_t=0.0):
        if self.emergency_active:
            cprint(YELLOW, "EMERGENCY", "Already active — wait for current response to complete.")
            return

        # Select accident location (prefer TL-controlled intersections)
        tl_edges = []
        for tl_id in ALL_TL_IDS:
            try:
                for lane in traci.trafficlight.getControlledLanes(tl_id):
                    e = lane.rsplit("_", 1)[0]
                    if not e.startswith(":"):
                        tl_edges.append(e)
            except traci.TraCIException:
                pass

        self.accident_edge = random.choice(tl_edges) if tl_edges else self._rand_edge()
        try:
            ax, ay = traci.simulation.convert2D(self.accident_edge, 0.0)
            self.accident_xy = (ax, ay)
        except traci.TraCIException:
            cprint(RED, "EMERGENCY", "Could not resolve accident coordinate.")
            return

        # Find nearest ambulance via Dijkstra
        vid, amb_path, amb_len = self._find_nearest_ambulance(self.accident_edge)
        if vid is None:
            cprint(RED, "EMERGENCY", "No reachable ambulance found.")
            return

        # Build route only to accident first; hospital leg is assigned after scene hold.
        full_path = list(amb_path)

        # Activate emergency state
        self.emergency_active   = True
        self.assigned_veh       = vid
        self.mission_phase      = "TO_ACCIDENT"
        self.target_hospital    = None
        self.target_hospital_xy = None
        self.hospital_path      = []
        self.mission_start_t    = sim_t
        self.accident_wait_until = 0.0
        self.ambulances[vid]["status"] = "RESPONDING"

        # Configure ambulance
        try:
            traci.vehicle.setRoute(vid, full_path)
            traci.vehicle.setColor(vid, (255, 255, 255, 255))
            traci.vehicle.setSpeedFactor(vid, EMERGENCY_SPEED_FACTOR)
            if self.use_gui:
                traci.gui.trackVehicle(VIEW_ID, vid)
                traci.gui.setZoom(VIEW_ID, 1600)
                self._set_gui_delay_safe(EMERGENCY_GUI_DELAY_MS)
        except traci.TraCIException:
            pass

        # Activate corridor
        self._activate_tl_corridor(full_path)
        self._draw_route_path(full_path)
        self._draw_accident(self.accident_xy[0], self.accident_xy[1])

        self.total_emergencies += 1

        cprint(RED, "EMERGENCY",
               f"{'='*55}")
        cprint(RED, "EMERGENCY",
               f"  Ambulance {vid} dispatched!")
        cprint(RED, "EMERGENCY",
               f"  Route to accident : {amb_len/1000:.2f} km  ({len(amb_path)} edges)")
        cprint(CYAN, "DIJKSTRA", "  Hospital mapping will start at accident point.")
        cprint(RED, "EMERGENCY",
               f"{'='*55}")

    # ──────────────────────────────────────────────────────────────────────
    # EMERGENCY STEP (called every sim tick when active)
    # ──────────────────────────────────────────────────────────────────────
    def emergency_step(self, sim_t=0.0):
        if not self.emergency_active:
            return

        vid = self.assigned_veh
        alive = set(traci.vehicle.getIDList())

        if vid not in alive:
            cprint(YELLOW, "EMERGENCY", f"{vid} disappeared — resetting.")
            self._reset_emergency()
            return

        # Update TL corridor ahead
        try:
            route = traci.vehicle.getRoute(vid)
            if route:
                idx = traci.vehicle.getRouteIndex(vid)
                active_route = route[idx:] if idx is not None and idx >= 0 else route
                if not active_route:
                    active_route = route
                # Keep all path signals on corridor green while mission is active.
                self._activate_tl_corridor(active_route)
                # Keep active ambulance route path visible in GUI.
                if self.use_gui and (self._last_path_draw_t < 0.0 or (sim_t - self._last_path_draw_t) >= PATH_REDRAW_INTERVAL_S):
                    self._draw_route_path(active_route)
                    self._last_path_draw_t = sim_t
        except traci.TraCIException:
            pass

        # Control corridor traffic (same-direction only)
        self._control_corridor_traffic(vid)

        # Keep TO_ACCIDENT route on shortest path (periodic reroute to accident edge).
        if self.mission_phase == "TO_ACCIDENT" and self.accident_edge:
            if self._last_accident_reroute_t < 0.0 or (sim_t - self._last_accident_reroute_t) >= ACCIDENT_REROUTE_INTERVAL_S:
                try:
                    traci.vehicle.changeTarget(vid, self.accident_edge)
                except traci.TraCIException:
                    pass
                self._last_accident_reroute_t = sim_t

        # Keep ambulance in center lane if multi-lane
        try:
            eid = traci.vehicle.getRoadID(vid)
            if eid and not eid.startswith(":"):
                nl = traci.edge.getLaneNumber(eid)
                if nl >= 3:
                    traci.vehicle.changeLane(vid, nl // 2, LANE_CHANGE_DUR_S)
        except traci.TraCIException:
            pass

        # Arrival detection
        try:
            pos = traci.vehicle.getPosition(vid)

            if self.mission_phase == "TO_ACCIDENT" and self.accident_xy:
                if self._dist(pos, self.accident_xy) <= 40.0:
                    elapsed = sim_t - self.mission_start_t

                    # Map all hospitals from accident point and choose shortest Dijkstra route.
                    hospital, hosp_path, hosp_len = self._choose_hospital(self.accident_edge)
                    self.target_hospital = hospital
                    self.target_hospital_xy = hospital["xy"] if hospital else None
                    self.hospital_path = list(hosp_path) if hosp_path else []

                    self.accident_wait_until = sim_t + random.uniform(ACCIDENT_WAIT_MIN_S, ACCIDENT_WAIT_MAX_S)
                    self.mission_phase = "AT_ACCIDENT_WAIT"
                    cprint(GREEN, "DESTINATION",
                           f"Destination reached: accident point by {vid} in {elapsed:.1f}s")

                    if hospital:
                        cprint(RED, "EMERGENCY",
                               f"  Target hospital   : {hospital['name']}  ({hosp_len/1000:.2f} km away)")
                        for idx, (hname, hlen) in enumerate(self.last_hospital_rankings[:5], start=1):
                            cprint(CYAN, "DIJKSTRA",
                                   f"  Candidate #{idx}: {hname}  ({hlen/1000:.2f} km)")
                    else:
                        cprint(YELLOW, "EMERGENCY", "No reachable hospital from accident point.")

                    cprint(YELLOW, "EMERGENCY",
                           f"{vid} holding at accident scene for {self.accident_wait_until - sim_t:.1f}s")

            if self.mission_phase == "AT_ACCIDENT_WAIT":
                traci.vehicle.setSpeed(vid, 0.0)
                if sim_t >= self.accident_wait_until:
                    traci.vehicle.setSpeed(vid, -1)
                    if self.target_hospital is None:
                        self._complete_mission(vid)
                        return

                    # Route from current position to the selected nearest hospital.
                    # changeTarget avoids "current edge not found in new route" failures.
                    try:
                        traci.vehicle.changeTarget(vid, self.target_hospital["edge"])
                        if self.use_gui:
                            try:
                                new_route = traci.vehicle.getRoute(vid)
                                if new_route:
                                    self._draw_route_path(new_route)
                                    self._last_path_draw_t = sim_t
                            except traci.TraCIException:
                                pass
                    except traci.TraCIException:
                        # Fallback: explicit route calculation from current edge.
                        cur_edge = traci.vehicle.getRoadID(vid)
                        if not cur_edge or cur_edge.startswith(":"):
                            cur_edge = self.accident_edge
                        hosp_path = self._find_path(cur_edge, self.target_hospital["edge"])
                        if hosp_path and len(hosp_path) >= 1:
                            traci.vehicle.setRoute(vid, hosp_path)
                            if self.use_gui:
                                self._draw_route_path(hosp_path)
                                self._last_path_draw_t = sim_t
                        else:
                            cprint(YELLOW, "EMERGENCY",
                                   f"No valid route to hospital {self.target_hospital['name']}. Ending mission.")
                            self._complete_mission(vid)
                            return

                    self.mission_phase = "TO_HOSPITAL"
                    cprint(CYAN, "EMERGENCY",
                           f"{vid} leaving accident scene, heading to {self.target_hospital['name']}")

            if self.mission_phase == "TO_HOSPITAL" and self.target_hospital_xy:
                if self._dist(pos, self.target_hospital_xy) <= HOSPITAL_REACH_RADIUS_M:
                    self.mission_phase = "AT_HOSPITAL_WAIT"
                    self.hospital_wait_until = sim_t + HOSPITAL_DWELL_S
                    traci.vehicle.setSpeed(vid, 0.0)

                    elapsed = sim_t - self.mission_start_t
                    self.response_times.append(elapsed)
                    self.total_responses += 1

                    cprint(GREEN, "DESTINATION",
                           f"Destination reached: {self.target_hospital['name']}")
                    cprint(GREEN, "ARRIVED",
                           f"{vid} delivered patient to {self.target_hospital['name']}!")
                    cprint(GREEN, "STATS",
                           f"Response #{self.total_responses} completed in {elapsed:.1f}s | "
                           f"Avg: {sum(self.response_times)/len(self.response_times):.1f}s")
                    cprint(GREEN, "SUCCESS", "████████████████████████████████████")
                    cprint(GREEN, "SUCCESS", "██   MISSION SUCCESSFULLY COMPLETED  ██")
                    cprint(GREEN, "SUCCESS", "████████████████████████████████████")
                    self._draw_success_message(self.target_hospital_xy[0], self.target_hospital_xy[1])

            if self.mission_phase == "AT_HOSPITAL_WAIT":
                traci.vehicle.setSpeed(vid, 0.0)
                if sim_t >= self.hospital_wait_until:
                    traci.vehicle.setSpeed(vid, -1)
                    self._complete_mission(vid)
        except traci.TraCIException:
            self._reset_emergency()

    def _complete_mission(self, vid):
        self.ambulances[vid]["status"] = "PATROL"
        self._assign_patrol(vid)
        self._reset_emergency()

    def _reset_emergency(self):
        self.emergency_active    = False
        self.assigned_veh        = None
        self.mission_phase       = None
        self.accident_edge       = None
        self.accident_xy         = None
        self.target_hospital     = None
        self.target_hospital_xy  = None
        self.hospital_path       = []
        self.last_hospital_rankings = []
        self.accident_wait_until = 0.0
        self.hospital_wait_until = 0.0
        self._last_path_draw_t   = -1.0
        self._last_accident_reroute_t = -1.0

        self._restore_all_tls()
        self._release_all_traffic()
        self._clear_visuals()

        if self.use_gui:
            self._set_gui_delay_safe(DEFAULT_GUI_DELAY_MS)

        cprint(CYAN, "SYSTEM", "Emergency cleared — ambulances resuming patrol.")

    # ──────────────────────────────────────────────────────────────────────
    # STATUS TICKER
    # ──────────────────────────────────────────────────────────────────────
    def print_status(self, sim_t):
        alive = set(traci.vehicle.getIDList())
        active_ambs = sum(1 for v in self.ambulances if v in alive)
        mode = f"{RED}ACTIVE{RESET}" if self.emergency_active else f"{GREEN}PATROL{RESET}"
        phase = f" | Phase: {YELLOW}{self.mission_phase}{RESET}" if self.emergency_active else ""
        corr = f" | Corridor TLs: {len(self.tl_green_active)}" if self.emergency_active else ""
        yield_c = f" | Yielding: {len(self.controlled_vehicles)}" if self.emergency_active else ""
        total_v = len([v for v in alive if not v.startswith("AMB")])
        cprint(BLUE, "STATUS",
               f"t={sim_t:7.1f}s | Ambs={active_ambs} | Traffic={total_v} | "
               f"Mode={mode}{phase}{corr}{yield_c} | "
               f"Responses={self.total_responses}/{self.total_emergencies}")


# ═══════════════════════════════════════════════════════════════════════════
#   KEYBOARD
# ═══════════════════════════════════════════════════════════════════════════
def _check_key():
    try:
        import msvcrt
        if msvcrt.kbhit():
            ch = msvcrt.getch()
            return ch.decode(errors="ignore").upper() if ch else None
    except Exception:
        pass
    return None


# ═══════════════════════════════════════════════════════════════════════════
#   BANNER
# ═══════════════════════════════════════════════════════════════════════════
def _print_banner():
    print()
    print(f"{CYAN}{BOLD}{'═'*62}{RESET}")
    print(f"{CYAN}{BOLD}  PROJECT RAKSHAK v5 — Smart Ambulance Green Corridor{RESET}")
    print(f"{CYAN}{BOLD}  City: Solapur, Maharashtra, India{RESET}")
    print(f"{CYAN}{'─'*62}{RESET}")
    print(f"  {GREEN}E{RESET} = Trigger Emergency Dispatch")
    print(f"  {RED}Q{RESET} = Quit Simulation")
    print(f"{CYAN}{'─'*62}{RESET}")
    print(f"  Network: 8 real TL junctions | Dijkstra routing")
    print(f"  Hospitals: {len(HOSPITAL_CHOICES)} choices | Opposite-lane traffic untouched")
    print(f"{CYAN}{'═'*62}{RESET}")
    print()


# ═══════════════════════════════════════════════════════════════════════════
#   MAIN RUN
# ═══════════════════════════════════════════════════════════════════════════
def run(nogui=False, auto_emergency_sec=None, end_sec=43200):
    _print_banner()

    net = sumolib.net.readNet(os.path.join(WORKSPACE, "osm.net.xml.gz"))
    ctrl = EmergencyController(net, use_gui=not nogui)

    sumo_bin = sumolib.checkBinary("sumo" if nogui else "sumo-gui")

    cmd = [
        sumo_bin,
        "-c", CONFIG,
        "--step-length", str(SIM_STEP),
        "--begin", "0",
        "--end", str(end_sec),
        "--collision.action", "warn",
        "--ignore-route-errors", "true",
        "--no-warnings", "true",
    ]

    traci.start(cmd)

    if not nogui:
        try:
            traci.gui.setZoom(VIEW_ID, 1200)
            traci.gui.setOffset(VIEW_ID, AREA_CENTER[0], AREA_CENTER[1])
        except traci.TraCIException:
            pass

    ctrl.init_hospitals()
    ctrl.spawn_ambulances()

    cprint(CYAN, "SYSTEM", "Simulation running. Press E to trigger emergency.")

    step = 0
    auto_done = False
    status_interval = int(10.0 / SIM_STEP)

    while traci.simulation.getMinExpectedNumber() > 0:
        traci.simulationStep()
        step += 1
        sim_t = step * SIM_STEP

        if sim_t >= end_sec:
            break

        key = _check_key()
        if key == "E":
            ctrl.trigger_emergency(sim_t)
        elif key == "Q":
            cprint(YELLOW, "USER", "Quit requested.")
            break

        if auto_emergency_sec and not auto_done and sim_t >= auto_emergency_sec:
            ctrl.trigger_emergency(sim_t)
            auto_done = True

        ctrl.patrol_step()
        ctrl.emergency_step(sim_t)

        if step % status_interval == 0:
            ctrl.print_status(sim_t)

    traci.close(False)

    print()
    print(f"{CYAN}{'═'*55}{RESET}")
    print(f"{CYAN}{BOLD}  RAKSHAK SESSION COMPLETE{RESET}")
    print(f"  Total emergencies  : {ctrl.total_emergencies}")
    print(f"  Successful responses: {ctrl.total_responses}")
    if ctrl.response_times:
        print(f"  Avg response time  : {sum(ctrl.response_times)/len(ctrl.response_times):.1f}s")
    print(f"{CYAN}{'═'*55}{RESET}")


# ═══════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Project Rakshak v5 — Smart Ambulance Green Corridor")
    parser.add_argument("--nogui",          action="store_true",
                        help="Headless mode (no GUI)")
    parser.add_argument("--auto-emergency", type=float, default=None,
                        help="Auto-trigger emergency at this simulation time (seconds)")
    parser.add_argument("--end",            type=float, default=43200.0,
                        help="Simulation end time in seconds (default 43200 = 12h)")
    args = parser.parse_args()
    run(nogui=args.nogui, auto_emergency_sec=args.auto_emergency, end_sec=args.end)
