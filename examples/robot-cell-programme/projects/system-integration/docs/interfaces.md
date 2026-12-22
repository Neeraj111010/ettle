---
table: interface
---
# Interface control

One row per interface between two subsystems: what passes across it, who owns
it and how far it has got (proposed, agreed, implemented, verified). `a` and `b`
are the subsystem projects.

| id | title | a | b | type | exchanges | status | owner | verified_by |
|----|-------|---|---|------|-----------|--------|-------|-------------|
| IF-01 | Skill to cell motion and driver control | pick-skill | cell-hardware | software | joint targets at 250 Hz; screwdriver start and torque-reached; light-curtain state | verified | integration-lead | cell-hardware/test_run:BEN-C03 |
| IF-02 | Job orders between the fleet console and the skill | fleet-ops | pick-skill | data | job order (bracket count, due time); job result and cycle time | implemented | integration-lead | |
| IF-03 | Stop chain and power between the cell and the site | cell-hardware | fleet-ops | safety | console stop to the cell safety relay; cell state to the console; 400 V 16 A supply | agreed | safety-lead | |
