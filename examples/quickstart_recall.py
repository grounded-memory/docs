#!/usr/bin/env python3
"""Recall Memory end to end: ingest, derive, cite, recall, re-verify, mine, validate.

Runs offline and in memory, with synthetic data. Exits with 0 only if every check passes.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import sys

from grounded_mcp_server.auth import AuthRegistry
from grounded_mcp_server.evidence import verify_evidence_quote
from grounded_mcp_server.server import create_mcp_server
from grounded_memory_store import (ClaimInput, SimpleQuoteExtractor, SQLiteRecallStore, ingest_document,
                                   recall_source, reverify_pending)
from grounded_memory_store.ports import hash_text
from grounded_ontology import ENG, REC, validate_recall_graph
from grounded_process_miner import RecallOcelRecorder
from grounded_process_miner.miner import mine_ocel_log
from mcp.server.fastmcp.exceptions import ToolError
from rdflib import RDF, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, PROV

TENANT = "acme-support"
POLICY_ID, NOTES_ID = "refund-policy", "agent-notes"

CLAUSE = "1. Refunds are accepted within 30 days of purchase with the original receipt."
REVISED_CLAUSE = CLAUSE.replace("30 days", "14 days")
POLICY = f"""{CLAUSE}
2. Gift cards are not refundable.
3. Standard shipping takes 3 business days.
4. Exchanges also need the original receipt.
"""
# What the agent wrote down later, based on memories of the policy.
NOTES = """Tell customers that day 30 is the last day to request a refund.
Send a refund reminder email on day 25.
Ask for a photo of the receipt before opening a refund ticket.
"""

UNRELATED = {"gift-cards", "shipping-time"}
RESTORED = {"receipt-required", "receipt-checklist"}
REJECTED = {"refund-window", "refund-deadline-reply", "refund-reminder-email"}
AFFECTED = RESTORED | REJECTED


def claim(claim_id: str, content: str, source_id: str, quote: str, *parents: str) -> ClaimInput:
    return ClaimInput(claim_id, content, source_id, quote, derived_from=parents,
                      metadata={"trust_level": "reviewedData"})


POLICY_CLAIMS = [
    claim("refund-window", "Refunds are accepted for 30 days.", POLICY_ID, "within 30 days of purchase"),
    claim("receipt-required", "A refund needs the original receipt.", POLICY_ID, "the original receipt"),
    claim("gift-cards", "Gift cards cannot be refunded.", POLICY_ID, "Gift cards are not refundable"),
    claim("shipping-time", "Standard shipping takes 3 business days.", POLICY_ID, "takes 3 business days"),
    claim("free-returns", "Return shipping is free worldwide.", POLICY_ID, "Return shipping is free worldwide"),
]
DERIVED_CLAIMS = [
    claim("refund-deadline-reply", "Tell customers the refund deadline is day 30.", NOTES_ID,
          "day 30 is the last day to request a refund", "refund-window"),
    claim("refund-reminder-email", "Email a refund reminder on day 25.", NOTES_ID,
          "Send a refund reminder email on day 25", "refund-deadline-reply"),
    claim("receipt-checklist", "Ask for a receipt photo before opening a ticket.", NOTES_ID,
          "Ask for a photo of the receipt", "receipt-required"),
]


class StoreRecallBackend:
    """Serve the MCP read tools, evidence_for and recall_status, from a memory-store database.

    mcp-server's own SQLiteRecallBackend keeps a separate store. This bridge lets both packages
    see the same memories. It is example code: writes stay on the memory-store API.
    """

    backend_name = "memory-store-bridge"

    def __init__(self, store: SQLiteRecallStore, tenant_id: str) -> None:
        self.store, self.tenant_id = store, tenant_id

    def tenants(self) -> list[str]:
        return [self.tenant_id]

    def engram_tenants(self, engram_id: str) -> list[str]:
        return [self.tenant_id] if self.store.get_engram(self.tenant_id, engram_id) else []

    def _ancestors(self, tenant_id, engram) -> list[tuple[int, object]]:
        found, seen, level, depth = [], {engram.engram_id}, [engram], 1
        while level:
            parents = []
            for parent_id in (parent for child in level for parent in child.derived_from):
                parent = self.store.get_engram(tenant_id, parent_id)
                if parent and parent_id not in seen:
                    seen.add(parent_id)
                    parents.append(parent)
                    found.append((depth, parent))
            level, depth = parents, depth + 1
        return found

    def _record(self, tenant_id, engram) -> dict:
        lineage = [engram, *(parent for _, parent in self._ancestors(tenant_id, engram))]
        # Unlabelled memories, and anything derived from them, count as untrusted.
        levels = [item.metadata.get("trust_level", "untrustedData") for item in lineage]
        return {"id": engram.engram_id, "tenant": tenant_id, "tenantId": tenant_id, "content": engram.content,
                "status": engram.status, "revision": engram.revision, "recallReason": engram.recall_reason,
                "trustLevel": "untrustedData" if "untrustedData" in levels else levels[0]}

    def _evidence(self, tenant_id, engram) -> list[dict]:
        results = []
        for anchor in engram.anchors:
            source = self.store.get_source(tenant_id, anchor.source_id)
            text = None
            if source and not source.retracted:
                chars = list(source.text)
                for start, end in source.retracted_spans:
                    chars[start:end] = ["[retracted]"] + [""] * (end - start - 1)
                text = "".join(chars)
            check = verify_evidence_quote(text, anchor.quote)
            results.append({"quote": anchor.quote, "sourceEvent": anchor.source_id, "sourceText": text,
                            "evidenceCheck": {"passed": check["passed"], "matchStatus": check["checkedStatus"]}})
        return results

    def evidence_for(self, tenant_id, engram_id, *, include_ancestors, authorize) -> dict | None:
        engram = self.store.get_engram(tenant_id, engram_id)
        if engram is None:
            return None
        record = self._record(tenant_id, engram)
        authorize(record)
        result = {**record, "evidence": self._evidence(tenant_id, engram)}
        if include_ancestors:
            result["ancestors"] = []
            for depth, parent in self._ancestors(tenant_id, engram):
                ancestor = self._record(tenant_id, parent)
                authorize(ancestor)
                result["ancestors"].append({**ancestor, "depth": depth,
                                            "evidence": self._evidence(tenant_id, parent)})
        return result

    def recall_status(self, tenant_id, *, source_id, recall_id, can_access) -> dict:
        visible = {engram.engram_id: record for engram in self.store.list_engrams(tenant_id)
                   if can_access(record := self._record(tenant_id, engram))}
        events = [{"recallId": event.recall_id, "sourceId": event.source_id, "reason": event.reason,
                   "affectedEngramIds": [item for item in event.affected_engram_ids if item in visible]}
                  for event in self.store.list_recall_events(tenant_id)
                  if source_id in (None, event.source_id) and recall_id in (None, event.recall_id)]
        filtered = source_id is not None or recall_id is not None
        scope = {item for event in events for item in event["affectedEngramIds"]} if filtered else set(visible)
        pending = {item.engram_id for item in self.store.list_reverifications(tenant_id)}
        return {"events": events, "pendingReverificationCount": len(pending & scope),
                "recalledEngrams": [record for engram_id, record in visible.items()
                                    if engram_id in scope and record["status"] == "recalled"]}

    def recall_source(self, *args, **kwargs):
        raise NotImplementedError("Use grounded_memory_store.recall_source")

    def reverify(self, *args, **kwargs):
        raise NotImplementedError("Use grounded_memory_store.reverify_pending")


class McpReader:
    """Call the real FastMCP tools in process as a bot that may only read one tenant."""

    def __init__(self, store: SQLiteRecallStore) -> None:
        self.token, self.outsider_token = secrets.token_urlsafe(24), secrets.token_urlsafe(24)

        def policy(name: str, tenant: str) -> dict:
            return {"bot_id": name, "allowed_tenants": [tenant], "allowed_trust_levels": ["reviewedData"],
                    "allowed_tools": ["evidence_for", "recall_status"]}

        registry = AuthRegistry({"GROUNDED_MCP_BOT_TOKENS_JSON": json.dumps({
            self.token: policy("support-bot", TENANT),
            self.outsider_token: policy("outsider-bot", "another-company"),
        })})
        self.server = create_mcp_server(auth_registry=registry, recall_backend=StoreRecallBackend(store, TENANT))

    def call(self, tool: str, *, token: str | None = None, **arguments) -> dict:
        arguments["token"] = token or self.token
        content = asyncio.run(self.server.call_tool(tool, arguments))
        return json.loads(content[0].text)

    def evidence_for(self, engram_id: str, *, token: str | None = None) -> dict:
        return self.call("evidence_for", token=token, engram_id=engram_id)


def is_supported(evidence: dict) -> bool:
    """Whether a memory and all its ancestors are active and pass the live citation check."""
    return all(record["status"] == "active" and record["evidence"]
               and all(item["evidenceCheck"]["passed"] for item in record["evidence"])
               for record in (evidence, *evidence["ancestors"]))


def ids(store: SQLiteRecallStore, status: str) -> set[str]:
    return {engram.engram_id for engram in store.list_engrams(TENANT, status=status)}


def stale_claims(store: SQLiteRecallStore, reader: McpReader) -> set[str]:
    """Active memories that the agent would still use although their support is gone."""
    return {engram_id for engram_id in ids(store, "active") if not is_supported(reader.evidence_for(engram_id))}


def seed(store: SQLiteRecallStore, extractor: SimpleQuoteExtractor) -> tuple[list, list]:
    """Ingest the policy, then the agent's notes derived from it."""
    return (ingest_document(TENANT, POLICY_ID, POLICY, POLICY_CLAIMS, extractor=extractor, store=store),
            ingest_document(TENANT, NOTES_ID, NOTES, DERIVED_CLAIMS, extractor=extractor, store=store))


