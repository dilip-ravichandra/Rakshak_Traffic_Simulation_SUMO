
============================================================
  PROJECT RAKSHAK - Smart Ambulance Green Corridor
  City: Solapur, Maharashtra
  Folder: D:\tools\2026-03-18-22-53-42
============================================================

HOW TO RUN
----------
  OPTION A (simple):   Double-click run_rakshak.bat
  OPTION B (TraCI):    cd "D:\tools\2026-03-18-22-53-42"
                       python rakshak_traCI.py

WHAT CHANGED FROM ORIGINAL
----------------------------
  1. Uses .rou.xml files (pre-validated routes from build.bat)
     NOT .trips.xml (unvalidated trips)
  2. main.xml included - adds real netedit TL junction 3812874238
  3. rakshak.add.xml adds EMERGENCY programs for the 3 REAL TL junctions:
       672520193  (16-link state, natively in network)
       3760364148 (3-link state,  natively in network)
       3812874238 (9-link state,  added by main.xml)
     State lengths MATCH exactly - no "No initial signal plan" error
  4. AMB_01 and AMB_02 (yellow, emergency class, bluelight device)
  5. 4 Hospital POIs from real OSM poly data

FILES
------
  rakshak.sumocfg          Main config (run this)
  rakshak.add.xml          Emergency TLs, ambulance, POIs
  rakshak.view.xml         View (tracks AMB_01)
  rakshak_traCI.py         Python TraCI controller
  run_rakshak.bat          Launcher
  osm.sumocfg              Original (unchanged, now uses .rou.xml)
  osm.net.xml.gz           Network (2 real TL junctions inside)
  osm.poly.xml.gz          Polygons
  osm_bbox.osm.xml.gz      OSM data
  main.xml                 netedit TL junction 3812874238
  build.bat                Regenerates all .rou.xml files
  osm.bicycle.rou.xml      Validated bicycle routes
  osm.bus.rou.xml          Validated bus routes
  osm.motorcycle.rou.xml   Validated motorcycle routes
  osm.passenger.rou.xml    Validated passenger routes
  osm.rail.rou.xml         Validated rail routes
  osm.truck.rou.xml        Validated truck routes
  osm_pt.rou.xml           Public transport routes
  osm_stops.add.xml        Bus stops
  osm_ptlines.xml          PT lines
  output.add.xml           Edge data output
  edgeData.xml             Edge data
  osm.netccfg              netconvert config
  osm.polycfg              polyconvert config
  run.bat                  Original launcher

ERROR HISTORY (all fixed)
--------------------------
  1. device.bluelight.movespeedleft   not a valid SUMO 1.26 option - REMOVED
  2. No initial signal plan for tls X  tlLogic for non-TL junctions - FIXED
     Now only adds emergency programs for junctions that already have
     TL connections in the network (verified from net.xml)
  3. osm_stops_add.xml wrong name      should be osm_stops.add.xml - FIXED
  4. Absolute paths                    now uses relative paths - FIXED
  5. .trips.xml instead of .rou.xml    now uses pre-validated .rou.xml - FIXED
============================================================
