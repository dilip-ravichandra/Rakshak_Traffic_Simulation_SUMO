#!/usr/bin/env python3
"""
PROJECT RAKSHAK - TraCI Green Corridor Controller
City: Solapur, Maharashtra

USAGE:
  cd "D:\tools\2026-03-18-22-53-42"
  python rakshak_traCI.py

What it does:
  1. Runs sumo-gui with rakshak.sumocfg
  2. Switches real TL junctions to "emergency" program as ambulance approaches
  3. Restores normal program after ambulance passes
  4. Forces non-ambulance vehicles to yield within 30m
"""

import os, sys

if "SUMO_HOME" not in os.environ:
    for c in [r"D:\tools", r"C:\Program Files (x86)\Eclipse\Sumo",
              r"C:\Program Files\Eclipse\Sumo", r"C:\Sumo"]:
        if os.path.exists(os.path.join(c, "tools")):
            os.environ["SUMO_HOME"] = c
            break

if "SUMO_HOME" in os.environ:
    sys.path.insert(0, os.path.join(os.environ["SUMO_HOME"], "tools"))

try:
    import traci
except ImportError:
    print("[ERROR] Cannot import traci. Install SUMO and set SUMO_HOME.")
    print("  Fallback: just run  sumo-gui -c rakshak.sumocfg")
    sys.exit(1)

CONFIG   = r"D:\tools\2026-03-18-22-53-42\rakshak.sumocfg"
AMB_IDS  = ["AMB_01", "AMB_02"]

# REAL TL junctions in this network (from osm.net.xml.gz)
# 3760364148 (3 links), 672520193 (16 links)
ALL_TLS     = ["672520193", "3760364148"]

# Destination edges for mission phases (used for shortest-path rerouting)
AMB_DEST_EDGE = {
    "AMB_01": "-1064269708#1",  # accident edge
    "AMB_02": "-443182365#1",   # hospital edge
}

# Runtime emergency states by TLS id
EMERGENCY_STATE = {
    "3760364148": "GGG",
    "672520193": "gggggggggggggggg",
}
CORRIDOR_M  = 250.0   # metres ahead to activate green
YIELD_M     = 30.0    # metres to force vehicles to stop
SLOW_M      = 80.0    # metres to slow vehicles

tl_pos_cache = {}

def get_tl_pos(tl_id):
    if tl_id in tl_pos_cache:
        return tl_pos_cache[tl_id]
    try:
        lanes = traci.trafficlight.getControlledLanes(tl_id)
        if lanes:
            shape = traci.lane.getShape(lanes[0])
            if shape:
                tl_pos_cache[tl_id] = shape[-1]
                return shape[-1]
    except:
        pass
    return None