def to_recall_vocabulary(turtle: str) -> Graph:
    """Add grounded_ontology's rec: terms to a memory-store export.

    The export describes recalls in urn:recall-memory:vocab:, which the rec: shapes do not target.
    Without this step those shapes would pass without checking anything.
    """
    graph = Graph().parse(data=turtle, format="turtle")
    exported = Namespace("urn:recall-memory:vocab:")
    outcomes = {"active": REC.ReverifiedActive, "recalled": REC.PendingReverification,
                "rejected": REC.RejectedAfterRecall}
    affected = set(graph.objects(None, exported.affectedEngram))
    status = {}
    for engram in graph.subjects(RDF.type, ENG.Engram):
        lifecycle = str(graph.value(engram, exported.lifecycleStatus))
        status[engram] = outcomes[lifecycle] if engram in affected else REC.Active
        graph.add((engram, REC.recallStatus, status[engram]))
    claims = {graph.value(node, DCTERMS.identifier): node for node in graph.subjects(RDF.type, ENG.RejectedClaim)}
    for event in list(graph.subjects(RDF.type, exported.RecallEvent)):
        graph.add((event, RDF.type, REC.RecallEvent))
        for old, new in ((exported.sourceId, REC.recalledSource), (exported.revisionHash, REC.revisionHash),
                         (exported.reason, REC.recallReason), (PROV.endedAtTime, REC.triggeredAt)):
            graph.add((event, new, graph.value(event, old)))
        for position, engram in enumerate(sorted(graph.objects(event, exported.affectedEngram))):
            task = URIRef(f"{event}:task:{position}")
            graph.add((event, REC.affectedEngram, engram))
            graph.add((event, REC.queuesReverification, task))
            graph.add((task, RDF.type, REC.ReverificationTask))
            graph.add((task, REC.verifiesEngram, engram))
            graph.add((task, REC.recallStatus, status[engram]))
            if status[engram] == REC.RejectedAfterRecall:
                graph.add((task, REC.resultingRejectedClaim, claims[graph.value(engram, DCTERMS.identifier)]))
    return graph


