#!/usr/bin/env python3
"""
PROJECT RAKSHAK - Diagnostic Simulation
Runs headless (no GUI) to capture full data on:
  - Shortest-path recalculations
  - Hospital proximity checks
  - Green corridor activations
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
    sys.exit(1)

CONFIG = r"D:\tools\2026-03-18-22-53-42\rakshak.sumocfg"
AMB_IDS = ["AMB_01", "AMB_02"]

ALL_TLS = ["672520193", "3760364148"]
AMB_DEST_EDGE = {
    "AMB_01": "-1064269708#1",  # accident
    "AMB_02": "-443182365#1",   # hospital
}
EMERGENCY_STATE = {
    "3760364148": "GGG",
    "672520193": "gggggggggggggggg",
}

# Hospital coordinates (from rakshak.add.xml)
HOSPITALS = {
    "HOSPITAL_1": (3727.73, 1301.58, "Hospital Main"),
    "HOSPITAL_2": (3359.47, 2028.34, "Solapur District Hospital"),
    "HOSPITAL_3": (3237.14, 2068.09, "Devini Eye Hospital"),
    "HOSPITAL_4": (3338.49, 1922.46, "General Hospital"),
}
HOSPITAL_PROXIMITY = 150.0  # metres to consider "reached hospital"

CORRIDOR_M = 250.0
YIELD_M = 30.0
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

def dist(x1, y1, x2, y2):
    return ((x1-x2)**2 + (y1-y2)**2)**0.5

def run():
    cmd = ["sumo", "-c", CONFIG,
           "--device.bluelight.explicit", "AMB_01 AMB_02",
           "--step-length", "0.5",
           "--begin", "0", "--end", "600",
           "--collision.action", "warn",
           "--ignore-route-errors", "true",
           "--quit-on-end", "true"]

    print("=" * 80)
    print("  PROJECT RAKSHAK - DIAGNOSTIC SIMULATION (headless)")
    print("  Hospital POIs defined in simulation:")
    for hid, (x, y, name) in HOSPITALS.items():
        print(f"    {hid:12} ({name:30}) x={x:8.2f}  y={y:8.2f}")
    print("\n  Ambulance mission destinations:")
    print(f"    AMB_01: {AMB_DEST_EDGE['AMB_01']} (Accident Scene)")
    print(f"    AMB_02: {AMB_DEST_EDGE['AMB_02']} (Hospital)")
    print("=" * 80)
    print()

    traci.start(cmd)
    
    amb_stats = {
        aid: {
            "routes_calc": 0,
            "corridor_events": [],
            "hospital_proximity": [],
            "final_pos": None,
            "total_distance": 0.0,
            "started": False,
        }
        for aid in AMB_IDS
    }
    
    step = 0
    last_pos = {aid: None for aid in AMB_IDS}

    while traci.simulation.getMinExpectedNumber() > 0:
        traci.simulationStep()
        step += 1
        t = step * 0.5

        running = [a for a in AMB_IDS if a in traci.vehicle.getIDList()]

        for aid in running:
            try:
                amb_stats[aid]["started"] = True
                ax, ay = traci.vehicle.getPosition(aid)
                spd = traci.vehicle.getSpeed(aid)
                
                # Distance tracking
                if last_pos[aid]:
                    dx = ax - last_pos[aid][0]
                    dy = ay - last_pos[aid][1]
                    amb_stats[aid]["total_distance"] += ((dx**2 + dy**2)**0.5)
                last_pos[aid] = (ax, ay)
                amb_stats[aid]["final_pos"] = (ax, ay)

                # Shortest-path rerouting
                if step % 10 == 0 and aid in AMB_DEST_EDGE:
                    try:
                        cur_edge = traci.vehicle.getRoadID(aid)
                        dest_edge = AMB_DEST_EDGE[aid]
                        if cur_edge and not cur_edge.startswith(":") and cur_edge != dest_edge:
                            route = traci.simulation.findRoute(cur_edge, dest_edge, vType="rakshak_ambulance")
                            if route and route.edges and len(route.edges) > 1:
                                old_route_len = len(traci.vehicle.getRoute(aid))
                                traci.vehicle.setRoute(aid, route.edges)
                                amb_stats[aid]["routes_calc"] += 1
                                if step % 20 == 0:
                                    print(f"[t={t:6.1f}s] {aid} SHORTEST-PATH: recalc #{amb_stats[aid]['routes_calc']:2d}  " +
                                          f"from '{cur_edge[:15]}' -> '{dest_edge}' " +
                                          f"(route len: {old_route_len} -> {len(route.edges)} edges)")
                    except Exception as e:
                        pass

                # Green corridor activation
                for tl_id in ALL_TLS:
                    pos = get_tl_pos(tl_id)
                    if not pos:
                        continue
                    d = dist(ax, ay, pos[0], pos[1])
                    if d < CORRIDOR_M:
                        event_exists = any(e[0] == tl_id for e in amb_stats[aid]["corridor_events"])
                        if not event_exists:
                            try:
                                traci.trafficlight.setRedYellowGreenState(tl_id, EMERGENCY_STATE[tl_id])
                                amb_stats[aid]["corridor_events"].append((tl_id, t, d))
                                print(f"[t={t:6.1f}s] {aid} CORRIDOR GREEN ACTIVATED: TLS {tl_id} at distance {d:.1f}m")
                            except Exception as e:
                                pass

                # Hospital proximity check
                for hid, (hx, hy, hname) in HOSPITALS.items():
                    d_hospital = dist(ax, ay, hx, hy)
                    if d_hospital < HOSPITAL_PROXIMITY:
                        event_exists = any(e[0] == hid for e in amb_stats[aid]["hospital_proximity"])
                        if not event_exists:
                            amb_stats[aid]["hospital_proximity"].append((hid, hname, t, d_hospital))
                            print(f"[t={t:6.1f}s] {aid} HOSPITAL PROXIMITY: {hname:30} at {d_hospital:.1f}m")

            except traci.TraCIException:
                pass

    traci.close()
    
    # Final report
    print()
    print("=" * 80)
    print("  SIMULATION COMPLETE - DETAILED RESULTS")
    print("=" * 80)
    
    for aid in AMB_IDS:
        stats = amb_stats[aid]
        print(f"\n{aid}:")
        if not stats["started"]:
            print(f"  [NOT ACTIVE IN THIS SIMULATION]")
            continue
        
        print(f"  Destination edge: {AMB_DEST_EDGE[aid]}")
        print(f"  Shortest-path recalculations: {stats['routes_calc']}")
        print(f"  Total distance traveled: {stats['total_distance']:.1f}m")
        
        if stats["final_pos"]:
            print(f"  Final position: x={stats['final_pos'][0]:.2f}  y={stats['final_pos'][1]:.2f}")
        
        if stats["corridor_events"]:
            print(f"  Green corridor activations: {len(stats['corridor_events'])}")
            for tl_id, t_event, d in stats["corridor_events"]:
                print(f"    - TLS {tl_id} at t={t_event:.1f}s (distance {d:.1f}m)")
        else:
            print(f"  Green corridor activations: 0")
        
        if stats["hospital_proximity"]:
            print(f"  Hospital proximity events: {len(stats['hospital_proximity'])}")
            for hid, hname, t_event, d in stats["hospital_proximity"]:
                print(f"    - {hname:30} at t={t_event:.1f}s (distance {d:.1f}m)")
        else:
            print(f"  Hospital proximity events: 0")
    
    print()
    print("=" * 80)
    print(f"Total simulation time: {step * 0.5:.1f}s ({int(step * 0.5 / 60)}:{int((step*0.5) % 60):02d} min:sec)")
    print("=" * 80)

if __name__ == "__main__":
    run()
