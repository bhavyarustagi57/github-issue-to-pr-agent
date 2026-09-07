# Deterministic Issue-to-Context Engine

**Status:** Prompt 4.2 contract frozen and verified; integrated durably by Prompt 4.3 and consumed
unchanged by Prompt 5.3

**Strategy contract:** `issue-context-v1`

**Source contract:** `repository-index-v1`

## 1. Purpose and boundary

The context engine selects a small, explainable set of repository files likely to help solve one
canonical prepared GitHub issue. It runs before any model/provider boundary and consumes only the
typed deterministic index produced for the preparation's immutable base SHA.

Prompt 4.2 remains a reusable pure backend service: it does not create an AgentRun, perform its own
I/O, render UI, execute repository code, or call an LLM. Prompt 4.3 invokes that unchanged service
after exact-SHA indexing, persists its bounded artifact, and projects it through authenticated
canonical run reads/events and the analysis UI.

## 2. Inputs and binding validation

`PreparedIssueContext` contains only canonical server-owned preparation data:

- preparation and repository UUIDs;
- GitHub issue ID and number;
- bounded title, optional body, and labels;
- exact lowercase 40-character base SHA.

The service also requires a typed `RepositoryIndex`. Before ranking, it rejects any mismatch in
preparation ID, repository ID, or base SHA and rejects any source contract other than schema 1 /
`repository-index-v1`. The result records the source index version, status, and semantic digest.

Issue and repository data are evidence, never policy. Retrieval configuration is a separate frozen
server-owned object and cannot be supplied or changed by issue text.

## 3. Issue signal extraction

The engine applies Unicode NFKC normalization and case-insensitive deterministic matching. It
extracts bounded, sorted sets of:

- meaningful terms after a centralized common-word filter;
- identifiers, including camel-case identifiers used for exact symbol matching;
- explicit repository-like paths;
- explicit filenames and extensions;
- test, configuration, and manifest/package intent.

Each extracted collection is capped by `max_issue_terms` (default 64). No issue prose is executed,
interpreted as instructions, or copied into relevance explanations.

## 4. Direct ranking model

Weights live in the frozen `RetrievalWeights` contract. Contributions are additive, capped by the
number of signals retained for each category, and independently testable.

| Signal | Default contribution |
| --- | ---: |
| Exact repository-relative path | 1,000 |
| Exact filename | 700 |
| Exact indexed symbol/identifier | 500 each, at most 3 |
| Meaningful path/package term | 80 each, at most 3 path and 2 package terms |
| Indexed import/module term | 70 each, at most 3 |
| Explicit extension | 40 |
| Exact framework evidence from the index | 220 |
| Test/config/manifest role matching issue intent | 160 |
| Outgoing reference neighbor | 180 |
| Reverse-reference/dependent neighbor | 120 |
| Source/test counterpart | 240 |
| Same-package structural neighbor | 80 |

Only exact framework dependency evidence already present in `repository-index-v1` can contribute a
framework signal. Source-derived symbol/import/reference metadata provides deterministic content
signals without retaining or rescanning full blob text.

Candidates sort by descending integer score and then ascending repository-relative path. Signal
lists sort by descending contribution, signal kind, and value. These rules make ties stable.

## 5. Confidence and explanations

Default confidence thresholds are:

- `NONE`: score 0 structural fallback;
- `LOW`: score 1–299;
- `MEDIUM`: score 300–699;
- `HIGH`: score 700 or greater.

The normalized confidence score is `min(score / 700, 1)`, rounded to three decimals by default.
Thresholds are configuration, not issue-controlled values. Confidence describes strength of
deterministic evidence; it is not a probability or a correctness guarantee.

Every candidate carries typed principal signals and a concise template-generated explanation from
its strongest one or two signal categories. Explanations disclose evidence without chain-of-thought
or fabricated certainty.

## 6. Bounded one-hop expansion

After direct ranking, the engine expands only from the strongest direct seeds. It resolves relative
TypeScript/JavaScript imports against real indexed paths and adds:

- directly imported files;
- files that directly depend on a seed;
- deterministic source/test filename counterparts;
- bounded manifest/config or source/test neighbors within the same package.

Expansion is one hop only. It never recursively walks newly added candidates. Default bounds are 6
seeds, 4 neighbors per seed, 24 inspected expansion edges, and 1,000 relationship files. Cycles
therefore terminate without special mutable graph state. The artifact records seeds, relationships
considered, candidates added, expanded paths, and whether a bound was reached.

## 7. Context budget

Selection greedily visits the deterministic ranking and never exceeds any configured limit:

| Budget | Default |
| --- | ---: |
| Selected files | 12 |
| Selected bytes | 524,288 |
| Estimated tokens | 131,072 |
| Token approximation | `ceil(file_bytes / 4)`, minimum 1 |
| Ranked candidates retained | 100 |

The token estimate is explicitly an approximation; no provider tokenizer or provider dependency is
introduced. A candidate that does not fit is excluded and selection continues deterministically.
The result records considered/ranked/selected counts, exclusions, selected and remaining
file/byte/token budgets, and truncation.

## 8. Weak and partial evidence

If no direct evidence exists, at most three deterministic manifest/config/source structural
fallbacks are returned with `NONE` confidence. The artifact is `PARTIAL` with
`WEAK_ISSUE_EVIDENCE`; it never invents relevance.

Other stable partial reasons include:

- `SOURCE_INDEX_PARTIAL`;
- `CANDIDATE_LIMIT`;
- `EXPANSION_LIMIT`;
- `FILE_COUNT_BUDGET`;
- `BYTE_BUDGET`;
- `TOKEN_BUDGET`.

The source index's own exclusions and partial reasons remain in its separately identified artifact.

## 9. Output and repeatability

`ContextRetrievalArtifact` contains:

- preparation/repository/issue/base-SHA identity;
- issue-content digest and source-index version/status/digest;
- frozen retrieval configuration and extracted bounded signals;
- complete ranked candidates with rank, integer score, normalized confidence, reason, principal
  signals, expansion provenance, size estimate, and selection flag;
- ordered selected context items;
- budget, expansion, and duration statistics;
- `COMPLETE` or `PARTIAL` status and stable reason codes;
- SHA-256 semantic result digest.

The digest uses canonical sorted JSON over every semantic field and excludes only measured
duration. Identical issue, preparation, index, and configuration inputs therefore produce the same
ranking, selection, and digest. The pure service creates no durable rows. Prompt 4.3 owns
persistence and uses run/analysis versions and worker leases so retries cannot duplicate a run or
allow stale work to overwrite canonical state.

## 10. Security and unsupported behavior

- Issue text, paths, labels, symbols, imports, manifests, and filenames remain untrusted data.
- Output paths come only from the already validated source index.
- No target code, dependency, script, or command executes.
- No GitHub credential enters the contract, no GitHub permission changes, and no GitHub write exists.
- No source blob content is persisted or returned by this artifact.
- There is no LLM, embedding, pgvector, vector database, or semantic-search service.

The initial profile remains bounded Node.js TypeScript/JavaScript. Relative module resolution is a
pragmatic extension/index lookup, not Node's complete resolver. Source/test association uses direct
references and filename/package evidence, not a compiler or test-discovery runtime. Lexical and
structural retrieval can miss vocabulary-mismatched or semantic relationships. ADR-009 keeps vector
infrastructure deferred until measured fixture/release evidence demonstrates a need.

## 11. Prompt 5.3 planner consumption

The planner validates and consumes the persisted artifact by its exact `repository_index_digest`
and `result_digest`; it does not rerank mutable HEAD. Selected context paths seed the first bounded
model request, while full source remains available only through explicit indexed blob reads. The
same deterministic Phase 4 reference graph is exposed through a small public helper for the
read-only `lookup_repository_references` tool; ranking weights and results are unchanged.

Prompt 5.3 may read bounded UTF-8 source from the captured base SHA and persist a typed plan and
unapplied proposal. It does not add embeddings, broaden repository support, persist source in tool
audit rows, or execute any repository code. See [PLANNER.md](PLANNER.md).
