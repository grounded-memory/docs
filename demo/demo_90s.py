#!/usr/bin/env python3
"""Live terminal demo: retract one policy line, recall what depends on it, end with 0 stale claims.

Paced to 90 seconds for recording (see DEMO-90S.md). Use --fast to run without pauses.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))

import quickstart_recall as qs  # noqa: E402
from grounded_memory_store import SimpleQuoteExtractor, SQLiteRecallStore, recall_source, reverify_pending  # noqa: E402

COLORS = {"red": 31, "green": 32, "yellow": 33, "bold": 1, "dim": 2}
USE_COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ

CHAINS = (("refund-window", "refund-deadline-reply", "refund-reminder-email"),
          ("receipt-required", "receipt-checklist"), ("gift-cards",), ("shipping-time",))


def paint(text: str, color: str) -> str:
    return f"\033[{COLORS[color]}m{text}\033[0m" if USE_COLOR else text


class Stage:
    """Print scenes that start at fixed times, whatever the work in between takes."""

    def __init__(self, fast: bool) -> None:
        self.fast, self.start = fast, time.monotonic()

    def wait_until(self, second: float) -> None:
        if not self.fast:
            time.sleep(max(0.0, self.start + second - time.monotonic()))

    def scene(self, second: int, title: str) -> None:
        self.wait_until(second)
        print(paint(f"\n[{second // 60}:{second % 60:02d}] {title}", "bold"), flush=True)

    def say(self, text: str = "", color: str | None = None) -> None:
        print("  " + (paint(text, color) if color else text), flush=True)
        if not self.fast:
            time.sleep(0.5)


def show_memories(stage: Stage, store: SQLiteRecallStore) -> None:
    colors = {"active": "green", "recalled": "yellow", "rejected": "red"}
    for chain in CHAINS:
        for depth, engram_id in enumerate(chain):
            status = store.get_engram(qs.TENANT, engram_id).status
            label = ("   " * (depth - 1) + "└─ " if depth else "") + engram_id
            stage.say(f"{label:<32}{paint(status.upper(), colors[status])}")


def expect(condition: bool, message: str) -> None:
    if not condition:
        sys.exit(f"DEMO FAILED: {message}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fast", action="store_true", help="skip all pauses, for CI")
    stage = Stage(parser.parse_args().fast)
    extractor = SimpleQuoteExtractor()
    start = qs.POLICY.index(qs.CLAUSE)
    clause_span = (start, start + len(qs.CLAUSE))

    with SQLiteRecallStore() as store, SQLiteRecallStore() as unprotected:
        reader = qs.McpReader(store)

        stage.scene(0, "RECALL MEMORY")
        stage.say("When a source changes, recall every memory built on it.")

        stage.scene(10, "An agent learns from a refund policy")
        for line in qs.POLICY.splitlines():
            stage.say(line, "dim")
        results, _ = qs.seed(store, extractor)
        stage.say()
        show_memories(stage, store)
        rejected = [item.claim_id for item in results if not item.accepted]
        stage.say(f"Hallucinated claim blocked: {', '.join(rejected)}", "red")
        expect(rejected == ["free-returns"] and len(qs.ids(store, "active")) == 7, "unexpected ingest result")

        stage.scene(27, "Ask for evidence: citations are checked live")
        evidence = reader.evidence_for("refund-deadline-reply")
        stage.say(f'Agent: "{evidence["content"]}"')
        for record in (evidence, *evidence["ancestors"]):
            stage.say(f'  {record["id"]} cites "{record["evidence"][0]["quote"]}"', "dim")
        expect(qs.is_supported(evidence), "citations should pass before the retraction")
        stage.say("Citations re-checked at read time: PASS", "green")

        stage.scene(40, "Legal retracts one line")
        stage.say(f"- {qs.CLAUSE}", "red")
        # The same memories in a store where the source changes but nothing is recalled.
        qs.seed(unprotected, extractor)
        unprotected.retract_source(qs.TENANT, qs.POLICY_ID, span_range=clause_span)
        stale = qs.stale_claims(unprotected, qs.McpReader(unprotected))
        expect(stale == qs.REJECTED, "the store without recall should keep 3 stale claims")
        stage.say(f"Without recall: {len(stale)} stale claims still active", "red")

        stage.scene(52, "recall_source: the retraction cascades")
        report = recall_source(store, qs.TENANT, qs.POLICY_ID, "policy-line-1-retracted",
                               reason="withdrawn by legal", span_range=clause_span)
        show_memories(stage, store)
        expect(set(report.affected_engram_ids) == qs.AFFECTED and qs.ids(store, "active") == qs.UNRELATED,
               "recall should affect only what depends on line 1")
        stage.say(f"{len(report.affected_engram_ids)} recalled, {len(qs.UNRELATED)} unrelated untouched", "yellow")

        stage.scene(67, "reverify: keep what the source still says")
        results = reverify_pending(store, qs.TENANT, extractor=extractor)
        show_memories(stage, store)
        expect({item.engram_id for item in results if item.restored} == qs.RESTORED, "unexpected restored set")
        stage.say(f"{len(qs.RESTORED)} restored (line 4 still requires the receipt), "
                  f"{len(results) - len(qs.RESTORED)} rejected", "yellow")

        stage.scene(81, "Result")
        remaining = qs.stale_claims(store, reader)
        expect(not remaining, f"stale claims left: {remaining}")
        stage.say(f"{len(remaining)} stale claims left", "green")
        stage.say("Recall Memory: the source changed, and so did the agent.", "bold")
        stage.wait_until(90)


if __name__ == "__main__":
    main()
