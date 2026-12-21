---
table: hazard
---
# Hazard log

Severity is the worst credible outcome; status is where the mitigation stands.
Hazards raised as tracker issues are pulled in from there (ids `GH-*`).

| id | title | severity | likelihood | mitigation | status | owner |
|----|-------|----------|------------|------------|--------|-------|
| HAZ-01 | Collision with a pedestrian | high | possible | Speed cap, pedestrian stop zone, shield rule on minimum gap | mitigated | safety-lead |
| HAZ-02 | Robot enters the road at a crossing | high | unlikely | Geofence and a shield rule that forbids road cells | mitigated | safety-lead |
| HAZ-03 | Battery overheating while charging | medium | rare | Charger with thermal cut-out; charging only at the hub | mitigated | hardware-lead |
| HAZ-04 | Kerb drop not detected at dusk; robot tips over | high | possible | Downward depth camera; new kerb-drop detector under test | open | perception-lead |
| HAZ-05 | Lid closes on a hand | low | unlikely | Soft-close actuator with current limit | mitigated | hardware-lead |
