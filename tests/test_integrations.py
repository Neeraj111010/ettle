import json
import subprocess
import sys

from .conftest import REPO


def test_skill_and_agents_snippet_copies_match_the_package():
    tpl = REPO / "src" / "ettle" / "templates"
    assert (REPO / "integrations/claude-code/skills/ettle/SKILL.md").read_text() == (tpl / "SKILL.md").read_text()
    assert (REPO / "integrations/codex/AGENTS.snippet.md").read_text() == (tpl / "AGENTS.snippet.md").read_text()


def test_skill_front_matter():
    text = (REPO / "src/ettle/templates/SKILL.md").read_text()
    assert text.startswith("---\nname: ettle\n")


def test_plugin_and_marketplace_agree():
    plugin = json.loads((REPO / "integrations/claude-code/.claude-plugin/plugin.json").read_text())
    market = json.loads((REPO / ".claude-plugin/marketplace.json").read_text())
    mcp = json.loads((REPO / "integrations/claude-code/.mcp.json").read_text())
    assert market["plugins"][0]["name"] == plugin["name"] == "ettle"
    assert mcp["mcpServers"]["ettle"]["args"] == ["mcp"]
    import ettle

    assert plugin["version"] == ettle.__version__


def test_committed_schemas_are_current(tmp_path):
    subprocess.run([sys.executable, "-m", "ettle", "schema", "--out", str(tmp_path)], check=True, capture_output=True)
    committed = REPO / "schema"
    for f in tmp_path.iterdir():
        assert (committed / f.name).read_text() == f.read_text(), f"run: ettle schema --out schema ({f.name})"


def test_example_snapshot_is_current(tmp_path):
    p = subprocess.run([sys.executable, "-m", "ettle", "--root", str(REPO / "examples/delivery-pilot"),
                        "status", "kerbside-pilot", "--json"], check=True, capture_output=True, text=True)
    data = json.loads(p.stdout)["data"]
    committed = json.loads((REPO / "examples/delivery-pilot/projects/kerbside-pilot/state/snapshot.json").read_text())
    assert committed == json.loads(json.dumps(data, sort_keys=True, default=str)), "run: ettle status kerbside-pilot --write"
