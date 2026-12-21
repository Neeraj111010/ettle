# Security policy

ettle is research software from Darg Labs. It records and checks a robotics
project's evidence; it does not make a robot safe, and a gate that passes means
only that the recorded evidence meets the gate's rules. We still want to hear
about security problems.

## Reporting a vulnerability

Please **do not open a public issue** for a security problem.

Report it privately through GitHub's private vulnerability reporting: open the
repository's **Security** tab and choose **Report a vulnerability**
(<https://github.com/darg-labs/ettle/security/advisories/new>). Only the
maintainers can see the report.

Please include the affected component and commit, what an attacker can do and
what they need, steps or a minimal example that reproduces it, and any fix you
suggest. We aim to acknowledge a report within 7 days and to agree a disclosure
date with you once we understand the problem. We will credit you in the
advisory unless you ask us not to.

## Scope

In scope:

- a way for an agent using ettle's MCP tools or `propose_*` path to change the
  record, approve a proposal, record a gate decision or waiver, or get a "go"
  recorded on a failing gate;
- a way to alter or remove audit records without `ettle audit verify` noticing;
- a gate check that reports a pass its own rules do not support;
- a connector that writes to its source, or that can be made to read outside
  its configured path;
- input (YAML, CSV, markdown, GitHub API responses, MCP messages) that crashes
  ettle or makes it run code;
- the CI workflow in `.github/`.

Out of scope: an agent with unrestricted shell access editing files directly
(use your agent host's permission rules; see
[integrations/claude-code](integrations/claude-code/README.md)),
vulnerabilities in dependencies that are already public (report them
upstream), and the safety of any robot.

## Supported versions

Only the latest commit on `main` is supported. There are no releases.
