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

There is no CLA and no DCO sign-off. By contributing you agree that your
contribution is licensed under the repository's licence, MIT OR Apache-2.0.

## Code of conduct

Everyone taking part is expected to follow the
[code of conduct](CODE_OF_CONDUCT.md).