def step(number: int, title: str) -> None:
    print(f"\n[{number}/7] {title}")


def check(label: str, passed: bool) -> None:
    print(f"  {'PASS' if passed else 'FAIL'}  {label}")
    if not passed:
        print("\nQUICKSTART FAILED")
        sys.exit(1)


def main() -> None:
    print("Recall Memory quickstart")
    extractor = SimpleQuoteExtractor()
    with SQLiteRecallStore() as store:
        reader = McpReader(store)

        step(1, "Ingest a policy, including one hallucinated claim")
        policy_results, derived_results = seed(store, extractor)
        for result in policy_results:
            print(f"  {'active  ' if result.accepted else 'rejected'}  {result.claim_id}"
                  + (f"  ({result.reason})" if result.reason else ""))
        check("4 grounded claims became active memories", sum(item.accepted for item in policy_results) == 4)
        claims = store.list_rejected_claims(TENANT)
        check("the hallucinated claim was stored as a RejectedClaim, not as a memory",
              [(item.claim_id, item.reason) for item in claims] == [("free-returns", "ungrounded_quote")]
              and store.get_engram(TENANT, "free-returns") is None)

        step(2, "Derive memories 2 and 3 hops from clause 1")
        print("  clause 1 -> refund-window -> refund-deadline-reply -> refund-reminder-email")
        print("  clause 1 -> receipt-required -> receipt-checklist")
        check("all 3 derived memories are active", all(item.accepted for item in derived_results))

        step(3, "Ask the MCP server for evidence")
        evidence = reader.evidence_for("refund-reminder-email")
        for record in (evidence, *evidence["ancestors"]):
            item = record["evidence"][0]
            print(f'  {record["id"]}: "{item["quote"]}" ({item["evidenceCheck"]["matchStatus"]})')
        check("evidence_for returned both ancestors", [item["depth"] for item in evidence["ancestors"]] == [1, 2])
        check("every citation matches the current source text", is_supported(evidence))
        try:
            reader.evidence_for("refund-window", token=reader.outsider_token)
            denied = False
        except ToolError as error:
            denied = "tenant" in str(error)
        check("AuthRegistry refused a bot from another tenant", denied)

        step(4, "Revise clause 1 and recall what depends on it")
        new_policy = POLICY.replace(CLAUSE, REVISED_CLAUSE)
        start = POLICY.index(CLAUSE)
        report = recall_source(store, TENANT, POLICY_ID, hash_text(new_policy), new_text=new_policy,
                               reason="refund window shortened", span_range=(start, start + len(CLAUSE)))
        print(f"  - {CLAUSE}\n  + {REVISED_CLAUSE}")
        print(f"  recalled: {', '.join(report.affected_engram_ids)}")
        check("every direct and derived memory of clause 1 was recalled",
              set(report.affected_engram_ids) == ids(store, "recalled") == AFFECTED and not report.truncated)
        check("unrelated memories from the same policy stayed active", ids(store, "active") == UNRELATED)
        status = reader.call("recall_status", source_id=POLICY_ID)
        check("recall_status reports 5 memories pending re-verification", status["pendingReverificationCount"] == 5)

        step(5, "Re-verify the recalled memories")
        results = reverify_pending(store, TENANT, extractor=extractor)
        for result in results:
            print(f"  {'restored' if result.restored else 'rejected'}  {result.engram_id}"
                  + (f"  ({result.reason})" if result.reason else ""))
        check("still-grounded memories were restored",
              {item.engram_id for item in results if item.restored} == RESTORED)
        recorded = {item.claim_id for item in store.list_rejected_claims(TENANT)} - {"free-returns"}
        check("invalidated memories were recorded as RejectedClaim", ids(store, "rejected") == recorded == REJECTED)
        migrations = {item.from_engram_id: item.to_engram_id for item in store.list_concept_migrations(TENANT)}
        check("ConceptMigration records cover the re-anchored memory and the 3 rejections",
              migrations == {"receipt-required": "receipt-required", **dict.fromkeys(REJECTED)})
        check("0 stale claims left: every active memory passes its live check",
              ids(store, "active") == UNRELATED | RESTORED and not stale_claims(store, reader))

        step(6, "Record OCEL 2.0 events and mine them")
        recorder = RecallOcelRecorder(TENANT)
        common = {"source_id": POLICY_ID, "revision_hash": report.revision_hash, "recall_id": report.recall_id,
                  "reason": report.reason}
        recorder.record("recall_triggered", engram_ids=report.affected_engram_ids, **common)
        for engram_id in report.affected_engram_ids:
            recorder.record("engram_recalled", engram_ids=[engram_id], **common)
        for result in results:
            recorder.record("engram_reverified" if result.restored else "engram_rejected_after_recall",
                            engram_ids=[result.engram_id], **common)
        mined = mine_ocel_log(recorder.to_log())
        print(f"  events: {mined.summary_dict()['activity_counts']}")
        variants = {item.sequence: item.count for item in mined.variants if item.object_type == "engram"}
        for sequence, count in variants.items():
            print(f"  {count} memories: {' -> '.join(sequence)}")
        check("the mined workflow shows 2 memories restored and 3 rejected", variants == {
            ("recall_triggered", "engram_recalled", "engram_reverified"): 2,
            ("recall_triggered", "engram_recalled", "engram_rejected_after_recall"): 3})

        step(7, "Validate the RDF export with SHACL")
        graph = to_recall_vocabulary(store.export_turtle(TENANT))
        print(f"  {len(graph)} triples")
        validation = validate_recall_graph(graph)
        if not validation.conforms:
            print(validation.report_text)
        check("the graph conforms to the Engram and Recall shapes", validation.conforms)
        event = next(graph.subjects(RDF.type, REC.RecallEvent))
        graph.remove((event, REC.recallReason, Literal(report.reason)))
        check("the shapes reject the same graph without its recall reason",
              not validate_recall_graph(graph).conforms)

    print("\nQUICKSTART PASSED: 5 recalled, 2 restored, 3 rejected, 2 untouched, 0 stale")


if __name__ == "__main__":
    main()
