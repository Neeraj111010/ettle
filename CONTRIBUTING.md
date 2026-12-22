# Contributing to ettle

Thank you for helping. ettle is small on purpose: an event log, typed lifecycle
objects, read-only connectors, gate checks and the surfaces agents use. Every
size of contribution is welcome, from a BOM header alias to a new connector.

## Set up and run the tests

You need Python 3.10 or newer. Then:

```bash
git clone https://github.com/darg-labs/ettle && cd ettle
pip install -e ".[test]"
ruff check src tests examples && pytest -q
```

The grite tests are skipped unless [grite](https://github.com/tokenshore/grite)
is on your `PATH` (CI installs it and requires them). If you change the
schemas, run `ettle schema --out schema`; if you change the example or how the
snapshot is computed, run `python examples/delivery-pilot/rebuild_history.py`
and `ettle --root examples/delivery-pilot status kerbside-pilot --write`. Tests
fail if either is out of date.

## The quality bar

ettle is about evidence, so its own claims have to be checkable.

- **Receipts for numbers.** A number in the README, the docs or a PR
  description (speed, scale, accuracy of a connector) needs a committed script
  that produces it and a CLAIMS.md row pointing at the output. There is no
  CLAIMS.md yet because nothing is measured yet.
- **Sealed inputs stay sealed.** If you add an evaluation (for example of how
  well an agent answers gate questions), keep its held-out cases out of every
  tuning loop and run them only through the evaluation script.
- **Keep "What doesn't work yet" honest.** If your change fixes a listed gap,
  remove the line; if it adds a limitation, add one.
- **Read-only connectors.** A connector never writes to its source. `normalize`
  stays pure, so it can be re-run over saved raw data.
- **Agents propose, people approve.** Do not add a path by which an agent can
  change the record without a person's approval.
- **No real project data** in examples, fixtures or tests. Invent it.

## Where to start

New to ettle? Pick an issue from one of these lists; each names the files involved and what "done" means. Agent-connector recipes (a Skill section, a mapping doc and a test fixture) are a good first contribution if you know a tool your team already uses.

- **[Good first issues](https://github.com/darg-labs/ettle/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)**: small, self-contained, with the files to read named in the issue. Across every Darg Labs repository: [org-wide search](https://github.com/issues?q=is%3Aissue+is%3Aopen+org%3Adarg-labs+label%3A%22good+first+issue%22).
- **[Help wanted](https://github.com/darg-labs/ettle/issues?q=is%3Aissue+is%3Aopen+label%3A%22help+wanted%22)**: larger pieces where outside expertise (robotics, simulation, hardware) helps most.
- **[Research](https://github.com/darg-labs/ettle/issues?q=is%3Aissue+is%3Aopen+label%3A%22research%22)** and **[benchmark](https://github.com/darg-labs/ettle/issues?q=is%3Aissue+is%3Aopen+label%3A%22benchmark%22)** issues: each states what to measure and keeps a sealed split for the final run.
- **By track.** Every issue carries exactly one `track:` label, so you can follow the area you know:
  [`track: robot-learning`](https://github.com/darg-labs/ettle/issues?q=is%3Aissue+is%3Aopen+label%3A%22track%3A+robot-learning%22) (RL and imitation-learning environments, learners and baselines),
  [`track: robot-safety`](https://github.com/darg-labs/ettle/issues?q=is%3Aissue+is%3Aopen+label%3A%22track%3A+robot-safety%22) (shields, formal methods, rules and safety benchmarks),
  [`track: fleets-and-ops`](https://github.com/darg-labs/ettle/issues?q=is%3Aissue+is%3Aopen+label%3A%22track%3A+fleets-and-ops%22) (warehouses, fleets, scheduling and operations),
  [`track: robotics-integration`](https://github.com/darg-labs/ettle/issues?q=is%3Aissue+is%3Aopen+label%3A%22track%3A+robotics-integration%22) (ROS 2, LeRobot, hardware, CAD and simulator adapters),
  [`track: benchmarks-and-data`](https://github.com/darg-labs/ettle/issues?q=is%3Aissue+is%3Aopen+label%3A%22track%3A+benchmarks-and-data%22) (sealed evaluation, datasets, baselines, receipts and licensing),
  [`track: curation`](https://github.com/darg-labs/ettle/issues?q=is%3Aissue+is%3Aopen+label%3A%22track%3A+curation%22) (no-code: docs review, lists, dataset and licence checks).
  The same labels are used in every Darg Labs repository; see the [roadmap board](https://github.com/orgs/darg-labs/projects/1) and the [track threads](https://github.com/orgs/darg-labs/discussions/9).

## Claiming an issue

Comment on the issue to say you are taking it, so two people do not do the
same work. If you stop, say so. Issues labelled
[good first issue](https://github.com/darg-labs/ettle/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)
come with pointers.

## Pull requests

- Keep them small: one issue, one PR.
- CI must be green (lint, tests on Python 3.10 and 3.13, plugin validation).
- Add tests for new behaviour, and say in the PR how you tested.
- Use British spelling and plain words in docs.

There is no CLA and no DCO sign-off. Unless you explicitly state otherwise, any
contribution intentionally submitted for inclusion in the work by you, as defined
in the Apache-2.0 license, shall be dual licensed under MIT OR Apache-2.0, as in
the [README](README.md#licence), without any additional terms or conditions.

## Code of conduct

Everyone taking part is expected to follow the
[code of conduct](CODE_OF_CONDUCT.md).
