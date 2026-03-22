#!/usr/bin/env python3
"""
PROJECT RAKSHAK - CONTINUOUS ENHANCED SIMULATION

What this script does:
- Keeps simulation running for a long duration
- Continuously generates random ambulance missions
- Each ambulance visits 2 spots: accident, then hospital
- Uses shortest path based on network topology (ignores live traffic)
- Sets traffic signals to green on ambulance route corridors
- Adds random traffic on ambulance route to stress-test yielding
- Moves camera to follow active ambulance
"""

import os
import sys
import random
from datetime import datetime


if "SUMO_HOME" not in os.environ:
    for c in [
        r"D:\tools",
        r"C:\Program Files (x86)\Eclipse\Sumo",
        r"C:\Program Files\Eclipse\Sumo",
        r"C:\Sumo",
    ]:
        if os.path.exists(os.path.join(c, "tools")):
            os.environ["SUMO_HOME"] = c
            break

if "SUMO_HOME" in os.environ:
    sys.path.insert(0, os.path.join(os.environ["SUMO_HOME"], "tools"))

try:
    import traci
    import sumolib
except ImportError:
    print("[ERROR] Cannot import traci/sumolib. Install SUMO and set SUMO_HOME.")
    sys.exit(1)


# -----------------------------------------------------------------------------
# CONFIG
# -----------------------------------------------------------------------------

WORKSPACE = r"D:\tools\2026-03-18-22-53-42"
CONFIG = os.path.join(WORKSPACE, "rakshak.sumocfg")
NET_FILE = os.path.join(WORKSPACE, "osm.net.xml.gz")
LOG_FILE = os.path.join(WORKSPACE, "simulation_enhanced.log")

SIM_STEP = 0.5
SIM_END = 86400  # run for 24h simulation time unless user closes GUI

AMB_SPAWN_INTERVAL_SEC = 120.0
RANDOM_TRAFFIC_INTERVAL_STEPS = 8   # every 4 sec (8 * 0.5)
RANDOM_TRAFFIC_BURST = 3            # spawn this many traffic vehicles per burst

YIELD_M = 30.0
SLOW_M = 80.0

CAMERA_VIEW_ID = "View #0"
CAMERA_ZOOM = 1400.0

HOSPITALS = {
    "HOSPITAL_1": (3727.73, 1301.58, "Hospital Main"),
    "HOSPITAL_2": (3359.47, 2028.34, "Solapur District Hospital"),
    "HOSPITAL_3": (3237.14, 2068.09, "Devini Eye Hospital"),
    "HOSPITAL_4": (3338.49, 1922.46, "General Hospital"),
}

ACCIDENT_ZONES = [
    (3922.30, 2326.56, "Main Intersection"),
    (3500.00, 2100.00, "Central Market"),
    (3300.00, 1900.00, "Residential Zone"),
    (3800.00, 1500.00, "Industrial Area"),
    (3200.00, 2400.00, "Downtown"),
]

TLS_CONFIG = {
    "672520193": {
        "normal_state": "GGggGGggGGggGGgg",
        "corridor_state": "GGGGGGGGGGGGGGGG",
        "block_state": "rrrrrrrrrrrrrrrr",
    },
    "3760364148": {
        "normal_state": "GGG",
        "corridor_state": "GGG",
        "block_state": "rrr",
    },
}


# -----------------------------------------------------------------------------
# LOGGING
# -----------------------------------------------------------------------------

class Logger:
    def __init__(self, filepath):
        self.filepath = filepath
        self.log_entries = []

    def write(self, level, message):
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        line = f"{ts} [{level}] {message}"
        print(line)
        self.log_entries.append(line)

    def save(self):
        with open(self.filepath, "w", encoding="utf-8") as f:
            f.write("\n".join(self.log_entries))


logger = Logger(LOG_FILE)


# -----------------------------------------------------------------------------
# HELPERS
# -----------------------------------------------------------------------------

