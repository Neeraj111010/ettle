# Roadmap

Every line is an open issue; nothing goes here without one. Fields, priorities
and the other Darg Labs projects are on the
[Darg Labs roadmap board](https://github.com/orgs/darg-labs/projects/1).

## Now

- Read sim and bench results from JUnit XML, so test evidence tracks CI without a hand-kept CSV ([#1](https://github.com/darg-labs/ettle/issues/1)).
- Teach the BOM connector the header spellings that CAD and PLM exports use ([#2](https://github.com/darg-labs/ettle/issues/2)).
- Run the GitHub connector against a live repository in CI, not only saved responses ([#3](https://github.com/darg-labs/ettle/issues/3)).
- Read issues from GitLab, including self-hosted instances ([#5](https://github.com/darg-labs/ettle/issues/5)).
- Add help text to every subcommand and argument ([#18](https://github.com/darg-labs/ettle/issues/18)).
- Document the JSON envelope, the error codes and one example per command ([#20](https://github.com/darg-labs/ettle/issues/20)).
- Test the CLI commands that have no tests yet ([#21](https://github.com/darg-labs/ettle/issues/21)).
- Report CSV rows skipped for a missing id instead of dropping them silently ([#22](https://github.com/darg-labs/ettle/issues/22)).
- Ship a CI recipe that blocks a merge on a gate and shows why in the job summary ([#23](https://github.com/darg-labs/ettle/issues/23)).
- Recipe: map Jira issues pulled through the agent's own Jira connector to requirement and issue records ([#24](https://github.com/darg-labs/ettle/issues/24)).
- Recipe: map hazard logs and BOM sheets from the agent's Google Drive connector to hazard and part records ([#25](https://github.com/darg-labs/ettle/issues/25)).

## Next

- Lock the jsonl store on Windows so concurrent writers stay safe there too ([#4](https://github.com/darg-labs/ettle/issues/4)).
- Read tracker exports in Jira-compatible CSV and JSON, without API access ([#6](https://github.com/darg-labs/ettle/issues/6)).
- Record haud shield reports as evidence for hazards and safety cases ([#8](https://github.com/darg-labs/ettle/issues/8)).
- Write gate templates for industrial arm cells and service robots, shaped after their safety standards in our own words ([#9](https://github.com/darg-labs/ettle/issues/9)).
- Show the fleet's calibrations, upcoming expiries and firmware as their own view ([#10](https://github.com/darg-labs/ettle/issues/10)).
- Make the first sync on the grite backend fast by batching grite writes ([#11](https://github.com/darg-labs/ettle/issues/11)).
- Measure sync and gate-check time on synthetic projects and start CLAIMS.md ([#12](https://github.com/darg-labs/ettle/issues/12)).
- Generate shell completions for bash, zsh and fish ([#19](https://github.com/darg-labs/ettle/issues/19)).
- Recipe: turn test reports posted in a chat channel into proposed test runs and evidence ([#26](https://github.com/darg-labs/ettle/issues/26)).
- Read ROS 2 bag metadata natively, offline, as dataset records ([#27](https://github.com/darg-labs/ettle/issues/27)).
- Read Kalibr and ROS camera_calibration result files natively as calibration records ([#28](https://github.com/darg-labs/ettle/issues/28)).
- Import worldir cell requirements and DFM findings as requirements and evidence ([#29](https://github.com/darg-labs/ettle/issues/29)).
- Import graith evaluation receipts as sim test runs, models and evidence ([#30](https://github.com/darg-labs/ettle/issues/30)).
- Recipe: map LeRobot datasets and models on the Hugging Face Hub to dataset and model records ([#31](https://github.com/darg-labs/ettle/issues/31)).
- Record interface-control agreements between subsystems ([#33](https://github.com/darg-labs/ettle/issues/33)).
- Let gate items check other projects, for cross-project gates and dependencies ([#34](https://github.com/darg-labs/ettle/issues/34)).
- Roll up status across every project in a programme ([#36](https://github.com/darg-labs/ettle/issues/36)).
- Red-team the propose-only boundary between agents and the record ([#38](https://github.com/darg-labs/ettle/issues/38)).

## Later

- Read hazard logs, BOMs and safety cases kept as shared-drive documents and sheets ([#7](https://github.com/darg-labs/ettle/issues/7)).
- Measure whether agents answer gate questions correctly with and without ettle's MCP tools ([#13](https://github.com/darg-labs/ettle/issues/13)).
- Run the MCP server behind an mpl proxy and write up what it adds ([#14](https://github.com/darg-labs/ettle/issues/14)).
- Render project status and gate results as a static web page for people without a terminal ([#15](https://github.com/darg-labs/ettle/issues/15)).
- Notify a team when a gate changes or a go decision stops holding, through the approval path ([#16](https://github.com/darg-labs/ettle/issues/16)).
- Write a gate template for autonomous mobile robots in industrial sites, shaped after ISO 3691-4's structure ([#32](https://github.com/darg-labs/ettle/issues/32)).
- Show an integration test matrix of interfaces and requirements against test stages ([#35](https://github.com/darg-labs/ettle/issues/35)).
- Measure how accurately agents map connector data into ettle records ([#37](https://github.com/darg-labs/ettle/issues/37)).
- Prove the fold is merge-order independent under concurrent git branches ([#39](https://github.com/darg-labs/ettle/issues/39)).
