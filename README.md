# Recall Memory

**When a source document changes or is retracted, trace every derived agent memory and recall + re-verify it.**

Agents turn documents into memories, and memories into more memories. When a document is corrected, those memories usually stay in use. Recall Memory keeps the link from each memory to the exact quote behind it, so a change in the source reaches everything built on it, and nothing else.

Recall Memory is the unified product of the [grounded-memory](https://github.com/grounded-memory) organization. "Recall" means withdrawal here, as in a product recall.

1. **Ground.** A claim becomes a memory only if its quote is found in the source. Other claims are kept as rejected claims, with the reason.
2. **Recall.** A revision or retraction withdraws every memory that quotes the changed text, and every memory derived from those.
3. **Re-verify.** Each recalled memory is checked against the current text, then restored or rejected.

## Try it

With the packages installed ([setup](QUICKSTART.md#setup)), run from this repository:

```sh
python examples/quickstart_recall.py   # the full flow, with pass/fail checks
python demo/demo_90s.py                # the 90-second demo, paced for recording
python demo/demo_90s.py --fast         # the same demo without pauses
```

Both use synthetic data in memory, without a network connection or a model. The demo retracts one line of a refund policy:

| | Stale claims still active |
|---|---|
| Source retracted, no recall | 3 |
| After `recall_source` and re-verification | 0 |

It recalls 5 memories, restores 2 that the policy still supports, rejects 3, and leaves 2 unrelated memories untouched.

- [QUICKSTART.md](QUICKSTART.md): setup, a walkthrough and the API
- [demo/DEMO-90S.md](demo/DEMO-90S.md): narration and choreography for the demo video (Korean and English)

## Architecture

```mermaid
flowchart TB
  SRC["Source docs<br/>policies, notes, manuals"]
  OA["ontology-anything<br/>fact extraction"]
  EXT["extractor<br/>quote check, Engram Turtle"]

  subgraph STORE["memory-store"]
    ING["ingest.py<br/>ground each claim"]
    IDX["evidence_index.py<br/>source to derived memories"]
    REC["recall.py<br/>recall and re-verify"]
    ING --> IDX --> REC
  end

  subgraph ONT["ontology"]
    ENG["Engram v0.2.0<br/>vocabulary and SHACL"]
    RSH["Recall vocabulary<br/>and SHACL"]
  end

  subgraph MCP["mcp-server"]
    AUTH["AuthRegistry<br/>tenant, trust and tool scope"]
    TOOLS["recall_source, recall_status<br/>reverify, evidence_for"]
    CHECK["Read-time<br/>citation re-check"]
    AUTH --> TOOLS --> CHECK
  end

  AGENT["Agents"]
  PM["process-miner<br/>OCEL 2.0 recall events"]
  EVAL["eval<br/>RecallBench"]

  SRC --> OA --> EXT
  SRC -->|"text and claims"| ING
  EXT -.->|"adapter not built"| ING
  REC -->|"Turtle export"| ENG
  REC -->|"mapped in the quickstart"| RSH
  REC -->|"bridged in the quickstart"| AUTH
  AGENT <--> AUTH
  REC -->|"recorded by the caller"| PM
  REC -->|"measured directly"| EVAL
  PM -.->|"not used yet"| EVAL
```

Solid arrows work today. Dashed arrows are not connected yet.

### Current limits

- **Extractor input.** `extractor` writes Engram Turtle, while `ingest.py` takes claims with quotes. Nothing connects them yet, so you supply the claims.
- **Two stores.** The MCP server's `SQLiteRecallBackend` is separate from `SQLiteRecallStore` in `memory-store`. The quickstart connects them with a small bridge for the two read tools.
- **Recall scope over MCP.** The MCP `recall_source` tool recalls whole sources. Recalling one span needs the Python API in `memory-store`.
- **Two recall vocabularies.** `memory-store` exports recalls under `urn:recall-memory:vocab:`, and the `ontology` shapes check `rec:`. The quickstart maps one to the other. In the export a `ConceptMigration` is a `recall:` term; Engram v0.2.0 itself defines `eng:LazyMigration`, not `eng:ConceptMigration`.
- **Evaluation.** RecallBench runs `memory-store` on synthetic source changes and compares it with plain notes and no memory. Its cases follow the engine's own lineage rule and supply correct quotes and links, so a good score shows that the mechanism works as designed, not how it performs on real policies. It does not read the OCEL logs or test the MCP server.
- **Quotes, not meaning.** Re-verification checks that a quote is still in the source. It does not judge whether the quote supports the claim.

## Repositories

| Repository | Role |
|---|---|
| [docs](https://github.com/grounded-memory/docs) | Product docs, quickstart and demo (this repository) |
| [memory-store](https://github.com/grounded-memory/memory-store) | Core: grounded ingest, evidence index, recall, re-verification, Turtle export |
| [mcp-server](https://github.com/grounded-memory/mcp-server) | MCP tools for agents, with per-bot permissions and live citation checks |
| [ontology](https://github.com/grounded-memory/ontology) | Recall vocabulary and SHACL shapes on top of Engram v0.2.0 |
| [process-miner](https://github.com/grounded-memory/process-miner) | Records recall events as OCEL 2.0 and mines the workflow |
| [extractor](https://github.com/grounded-memory/extractor) | Converts Ontology Anything output to Engram Turtle and verifies its quotes |
| [eval](https://github.com/grounded-memory/eval) | RecallBench for source changes, and a harness that compares agents with and without memory |
| [ontology-anything](https://github.com/grounded-memory/ontology-anything) | Document extraction engine, based on [gogoymh/ontology-anything](https://github.com/gogoymh/ontology-anything) |
| [engram-ontology](https://github.com/Kairose-master/engram-ontology) (outside the organization) | Upstream Engram vocabulary, SHACL shapes and SQLite reference engine |

## Security

| Area | Protection | Where |
|---|---|---|
| Tenant boundary (R4) | Connections are bound to one tenant, and access to another tenant's rows is refused. A missing row and a foreign row give the same error. Promotion needs a passed evaluation of the same memory in the same tenant. | `engram-ontology` reference engine |
| Single writer (R4) | The MCP server is the authorized writer. CLI commands that change memory are refused unless an operator passes `--allow-direct-write` or sets `ENGRAM_ALLOW_DIRECT_CLI_WRITE=1`. | `engram-ontology` reference engine |
| Network exposure (R11) | HTTP and gRPC listen on `127.0.0.1` by default. Any non-loopback address needs both `OA_ALLOW_REMOTE=true` and `OA_AUTH_TOKEN`. | `ontology-anything` |
| Request authentication (R11) | With `OA_AUTH_TOKEN` set, every gRPC call and every HTTP route except `/healthz` needs the bearer token. Traffic is not encrypted, so use a TLS proxy on untrusted networks. | `ontology-anything` |
| Agent access | `AuthRegistry` limits each bot by tenant, trust level and tool. | `mcp-server` |

The R4 guards protect the reference engine, not `memory-store`, which scopes every query by the tenant ID its caller passes. Built-in MCP bots may use every tool, so set `allowed_tools` before you enable the recall tools.

## Design notes

- [design.md](design.md): target architecture and decisions from external feedback (Korean)
- [roadmap.md](roadmap.md): implementation and validation plan, starting with CSAT Korean question authoring (Korean)
- [research/ontology-anything.md](research/ontology-anything.md): notes on Ontology Anything and evidence-grounded extraction (Korean)

## License

Creative Commons Attribution 4.0 International (CC-BY-4.0). See [LICENSE](LICENSE).
