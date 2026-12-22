---
table: hazard
---
# System hazard log

Hazards that only exist once the subsystems are joined. Each subsystem keeps
its own hazard log; the field-test gate looks at all of them.

| id | title | severity | likelihood | mitigation | status | owner |
|----|-------|----------|------------|------------|--------|-------|
| HZ-01 | The console sends a job while an operator is loading the fixture | high | possible | The skill refuses jobs while the light curtain is broken (IF-01) | mitigated | safety-lead |
| HZ-02 | The console restarts a cell that an operator stopped at the cell | high | possible | Under discussion: require a local acknowledgement before a remote restart | open | safety-lead |
