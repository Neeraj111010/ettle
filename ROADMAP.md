# Roadmap

Every line is an open issue; nothing goes here without one. Fields, priorities
and the other Darg Labs projects are on the
[Darg Labs roadmap board](https://github.com/orgs/darg-labs/projects/1).

## Now

- Read sim and bench results from JUnit XML, so test evidence tracks CI without a hand-kept CSV ([#1](https://github.com/darg-labs/ettle/issues/1)).
- Teach the BOM connector the header spellings that CAD and PLM exports use ([#2](https://github.com/darg-labs/ettle/issues/2)).
- Run the GitHub connector against a live repository in CI, not only saved responses ([#3](https://github.com/darg-labs/ettle/issues/3)).
- Read issues from GitLab, including self-hosted instances ([#5](https://github.com/darg-labs/ettle/issues/5)).

## Next

- Lock the jsonl store on Windows so concurrent writers stay safe there too ([#4](https://github.com/darg-labs/ettle/issues/4)).
- Read tracker exports in Jira-compatible CSV and JSON, without API access ([#6](https://github.com/darg-labs/ettle/issues/6)).
- Record haud shield reports as evidence for hazards and safety cases ([#8](https://github.com/darg-labs/ettle/issues/8)).
- Write gate templates for industrial arm cells and service robots, shaped after their safety standards in our own words ([#9](https://github.com/darg-labs/ettle/issues/9)).
- Show the fleet's calibrations, upcoming expiries and firmware as their own view ([#10](https://github.com/darg-labs/ettle/issues/10)).
- Make the first sync on the grite backend fast by batching grite writes ([#11](https://github.com/darg-labs/ettle/issues/11)).
- Measure sync and gate-check time on synthetic projects and start CLAIMS.md ([#12](https://github.com/darg-labs/ettle/issues/12)).

## Later

- Read hazard logs, BOMs and safety cases kept as shared-drive documents and sheets ([#7](https://github.com/darg-labs/ettle/issues/7)).
- Measure whether agents answer gate questions correctly with and without ettle's MCP tools ([#13](https://github.com/darg-labs/ettle/issues/13)).
- Run the MCP server behind an mpl proxy and write up what it adds ([#14](https://github.com/darg-labs/ettle/issues/14)).
- Render project status and gate results as a static web page for people without a terminal ([#15](https://github.com/darg-labs/ettle/issues/15)).
- Notify a team when a gate changes or a go decision stops holding, through the approval path ([#16](https://github.com/darg-labs/ettle/issues/16)).
