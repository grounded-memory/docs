"""Run the documented scripts as a user would, and check the links in the docs."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def run(script: str, *args: str, cwd: Path) -> str:
    # Running from another directory shows that the scripts do not depend on the current one.
    result = subprocess.run([sys.executable, str(ROOT / script), *args], cwd=cwd, timeout=60,
                            capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_quickstart(tmp_path):
    output = run("examples/quickstart_recall.py", cwd=tmp_path)
    for number in range(1, 8):
        assert f"[{number}/7]" in output
    assert "FAIL" not in output
    assert "rejected  free-returns  (ungrounded_quote)" in output
    assert "PASS  unrelated memories from the same policy stayed active" in output
    assert "PASS  the graph conforms to the Engram and Recall shapes" in output
    assert "QUICKSTART PASSED: 5 recalled, 2 restored, 3 rejected, 2 untouched, 0 stale" in output


def test_demo_fast(tmp_path):
    output = run("demo/demo_90s.py", "--fast", cwd=tmp_path)
    markers = ["RECALL MEMORY", "Hallucinated claim blocked: free-returns",
               "Citations re-checked at read time: PASS", "Without recall: 3 stale claims still active",
               "5 recalled, 2 unrelated untouched", "2 restored", "0 stale claims left"]
    positions = [output.find(marker) for marker in markers]
    assert -1 not in positions and positions == sorted(positions), output


def test_demo_script_matches_the_scene_times():
    source = (ROOT / "demo/demo_90s.py").read_text(encoding="utf-8")
    script = (ROOT / "demo/DEMO-90S.md").read_text(encoding="utf-8")
    starts = [int(second) for second in re.findall(r"stage\.scene\((\d+),", source)]
    times = [f"{second // 60}:{second % 60:02d}" for second in [*starts, 90]]
    assert re.findall(r"^### (\d:\d\d)–(\d:\d\d)", script, re.M) == list(zip(times, times[1:]))


@pytest.mark.parametrize("document", ["README.md", "QUICKSTART.md", "demo/DEMO-90S.md"])
def test_relative_links_resolve(document):
    path = ROOT / document
    links = re.findall(r"\]\((?!https?://|#)([^)#]+)", path.read_text(encoding="utf-8"))
    assert links
    assert [link for link in links if not (path.parent / link).exists()] == []
