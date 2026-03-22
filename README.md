# 🚑 Rakshak Simulation in SUMO

A high-priority emergency response simulation built with **SUMO + TraCI (Python)**.

This project demonstrates a smart ambulance corridor system where:
- emergency dispatch is triggered on demand,
- traffic signals switch to green along the active route,
- blocking vehicles ahead of the ambulance are forced aside (or removed when critical),
- shortest-path routing is used with Dijkstra-based logic,
- ambulance stops at accident and hospital points for realistic dwell behavior.

---

## ✨ Key Features

- **Emergency Trigger Flow**
  - Press `E` to trigger emergency dispatch.
  - Nearest available ambulance is selected.

- **Smart Routing**
  - Shortest route to accident is enforced.
  - At accident point, all hospitals are evaluated using Dijkstra path length.
  - Ambulance selects the nearest reachable hospital by network distance.

- **Green Corridor Control**
  - Traffic lights on the ambulance corridor switch to emergency green.
  - Corridor restoration happens automatically after mission completion.

- **Ambulance Priority Enforcement**
  - Vehicles in front within strict priority zone are pushed aside/stopped.
  - Critical blockers may be removed to ensure ambulance continuity.

- **Mission Lifecycle**
  - Accident dwell time (10s).
  - Hospital dwell time (10s).
  - Success indicators and mission completion feedback.

- **Visual Enhancements**
  - Blue route path visualization.
  - Red patient/human incident markers.
  - Green signal status markers.
  - Big success message at mission completion.

---

## 🧰 Tech Stack

- **SUMO** (traffic simulation)
- **TraCI** (runtime control)
- **Python 3.8+**
- **Windows batch launchers**

---

## 📁 Project Structure

Main files:
- `emergency_button_control.py` — core emergency controller
- `emergency_part.sumocfg` — SUMO config for emergency scenario
- `emergency_part.add.xml` — emergency vehicle/POIs/TL additions
- `rakshak.view.xml` — GUI visualization scheme
- `run_emergency_button.bat` — launcher for emergency scenario
- `run_rakshak.bat` — launcher alias/script

---

## ▶️ Run the Simulation

### GUI mode
```bash
python emergency_button_control.py
```

### Headless quick test
```bash
python emergency_button_control.py --nogui --auto-emergency 20 --end 120
```

### Windows launcher
Double-click:
- `run_emergency_button.bat`

---

## 🎮 Controls

- `E` = Trigger emergency dispatch
- `Q` = Quit simulation

---

## ✅ Expected Emergency Flow

1. Emergency is triggered.
2. Ambulance gets shortest route to accident.
3. Corridor turns green; blockers are cleared.
4. Ambulance reaches accident and stops (10s).
5. Dijkstra ranking evaluates all hospitals.
6. Ambulance takes shortest route to selected hospital.
7. Ambulance reaches hospital, stops (10s), and mission success is displayed.
8. System resets and continues patrol mode.

---

## ⚙️ Requirements

- SUMO installed and available in `PATH`, or `SUMO_HOME` configured.
- Python environment with SUMO tools accessible.

---

## 📌 Notes

- Designed and tuned for Solapur network assets included in this repository.
- Simulation behavior can be adjusted through constants in `emergency_button_control.py`.

---

## 📜 License

Use this project for educational and research purposes unless a separate license is added.
