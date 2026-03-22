# PROJECT RAKSHAK v5 — FINAL RUN GUIDE

## Quick Start

1. Extract this ZIP to: `D:\tools\2026-03-18-22-53-42`
2. Double-click **`run_emergency_button.bat`**
3. SUMO-GUI opens — wait for vehicles to populate the map
4. Press **E** in the console window to trigger an emergency
5. Watch the ambulance dispatch, green corridor, and hospital delivery
6. Press **E** again for another emergency after the first completes
7. Press **Q** to quit

---

## Requirements

| Tool | Version | Notes |
|------|---------|-------|
| Python | 3.8+ | Must be in PATH |
| SUMO | 1.26.0 | Must be in PATH |
| SUMO_HOME | set | Points to SUMO install dir |

### Set SUMO_HOME (if not already set)
```batch
set SUMO_HOME=D:\tools
```
Or add permanently via Windows Environment Variables.

---

## What You See in the Simulation

### Vehicles
| Colour | Type |
|--------|------|
| **Yellow** (bright) | Ambulance — `emergency_button_ambulance` |
| Light grey | Passenger cars |
| Medium grey | Motorcycles / Buses |
| Dark grey | Trucks |

### Map Markers
| Marker | Meaning |
|--------|---------|
| 🔴 Red POI | Active accident scene |
| 🩷 Pink POIs | Hospital destinations (8 choices) |
| 🔵 Blue POI | Ambulance depot / area center |
| Cyan polyline | Active ambulance route |

### Traffic Light Colours
- **Green**: Normal operation
- **All Green** (corridor): Emergency preemption active
- Signals restore to normal **after** ambulance passes

---

## Console Output Guide

```
[HH:MM:SS] [EMERGENCY  ] ====================================================
[HH:MM:SS] [EMERGENCY  ]   Ambulance AMB_02 dispatched!
[HH:MM:SS] [EMERGENCY  ]   Route to accident : 1.23 km  (8 edges)
[HH:MM:SS] [EMERGENCY  ]   Target hospital   : District Hospital  (2.45 km)
[HH:MM:SS] [TL-GREEN   ] Signal 4376877470 → EMERGENCY (was prog=0)
[HH:MM:SS] [CORRIDOR   ] 3 TL(s) on GREEN corridor
[HH:MM:SS] [ARRIVED    ] AMB_02 reached accident in 67.5s. Proceeding to hospital.
[HH:MM:SS] [ARRIVED    ] AMB_02 delivered patient to District Hospital!
[HH:MM:SS] [STATS      ] Response #1 completed in 142.5s | Avg: 142.5s
[HH:MM:SS] [TL-RESTORE ] Signal 4376877470 → NORMAL (prog=0)
[HH:MM:SS] [SYSTEM     ] Emergency cleared — ambulances resuming patrol.
```

---

## Advanced Usage

### Headless (no GUI) for testing
```batch
python emergency_button_control.py --nogui --auto-emergency 15 --end 180
```

### Auto-trigger at specific time
```batch
python emergency_button_control.py --auto-emergency 30 --end 600
```

### Custom simulation length
```batch
python emergency_button_control.py --end 7200
```

---

## Corridor Behaviour

| Scenario | What Happens |
|----------|-------------|
| Vehicle **ahead, same lane, same direction** | Forced to creep (1 m/s), pushed to side lane |
| Vehicle **on corridor road, same direction** | Slowed to 3.5 m/s, guided to side |
| Vehicle **opposite direction** | **Untouched** — oncoming traffic continues normally |
| Vehicle **crossing intersection** | **Untouched** — perpendicular traffic continues |
| Vehicle **off corridor** | **Untouched** — only corridor is managed |

---

## Files in This Package

| File | Purpose |
|------|---------|
| `run_emergency_button.bat` | **Launch this** |
| `emergency_button_control.py` | Main simulation controller |
| `emergency_part.sumocfg` | SUMO configuration |
| `emergency_part.add.xml` | TL programs, hospital POIs, ambulance type |
| `rakshak.view.xml` | Dark command-center GUI theme |
| `osm.net.xml.gz` | Road network (8 real TL junctions) |
| `osm.*.rou.xml` | Pre-validated route files (7 vehicle classes) |
| `osm_stops.add.xml` | Bus stops |
| `osm.poly.xml.gz` | Buildings and polygons |
| `output.add.xml` | Edge data collection |

---