def run():
    cmd = ["sumo-gui", "-c", CONFIG,
           "--device.bluelight.explicit", "AMB_01 AMB_02",
           "--step-length", "0.5",
           "--begin", "0", "--end", "600",
           "--collision.action", "warn",
           "--ignore-route-errors", "true"]

    print("=" * 70)
    print("  PROJECT RAKSHAK - Green Corridor Controller with Shortest Path")
    print(f"  TL junctions monitored: {ALL_TLS}")
    print(f"  Ambulance destination edges: {AMB_DEST_EDGE}")
    print(f"  Hospital POIs defined: 4 (Hospital Main, District, Eye, General)")
    print("=" * 70)
    print()

    traci.start(cmd)
    corridor_active = set()
    yielding = set()
    step = 0
    tracked_gui_vehicle = None
    amb_stats = {aid: {"routes_calc": 0, "pos_updates": 0, "tls_green": {}} for aid in AMB_IDS}
    step_log = []

    while traci.simulation.getMinExpectedNumber() > 0:
        traci.simulationStep()
        step += 1
        t = step * 0.5

        running = [a for a in AMB_IDS if a in traci.vehicle.getIDList()]
        controlled = set()

        for aid in running:
            try:
                ax, ay = traci.vehicle.getPosition(aid)
                spd = traci.vehicle.getSpeed(aid)

                # Track first active ambulance in GUI
                if tracked_gui_vehicle != aid:
                    try:
                        traci.gui.trackVehicle("View #0", aid)
                        tracked_gui_vehicle = aid
                    except Exception:
                        pass

                # Periodic shortest-path rerouting toward mission destination
                if step % 10 == 0 and aid in AMB_DEST_EDGE:
                    try:
                        cur_edge = traci.vehicle.getRoadID(aid)
                        dest_edge = AMB_DEST_EDGE[aid]
                        if cur_edge and not cur_edge.startswith(":") and cur_edge != dest_edge:
                            route = traci.simulation.findRoute(cur_edge, dest_edge, vType="rakshak_ambulance")
                            if route and route.edges and len(route.edges) > 1:
                                traci.vehicle.setRoute(aid, route.edges)
                                amb_stats[aid]["routes_calc"] += 1
                                if step % 120 == 0:  # Log every 60 seconds
                                    print(f"  [t={t:.1f}s] {aid} SHORTEST-PATH: recalc #{amb_stats[aid]['routes_calc']} from {cur_edge[:20]}... to {dest_edge}")
                    except Exception as e:
                        pass

                # TL corridor management
                needed = set()
                for tl_id in ALL_TLS:
                    pos = get_tl_pos(tl_id)
                    if not pos: continue
                    dist = ((ax-pos[0])**2 + (ay-pos[1])**2)**0.5
                    if dist < CORRIDOR_M:
                        if tl_id not in corridor_active:
                            try:
                                traci.trafficlight.setRedYellowGreenState(tl_id, EMERGENCY_STATE[tl_id])
                                corridor_active.add(tl_id)
                                print(f"  [t={t:.1f}s] CORRIDOR GREEN: {tl_id} (dist={dist:.0f}m)")
                            except Exception as e:
                                print(f"  [WARN] TL {tl_id}: {e}")
                        needed.add(tl_id)

                # Restore passed TLs
                for tl_id in list(corridor_active - needed):
                    try:
                        traci.trafficlight.setProgram(tl_id, "0")
                        corridor_active.discard(tl_id)
                        print(f"  [t={t:.1f}s] VAC RESTORE:    {tl_id}")
                    except: pass

                # Vehicle yielding
                for vid in traci.vehicle.getIDList():
                    if vid.startswith("AMB"): continue
                    try:
                        vx, vy = traci.vehicle.getPosition(vid)
                        d = ((ax-vx)**2 + (ay-vy)**2)**0.5
                        if   d < YIELD_M: traci.vehicle.setSpeed(vid, 0.0);  controlled.add(vid)
                        elif d < SLOW_M:  traci.vehicle.setSpeed(vid, max(0.0, traci.vehicle.getSpeed(vid)*0.35)); controlled.add(vid)
                    except: pass

                if step % 60 == 0:
                    print(f"  [t={t:.1f}s] {aid}: {spd*3.6:.1f}km/h  corridor={len(corridor_active)} tls  yielding={len(controlled)} vehicles")

            except traci.TraCIException: pass

        # Restore vehicle speeds
        for vid in (yielding - controlled):
            try: traci.vehicle.setSpeed(vid, -1)
            except: pass
        yielding = controlled

        if not running:
            for vid in yielding:
                try: traci.vehicle.setSpeed(vid, -1)
                except: pass
            yielding.clear()
            for tl_id in list(corridor_active):
                try: traci.trafficlight.setProgram(tl_id, "0")
                except: pass
            corridor_active.clear()

    traci.close()
    
    print()
    print("=" * 70)
    print("  SIMULATION COMPLETE - Summary Report")
    print("=" * 70)
    for aid in AMB_IDS:
        print(f"\n{aid}:")
        print(f"  - Shortest-path recalculations: {amb_stats[aid]['routes_calc']}")
        print(f"  - Destination edge: {AMB_DEST_EDGE[aid]}")
    print(f"\nTotal simulation time: {step * 0.5:.1f}s ({int(step * 0.5 / 60)} min)")
    print("\nHospital POIs (marked in map):")
    print("  HOSPITAL_1 (Hospital Main):          x=3727.73  y=1301.58  [magenta]")
    print("  HOSPITAL_2 (District Hospital):      x=3359.47  y=2028.34  [magenta]")
    print("  HOSPITAL_3 (Eye Hospital):           x=3237.14  y=2068.09  [magenta]")
    print("  HOSPITAL_4 (General Hospital):       x=3338.49  y=1922.46  [magenta]")
    print("\nAmbulance Route:")
    print("  AMB_01: Depot -> Accident Scene -> Picked up patient")
    print("  AMB_02: Accident -> Hospital     -> Final destination")
    print("=" * 70)
    print(f"\nComplete. {step} steps ({step*0.5:.0f}s simulated)")

if __name__ == "__main__":
    run()
