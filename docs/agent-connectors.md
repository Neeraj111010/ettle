# Bringing facts in through your agent's connectors

A robotics programme's facts live in many tools: requirements in a Jira
project or a Google Doc, the BOM in a spreadsheet, interface tables on a
Confluence page, decisions in a Slack thread. Coding agents (Claude Code,
Codex and others) can already read those tools through MCP connectors. ettle
does not rebuild them. Instead the agent:

1. **reads** with its own connector;
2. **maps** what it read to ettle's kinds, following a recipe below;
3. **proposes** the records as one batch with `propose_batch`, citing the source;
4. tells the user the proposal id. **A person reviews and approves it.**

ettle validates every record, drops the ones that would change nothing, and
queues the rest as one proposal that is approved or rejected as a unit. Each
imported record keeps where it came from: `ettle show` lists its provenance,
`ettle log` prints it on every imported event, and the audit log records the
source of every batch proposed and approved.

The native connectors (markdown, CSV, BOM, GitHub, worldir, graith) stay: they
are the offline and CI path, for sources that are files in the repository.

## The rules

These matter more than any mapping table.

- **Do not invent fields.** Map only what the source states. If the source has
  no value for a field, leave the field out. Never fill a gap with a guess, a
  default or a value from another item.
- **Only allowed values.** ettle's kinds have closed vocabularies (a
  requirement's `priority` is must, should, could or wont; an issue's `state` is
  open or closed). Map a source value only when the mapping is plain (Jira
  status Done to `closed`, a MoSCoW field's Must to `must`). If it is not plain
  (Jira's priority Highest is not MoSCoW), leave the field out and say so in the
  rationale, or ask the user. `schema` (MCP) or `ettle schema <kind> --json`
  lists every field and its values.
- **Ids come from the source**: the issue key, the part number, the row's id,
  the document's id. Never make one up; the same item must get the same id on
  every read, or re-imports duplicate it.
- **Cite the source.** The batch's `source` block names the connector you read
  with, what you read (a URL, a query or an id) and when (ISO 8601). Give each
  record a `source_uri` linking the item itself when the tool has one.
- **One batch per project per read.** Do not mix projects in a batch; do not
  split one read into many batches.
- **Dry run first.** Call `propose_batch` with `"dry_run": true`, fix what it
  reports, then propose. A refusal lists every invalid record at once.
- **Never approve.** Give the user the proposal id and the commands
  `ettle proposals show <project> <id>` and
  `ettle proposals approve <project> <id> --by <handle>`. Approving is theirs.

## The call

```json
{
  "project": "fleet-ops",
  "source": {"connector": "jira", "uri": "https://example.atlassian.net/issues/?jql=project%20%3D%20OPS",
             "retrieved_at": "2027-03-01T08:45:00Z"},
  "records": [
    {"kind": "issue", "id": "OPS-11", "source_uri": "https://example.atlassian.net/browse/OPS-11",
     "fields": {"title": "Provision the site network VLAN for the cell controllers", "repo": "jira:OPS",
                "number": 11, "state": "open", "labels": ["network", "blocked"], "blocked": true,
                "url": "https://example.atlassian.net/browse/OPS-11"}}
  ],
  "rationale": "OPS project read with the Jira connector; one issue changed since the last read."
}
```

The reply says whether a proposal was queued (`queued`), its id, how many
records were dropped as `unchanged`, and the command a person runs. Re-proposing
data that has not changed queues nothing (`"proposal": null`); proposing the
same changes again while the first proposal is open returns that proposal
(`"duplicate": true`).

Without MCP, write the same object to a file and run
`ettle import <project> --file records.json`, or one record per line in a
`.jsonl` file with a first line `{"source": {...}}`. `--dry-run` works there too.

What policy allows is in `policy.yaml`: `agents.kinds` (by default not
`safety_case` or `waiver`), `agents.batches` and `agents.max_batch_records`.

## Recipe 1: Jira or GitHub issues to issue, requirement, hazard

Read the project with your Jira connector (a JQL search) or the repository's
issues with your GitHub connector. If the search response carries a `names`
map, use it to find custom fields by name.

| source | ettle |
|---|---|
| issue type Requirement (or the project's equivalent) | kind `requirement` |
| issue type Hazard, or a `hazard` label | kind `hazard` (on GitHub also keep the `issue`) |
| any other type, and pull requests | kind `issue` (`pull_request: true` for a PR) |
| Jira key (`OPS-11`); GitHub number | `id` (`OPS-11`; `GH-41`, as the native GitHub connector does) |
| summary or title | `title` |
| description (requirements only) | `text`, as written |
| status | issue `state`: `closed` if the status is done or closed, else `open`. Requirement `status`: only Draft, Approved, Verified or Dropped, lower-cased. Hazard `status`: only open, mitigated, accepted or closed |
| a MoSCoW field (Must, Should, Could, Won't) | requirement `priority` (`must`, `should`, `could`, `wont`). Not the tracker's own priority |
| a verification field | requirement `verification`, only values among analysis, inspection, demo, sim, bench, field |
| a severity field, or a `severity:high` label | hazard `severity` (low, medium, high, critical) |
| labels | `labels` (names only); `blocked: true` if a label or the status says blocked |
| the browse URL, or `html_url` | `url`, and the record's `source_uri` |
| project key; repository | `repo` (`jira:OPS`; `owner/name`) and `number` (the numeric part of the key) |
| updated time | `updated_at`, as given |

Leave out assignees, comments, watchers, story points and sprint fields: they
have no field in ettle, and people's names do not belong in the record.

## Recipe 2: Drive or Confluence documents to document, requirement, interface

Read the document with your Drive connector (as text or markdown) or the page
with your Confluence connector (storage format).

- **Every document** becomes a `document`: `id` is `gdrive-<file id>` or
  `confluence-<page id>`, `title` is its name, `url` its link, plus `modified`
  (Drive) or `version` (Confluence). `source_uri` is the link.
- **A table with an id column** gives one record per row, of the kind the table
  holds: requirements, hazards, interfaces. Map headers to fields by meaning
  (ID to `id`, Requirement to `title`, Priority to `priority`, Verified by to
  `verification`, Status to `status`), apply the vocabulary rules above to each
  cell, skip empty cells, and set `doc` to the document's reference
  (`document:gdrive-1AbC...`).
- **An interface table** (an interface control document) gives `interface`
  records: the two sides to `a` and `b` (use project slugs when the sides are
  projects of the programme), what passes across to `exchanges` (one entry per
  signal, message or load), `type`, `status`, `owner`, and the page link as
  `spec`.
- **Prose** gives only the `document`. Do not extract requirements from prose
  unless the document marks them (`REQ-12: ...`); if it does, the marked id is
  the record's id.

## Recipe 3: spreadsheets to parts (BOM)

Read the sheet's values with your spreadsheet connector. The first row is the
header.

| column (usual spellings) | `part` field |
|---|---|
| Part No, Part number, MPN, SKU | `id` |
| Description, Name | `description` |
| Qty, Quantity | `qty` (a whole number) |
| Vendor, Supplier, Manufacturer | `supplier` |
| Lead time (days); Lead time (weeks) | `lead_time_days` (weeks times 7) |
| Status | `status`: To order to `not_ordered`, Quoted or RFQ to `quoted`, Ordered or PO placed to `ordered`, Shipped or In transit to `shipped`, Received or Delivered to `received`, Cancelled to `cancelled`; anything else: leave out |
| Ordered, Order date; ETA, Expected; Need by, Required by | `ordered_on`; `eta`; `needed_by` (YYYY-MM-DD) |
| Critical, Long lead | `critical` (yes or true) |

The source `uri` is the sheet's link with the range read (`...#BOM!A1:G40`).
If the BOM is exported to the repository as CSV, the native `bom` connector
reads it directly and is the better choice for CI.

## Recipe 4: chat threads to decisions and issues, as evidence links

Read the thread with your Slack (or Google Chat, or Teams) connector.

- **A decision agreed in the thread** becomes one `evidence` record of
  `type: decision`: `title` is the decision in the thread's own words,
  `uri` and `source_uri` the thread's permalink, `recorded_on` the date of the
  message that agreed it, and `supports` the references the thread itself names
  (`hazard:HZ-02`, `interface:IF-03`) after checking with `show` that they exist.
  `notes` may say who agreed, by the role or handle the thread shows.
- **Work mentioned in the thread** (an issue key) is not created from chat: read
  it from the tracker with recipe 1, and link it from the decision's `refs`.
- A thread does not change a requirement, a hazard's status or an interface's
  status by itself. If the thread says one changed, check the record of truth
  (the tracker, the document) and import from there.
- Copy only the decision, not the conversation.

## After proposing

Tell the user, in one message: what was read (connector, what, when), how many
records were proposed and how many were unchanged, the proposal id, and the two
commands to review and approve it. If validation refused records, say which
fields you left out and why.

## Darg Labs tools

worldir and graith outputs do not need mapping: pass them to `propose_import`
with `format: worldir` or `format: graith` (or run
`ettle import <project> --file out.json --format worldir|graith`), and ettle
converts them with its importers:

- `worldir.cell.v1` (worldir's `cell_requirements`): one draft requirement per
  stated value (reach, repeatability, degrees of freedom, drivers, and payload
  when worldir states one), and the analysis as `evidence` with worldir's
  abstentions kept. Options: `id_prefix`, `priority`, `verification`.
- `worldir.dfm.v1` (worldir's `dfm_findings`): one `evidence` record of type
  `dfm_report` with the counts and every finding. Option: `supports`.
- `graith/0.1` receipts: a `test_run` (stage `sim`) with the metric means, and
  the receipt as `evidence`. Give `pass_if` (for example
  `{"violation_pct": {"lte": 0}, "success_pct": {"gte": 95}}`) for a pass or fail;
  without it the result is left unset. Options: `id`, `requirements`, `stage`.

The same converters run as the `worldir` and `graith` source types when the
outputs are committed to the repository.
