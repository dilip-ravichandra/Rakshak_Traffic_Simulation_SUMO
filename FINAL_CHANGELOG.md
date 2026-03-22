# RAKSHAK v5 — FINAL CHANGELOG

## Version 5.0 (Final Production Release)

### CRITICAL FIXES

#### 1. Traffic Light Corridor — Programme Switch (not raw state)
**Before:** `traci.trafficlight.setRedYellowGreenState(tl_id, "G"*n)` — raw state string
- Risk: wrong string length causes SUMO TraCIException
- Restore was fragile: saved raw state may have changed by the time of restore

**After:** `traci.trafficlight.setProgram(tl_id, "emergency")` — programme switch
- 8 `<tlLogic programID="emergency">` entries added to `emergency_part.add.xml`
- Exact state lengths verified from `osm.net.xml.gz` and matched:
  - `11277132081` → 9 chars
  - `1474299153`  → 16 chars
  - `3345763619`  → 16 chars
  - `3760364148`  → 3 chars
  - `4373919700`  → 10 chars
  - `4376877470`  → 16 chars
  - `4408064911`  → 17 chars
  - `672520193`   → 16 chars
- Restore: `traci.trafficlight.setProgram(tl_id, prev_program)` — exact programme restore

#### 2. Opposite-Lane Guard (MANDATORY requirement)
**Before:** Direction check was done but could miss edge cases at intersections

**After:** Hard `_opposite_direction()` check at the TOP of the control loop
```python
if self._opposite_direction(amb_ang, other_ang):
    continue  # NEVER touch opposite-lane traffic
```
- Uses `angle_diff >= (180 - SAME_DIR_MAX_DEG)` = 108° threshold
- Oncoming vehicles are never slowed, stopped, or lane-changed

#### 3. No Unknown-Vehicle Command Spam
**Before:** Vehicle set could become stale between steps

**After:** All TraCI vehicle commands wrapped in existence checks:
- `controlled_vehicles` set is reconciled against live `traci.vehicle.getIDList()` every step
- Stale vehicles silently removed from tracking set
- No repeated error spam for disappeared vehicles

#### 4. Ambulance Respawn on Disappearance
**Before:** If ambulance left simulation, it was never replaced

**After:** `patrol_step()` detects missing ambulances and calls `_respawn_ambulance(vid)`

#### 5. Dijkstra Routing — Dual-fallback
**Before:** Single routing attempt, could silently fail

**After:** 
1. `sumolib.net.getShortestPath()` (full graph Dijkstra)  
2. `traci.simulation.findRoute()` (server-side SUMO router)
Both tried in sequence; failure logged clearly.

### ENHANCEMENTS

#### Visual: Dark Command-Center Theme
- `rakshak.view.xml`: Dark background (#161A22), visible road colours, emergency yellow for ambulance
- Cyan route polyline drawn on map when emergency active
- Red POI at accident scene
- Pink POIs at all 8 hospitals

#### Console: Rich ANSI Colour Output
- Timestamped `[HH:MM:SS]` prefix on every log line
- Colour-coded by category: RED=emergency, GREEN=arrival, CYAN=system, YELLOW=warning
- Session summary table at end (total emergencies, responses, avg response time)

#### Hospital Selection
- 8 hospital choices from real Solapur OSM data
- Nearest selected via full Dijkstra path length comparison
- Hospital name printed on dispatch

#### End-time = 43200s (12 hours)
- Simulation never auto-ends too early
- `--end` argument allows override

### FILES CHANGED
| File | Change |
|------|--------|
| `emergency_button_control.py` | Full rewrite — all fixes + enhancements |
| `emergency_part.add.xml` | Added 8 emergency TL programIDs with exact state lengths |
| `emergency_part.sumocfg` | Corrected end time, uses .rou.xml files |
| `rakshak.view.xml` | Dark command-center theme |
| `run_emergency_button.bat` | Added Python/SUMO pre-check, cleaner output |
