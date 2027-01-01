# Recall Memory quickstart

Run the whole flow on a synthetic refund policy: ingest, derive, cite, recall, re-verify, mine and validate. It needs no network connection, model or API key once installed.

## Setup

You need Python 3.10 or newer and Git. Clone the repositories side by side:

```sh
mkdir recall-memory && cd recall-memory
for repo in docs memory-store mcp-server process-miner ontology; do
  git clone "https://github.com/grounded-memory/$repo.git"
done
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -e ./memory-store -e ./mcp-server -e ./process-miner -e ./ontology pytest
cd docs
```

If you already have an environment with these packages, activate it instead.

## Run

```sh
python examples/quickstart_recall.py
```

Each step prints its checks. The script stops with exit code 1 at the first failure, and ends with:

```text
QUICKSTART PASSED: 5 recalled, 2 restored, 3 rejected, 2 untouched, 0 stale
```

## What happens

Clause 1 of the policy changes from 30 days to 14 days. Two chains of memories depend on it:

```text
clause 1 ─┬─ refund-window ── refund-deadline-reply ── refund-reminder-email
          └─ receipt-required ── receipt-checklist
clause 2 ─── gift-cards
clause 3 ─── shipping-time
```

The derived memories quote the agent's own notes, not the policy. Only their derivation links lead back to clause 1.

1. **Ingest.** Four claims match the policy and become active. `free-returns` cites a sentence that is not there, so it is stored as a `RejectedClaim`.
2. **Derive.** Three memories are added, two and three hops from clause 1.
3. **Cite.** The MCP tool `evidence_for` returns a memory with its ancestors and checks every quote against the current text. A bot from another tenant is refused.
4. **Recall.** `recall_source` replaces clause 1 and recalls the five memories that depend on it. `gift-cards` and `shipping-time` stay active.
5. **Re-verify.** See the table. Memories whose evidence moved or failed also get a `ConceptMigration` record.
6. **Mine.** `RecallOcelRecorder` collects the events as OCEL 2.0, and the miner finds the two paths: restored and rejected.
7. **Validate.** The RDF export passes the Engram and Recall SHACL shapes. The script also removes a required field to show that the shapes reject it.

| Memory | Result | Why |
|---|---|---|
| `receipt-required` | restored | The receipt is still required |
| `receipt-checklist` | restored | Its quote and its parent both hold |
| `refund-window` | rejected | "within 30 days of purchase" is gone (`ungrounded_quote`) |
| `refund-deadline-reply` | rejected | Its parent was rejected (`inactive_parent`) |
| `refund-reminder-email` | rejected | Its parent was rejected (`inactive_parent`) |

## Use it in your code

```python
from grounded_memory_store import (ClaimInput, SimpleQuoteExtractor, SQLiteRecallStore,
                                   ingest_document, recall_source, reverify_pending)

extractor = SimpleQuoteExtractor()
with SQLiteRecallStore("recall.db") as store:
    ingest_document("acme", "policy", "Refunds within 30 days. Keep the receipt.", [
        ClaimInput("window", "Refunds take 30 days.", "policy", "within 30 days"),
        ClaimInput("receipt", "A receipt is needed.", "policy", "Keep the receipt"),
    ], extractor=extractor, store=store)

    recall_source(store, "acme", "policy", "rev-2", new_text="Refunds within 14 days. Keep the receipt.")
    for result in reverify_pending(store, "acme", extractor=extractor):
        print(result.engram_id, result.status)  # window rejected, receipt active
```

- **Retract:** omit `new_text`. The source, or the `span_range` you pass, can no longer support claims.
- **Limit the recall:** pass `span_range=(start, end)`, with offsets in the text stored before the call. When you also pass `new_text`, the range must cover everything that changed.
- **Revision IDs:** each `revision_hash` is applied once per source. Repeating it returns the first report.
- **Deep chains:** the default limit is 10 derivation hops. If `report.truncated` is true, recall again with a larger `max_depth` and a new `revision_hash`.
- **Retraction audit:** a retraction records a rejected claim for every recalled memory immediately, including those that re-verification later restores. Use the memory's status for the final result.

To serve the recall tools to agents, see the [mcp-server README](https://github.com/grounded-memory/mcp-server#recall-memory-tools). `StoreRecallBackend` in [the quickstart script](examples/quickstart_recall.py) shows how to serve `evidence_for` and `recall_status` from a `memory-store` database. Agents must check a memory's `status` as well as its citations, because a recalled memory can still have a matching quote.

## Test

```sh
python -m pytest -q
```

The tests run the quickstart and the [90-second demo](demo/DEMO-90S.md) as separate processes. For the limits of the current integration, see the [README](README.md#current-limits).