def dist_xy(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


def get_gui_binary():
    try:
        return sumolib.checkBinary("sumo-gui")
    except Exception:
        if "SUMO_HOME" in os.environ:
            candidate = os.path.join(os.environ["SUMO_HOME"], "bin", "sumo-gui.exe")
            if os.path.exists(candidate):
                return candidate
        return "sumo-gui"


def edge_for_xy(x, y):
    """Map an XY map coordinate to a road edge in current simulation."""
    try:
        edge_id, _, _ = traci.simulation.convertRoad(x, y)
        if edge_id and not edge_id.startswith(":"):
            return edge_id
    except traci.TraCIException:
        pass
    return None


def shortest_path_static_edges(net, from_edge_id, to_edge_id):
    """Static shortest path (ignores live traffic)."""
    try:
        from_edge = net.getEdge(from_edge_id)
        to_edge = net.getEdge(to_edge_id)
        path, _ = net.getShortestPath(from_edge, to_edge, vClass="emergency")
        if path and len(path) > 1:
            return [e.getID() for e in path]
    except Exception:
        pass

    # Fallback if static graph path fails
    try:
        rt = traci.simulation.findRoute(from_edge_id, to_edge_id, vType="rakshak_ambulance")
        if rt and rt.edges and len(rt.edges) > 1:
            return list(rt.edges)
    except traci.TraCIException:
        pass
    return None


def route_to_polyline(route_edges):
    """Build a drawable polyline from route edges (for GUI path highlight)."""
    points = []
    for eid in route_edges:
        try:
            lanes = traci.edge.getLaneNumber(eid)
            if lanes <= 0:
                continue
            lane_id = f"{eid}_0"
            shape = traci.lane.getShape(lane_id)
            if not shape:
                continue
            for p in shape:
                if not points or points[-1] != p:
                    points.append(p)
        except traci.TraCIException:
            continue
    return points


def draw_mission_paths(mission_id, route_to_accident, route_to_hospital):
    """Draw blue/red path overlays in SUMO GUI for each mission."""
    acc_poly_id = f"PATH_ACC_{mission_id}"
    hos_poly_id = f"PATH_HOS_{mission_id}"

    try:
        acc_shape = route_to_polyline(route_to_accident)
        if len(acc_shape) >= 2:
            traci.polygon.add(
                acc_poly_id,
                acc_shape,
                color=(0, 120, 255, 220),
                fill=False,
                layer=20,
                lineWidth=6.0,
            )
    except traci.TraCIException:
        pass

    try:
        hos_shape = route_to_polyline(route_to_hospital)
        if len(hos_shape) >= 2:
            traci.polygon.add(
                hos_poly_id,
                hos_shape,
                color=(255, 60, 60, 220),
                fill=False,
                layer=21,
                lineWidth=6.0,
            )
    except traci.TraCIException:
        pass

    return acc_poly_id, hos_poly_id


def remove_mission_paths(poly_ids):
    for pid in poly_ids:
        if not pid:
            continue
        try:
            traci.polygon.remove(pid)
        except traci.TraCIException:
            pass


def choose_random_driveable_edge(net):
    edges = net.getEdges()
    for _ in range(100):
        e = random.choice(edges)
        eid = e.getID()
        if eid.startswith(":"):
            continue
        if e.allows("emergency"):
            return eid
    return None


def tls_for_route_segment(route_edges):
    targets = set(route_edges)
    matched_tls = set()
    for tl_id in TLS_CONFIG.keys():
        try:
            lanes = traci.trafficlight.getControlledLanes(tl_id)
            for lane in lanes:
                edge = lane.split("_")[0]
                if edge in targets:
                    matched_tls.add(tl_id)
                    break
        except traci.TraCIException:
            pass
    return matched_tls


def add_mission_pois(mission_id, accident_xy, hospital_xy, hospital_name):
    acc_poi = f"ACC_{mission_id}"
    hos_poi = f"HOS_{mission_id}"
    try:
        traci.poi.add(
            acc_poi,
            float(accident_xy[0]),
            float(accident_xy[1]),
            (255, 0, 0, 255),
            "accident",
            20,
            "",
            24,
            24,
            0,
            "",
        )
        traci.poi.setParameter(acc_poi, "name", "ACCIDENT")
    except traci.TraCIException:
        pass

    try:
        traci.poi.add(
            hos_poi,
            float(hospital_xy[0]),
            float(hospital_xy[1]),
            (255, 0, 128, 255),
            "hospital",
            20,
            "",
            26,
            26,
            0,
            "",
        )
        traci.poi.setParameter(hos_poi, "name", f"[+] {hospital_name}")
    except traci.TraCIException:
        pass


def spawn_random_traffic_on_path(mission, step, traffic_type_id):
    if step % RANDOM_TRAFFIC_INTERVAL_STEPS != 0:
        return
    vid = mission["veh_id"]
    if vid not in traci.vehicle.getIDList():
        return

    try:
        route = traci.vehicle.getRoute(vid)
        idx = traci.vehicle.getRouteIndex(vid)
        if idx < 0:
            return
        if idx + 2 >= len(route):
            return

        # Build candidate two-edge segments ahead of the ambulance and
        # inject a burst of background traffic into random segments.
        candidates = []
        end_i = min(idx + 8, len(route) - 1)
        for i in range(idx + 1, end_i):
            e1 = route[i]
            e2 = route[i + 1]
            if e1.startswith(":") or e2.startswith(":"):
                continue
            candidates.append((e1, e2))

        if not candidates:
            return

        burst = min(RANDOM_TRAFFIC_BURST, len(candidates))
        for _ in range(burst):
            from_edge, to_edge = random.choice(candidates)
            rid = f"TRAF_R_{step}_{random.randint(1000, 9999)}"
            traci.route.add(rid, [from_edge, to_edge])
            tid = f"TRAF_{step}_{random.randint(1000, 9999)}"
            traci.vehicle.add(
                tid,
                rid,
                typeID=traffic_type_id,
                depart="now",
                departLane="best",
                departSpeed="max",
            )
    except traci.TraCIException:
        return


# -----------------------------------------------------------------------------
# MAIN
# -----------------------------------------------------------------------------

def run():
    print("\n" + "=" * 78)
    print(" PROJECT RAKSHAK - CONTINUOUS RANDOM AMBULANCE SCENARIOS")
    print(" Camera follow + shortest path (traffic-independent) + green corridor")
    print("=" * 78 + "\n")

    net = sumolib.net.readNet(NET_FILE)
    sumo_bin = get_gui_binary()

    cmd = [
        sumo_bin,
        "-c",
        CONFIG,
        "--step-length",
        str(SIM_STEP),
        "--begin",
        "0",
        "--end",
        str(SIM_END),
        "--collision.action",
        "warn",
        "--ignore-route-errors",
        "true",
    ]

    logger.write("INFO", "Starting SUMO GUI...")
    traci.start(cmd)

    try:
        traci.gui.setZoom(CAMERA_VIEW_ID, CAMERA_ZOOM)
    except traci.TraCIException:
        pass

    tls_state = {tid: "normal" for tid in TLS_CONFIG.keys()}
    missions = {}
    next_spawn_step = 1
    mission_counter = 0
    focused_veh = None

    known_types = traci.vehicletype.getIDList()
    fallback_traffic_type = "passenger" if "passenger" in known_types else known_types[0]

    step = 0

    while True:
        try:
            traci.simulationStep()
        except traci.TraCIException:
            logger.write("INFO", "Simulation stopped (SUMO closed).")
            break

        step += 1
        sim_t = step * SIM_STEP

        # Spawn new random mission continuously
        if step >= next_spawn_step:
            mission_counter += 1
            mission_id = f"M{mission_counter:04d}"
            veh_id = f"AMB_GEN_{mission_counter:04d}"

            # random accident and hospital
            ax0, ay0, aname = random.choice(ACCIDENT_ZONES)
            acc_xy = (ax0 + random.uniform(-60, 60), ay0 + random.uniform(-60, 60))
            hospital_key = random.choice(list(HOSPITALS.keys()))
            hx, hy, hname = HOSPITALS[hospital_key]
            hos_xy = (hx, hy)

            accident_edge = edge_for_xy(acc_xy[0], acc_xy[1])
            hospital_edge = edge_for_xy(hos_xy[0], hos_xy[1])

            route_to_accident = None
            route_to_hospital = None
            start_edge = None
            if accident_edge and hospital_edge:
                route_to_hospital = shortest_path_static_edges(net, accident_edge, hospital_edge)
                # Retry start edge selection to improve mission creation success
                for _ in range(10):
                    start_edge = choose_random_driveable_edge(net)
                    if not start_edge:
                        continue
                    route_to_accident = shortest_path_static_edges(net, start_edge, accident_edge)
                    if route_to_accident and route_to_hospital:
                        break

            if route_to_accident and route_to_hospital:
                rid = f"R_{mission_id}_A"
                try:
                    traci.route.add(rid, route_to_accident)
                    traci.vehicle.add(
                        veh_id,
                        rid,
                        typeID="rakshak_ambulance",
                        depart="now",
                        departLane="best",
                        departSpeed="max",
                    )
                    traci.vehicle.setColor(
                        veh_id,
                        (255, 255, 255, 255) if mission_counter % 2 else (255, 0, 0, 255),
                    )
                    traci.vehicle.setParameter(veh_id, "has.bluelight.device", "true")

                    path_poly_ids = draw_mission_paths(
                        mission_id,
                        route_to_accident,
                        route_to_hospital,
                    )

                    add_mission_pois(mission_id, acc_xy, hos_xy, hname)

                    missions[mission_id] = {
                        "veh_id": veh_id,
                        "phase": "TO_ACCIDENT",
                        "accident_xy": acc_xy,
                        "hospital_xy": hos_xy,
                        "accident_name": aname,
                        "hospital_name": hname,
                        "route_to_hospital": route_to_hospital,
                        "hospital_edge": hospital_edge,
                        "path_poly_ids": path_poly_ids,
                        "completed": False,
                    }

                    logger.write(
                        "MISSION",
                        f"{mission_id} spawned | {veh_id} | accident={aname} | hospital={hname}",
                    )
                    logger.write(
                        "ROUTE",
                        f"{mission_id} shortest path lengths: to_accident={len(route_to_accident)} edges, to_hospital={len(route_to_hospital)} edges",
                    )
                    if focused_veh is None:
                        focused_veh = veh_id
                except traci.TraCIException as ex:
                    logger.write("WARN", f"Mission spawn failed for {mission_id}: {ex}")
            else:
                logger.write("WARN", f"Mission {mission_id} skipped (route build failed)")

            next_spawn_step = step + int(AMB_SPAWN_INTERVAL_SEC / SIM_STEP)

        # Camera follows current ambulance
        if focused_veh and focused_veh in traci.vehicle.getIDList():
            try:
                traci.gui.trackVehicle(CAMERA_VIEW_ID, focused_veh)
            except traci.TraCIException:
                pass
        else:
            focused_veh = None
            for m in missions.values():
                v = m["veh_id"]
                if v in traci.vehicle.getIDList() and not m["completed"]:
                    focused_veh = v
                    break

        # Phase transitions and corridor control targets
        corridor_tls_required = set()

        for mission_id, mission in missions.items():
            if mission["completed"]:
                continue

            vid = mission["veh_id"]
            if vid not in traci.vehicle.getIDList():
                continue

            try:
                vpos = traci.vehicle.getPosition(vid)
                vroute = traci.vehicle.getRoute(vid)
                ridx = traci.vehicle.getRouteIndex(vid)
                current_edge = traci.vehicle.getRoadID(vid)

                # keep random traffic on the ambulance path
                spawn_random_traffic_on_path(mission, step, fallback_traffic_type)

                # yield behavior for nearby traffic
                for oid in traci.vehicle.getIDList():
                    if oid.startswith("AMB_GEN_"):
                        continue
                    try:
                        opos = traci.vehicle.getPosition(oid)
                        d = dist_xy(vpos, opos)
                        if d < YIELD_M:
                            traci.vehicle.setSpeed(oid, 0.0)
                        elif d < SLOW_M:
                            traci.vehicle.setSpeed(oid, max(0.0, traci.vehicle.getSpeed(oid) * 0.35))
                    except traci.TraCIException:
                        pass

                # select lookahead edges for TLS green corridor
                if ridx >= 0 and vroute:
                    lookahead = vroute[ridx : min(ridx + 8, len(vroute))]
                    corridor_tls_required.update(tls_for_route_segment(lookahead))

                # to accident -> to hospital transition
                if mission["phase"] == "TO_ACCIDENT":
                    if dist_xy(vpos, mission["accident_xy"]) < 45.0:
                        try:
                            traci.vehicle.setRoute(vid, mission["route_to_hospital"])
                            mission["phase"] = "TO_HOSPITAL"
                            logger.write("ACCIDENT", f"{mission_id} reached accident, switching to hospital route")
                        except traci.TraCIException as ex:
                            logger.write("WARN", f"{mission_id} could not switch to hospital route: {ex}")

                # hospital reached
                elif mission["phase"] == "TO_HOSPITAL":
                    if current_edge == mission["hospital_edge"] or dist_xy(vpos, mission["hospital_xy"]) < 45.0:
                        mission["completed"] = True
                        remove_mission_paths(mission.get("path_poly_ids", ()))
                        logger.write("HOSPITAL", f"{mission_id} completed at hospital {mission['hospital_name']}")

            except traci.TraCIException:
                continue

        # Apply TLS states:
        # - corridor tls => green
        # - other configured tls => red when any corridor is active
        # - otherwise => normal
        corridor_active = len(corridor_tls_required) > 0
        for tl_id, cfg in TLS_CONFIG.items():
            if tl_id in corridor_tls_required:
                want = "corridor"
            elif corridor_active:
                want = "block"
            else:
                want = "normal"

            if tls_state[tl_id] == want:
                continue
            try:
                if want == "corridor":
                    traci.trafficlight.setRedYellowGreenState(tl_id, cfg["corridor_state"])
                    logger.write("TLS", f"{tl_id} -> GREEN corridor")
                elif want == "block":
                    traci.trafficlight.setRedYellowGreenState(tl_id, cfg["block_state"])
                    logger.write("TLS", f"{tl_id} -> RED block")
                else:
                    traci.trafficlight.setRedYellowGreenState(tl_id, cfg["normal_state"])
                    logger.write("TLS", f"{tl_id} -> NORMAL")
                tls_state[tl_id] = want
            except traci.TraCIException:
                pass

        # periodic status
        if step % int(30.0 / SIM_STEP) == 0:
            active = 0
            completed = 0
            for m in missions.values():
                if m["completed"]:
                    completed += 1
                elif m["veh_id"] in traci.vehicle.getIDList():
                    active += 1
            logger.write(
                "STATUS",
                f"t={sim_t:.1f}s | active_missions={active} | completed_missions={completed} | total_missions={len(missions)}",
            )

    # close and save log
    try:
        traci.close()
    except Exception:
        pass
    logger.save()
    print(f"\n[INFO] Log saved to {LOG_FILE}\n")


if __name__ == "__main__":
    run()
