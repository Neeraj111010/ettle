---
objects:
  - kind: evidence
    id: EV-SHIELD-01
    title: Shield report, 500 simulated crossings
    type: shield_report
    uri: reports/shield-crossings-2027-02.json
    supports: [hazard:HAZ-01, hazard:HAZ-02]
    recorded_on: 2027-02-10
  - kind: evidence
    id: EV-ESTOP-01
    title: E-stop latency measurements, all three robots
    type: report
    uri: reports/estop-latency.csv
    supports: [requirement:REQ-05]
    recorded_on: 2027-02-18
---
# Evidence register

Evidence that is not attached to a single test run. The shield report comes
from running the planner behind a rule-checking safety shield (for example
haud) and recording every blocked move.
