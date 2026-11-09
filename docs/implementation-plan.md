# ResearchPilot — Gap Analysis & Implementation Plan

**Status:** Planning only. No code changes made.
**Date:** November 2026
**Reference spec:** `researchpilot-project-spec.md`
**Constraint:** 100% free / open-source stack, CPU-only laptop (8 GB RAM), public demo must stay free.

---

## 0. How to use this document

1. Read Section 2 (current status) and Section 6 (gap analysis) to see what is actually done.
2. Confirm the decisions in Section 13 before starting Phase 0.
3. Implement phase by phase. Every file has **Action / What & why / Skip risk**.
4. Do not skip Phase 1B (evaluation). The spec is explicit: build the eval harness before fancy features.
5. Track progress by updating the checkboxes in Section 14.

---

## 1. Executive summary

| Question | Answer |
|---|---|
| Overall completion | **~7% of total project effort** |
| Week-1 scope completion | **~20%** (ingestion skeleton only) |
| Corpus ingested | **1 paper / 500 target** (`2305.14314`, 1,289 chunks) |
| Runnable product | **No** — no API server, no retrieval, no UI |
| Evaluation | **0%** — no golden set, no metrics, no baseline |
| CI/CD | **0%** — not even a git repository |
| Biggest technical debt | char-based 500-char chunking, no metadata, no section awareness, no resume/idempotency |
| Biggest license risk | PyMuPDF is **AGPL-3.0** (affects repo license choice) |
| Biggest hardware risk | 8 GB RAM + CPU-only; cannot self-host Langfuse (needs ~21.5 GB) or run 7B+ local models |
| Recommended LLM strategy | Free open-weight APIs (Groq primary) + local `llama3.2:1b` fallback only |

**Verdict:** the repository is a valid skeleton, not yet a project. The ingestion path proves the idea works, but almost everything that makes the project hire-worthy (retrieval quality, evaluation, agent, guardrails, tracing, CI, UI) is missing.

---

## 2. What is actually done (evidence-based audit)

### 2.1 Measured environment

| Item | Value | Implication |
|---|---|---|
| CPU | Intel i5-8365U, 4 cores / 8 threads | CPU inference only; small models |
| RAM | 8 GB | binding constraint; max 2–3 Python services |
| GPU | Intel UHD 620 (no CUDA) | no GPU embeddings/reranking |
| Disk | ~222 GB free on `D:` | enough for 500–2,000 PDFs |
| Python | 3.12.6 | fine (spec says 3.11+) |
| Node | 22.22.2 / npm 10.9.7 | fine for React |
| Ollama | installed, `llama3.2:1b` (1.3 GB) | router/fallback only, not synthesis |
| Docker | qdrant 1.12.0, redis 7, postgres 15 running | Langfuse NOT running |
| Git | **not a repository** | no version control, no CI possible |
| uv | not installed | optional; pip works |

### 2.2 Qdrant state

- Collection `arxiv_papers` exists, 384 dims, cosine, **1,289 points**.
- All points belong to a single paper: `2305.14314` (Llama 2).
- `indexed_vectors_count: 0` is **not a bug** — Qdrant only builds HNSW above its indexing threshold (20k points by default). Brute-force search still works.
- `payload_schema` is empty → no payload indexes → filtered search (year/author/paper) will be slow later.

### 2.3 Existing files — completeness

| File | Status | What works | What is missing / wrong |
|---|---|---|---|
| `pyproject.toml` | 30% | dependency list exists | `packages = []` means `pip install -e .` installs nothing; versions too loose; missing deps; `ragas`/`langfuse` in core; no ruff/pytest/mypy config |
| `.env` | 20% | service URLs | paid OpenAI/Anthropic placeholders; no free provider keys; no feature flags; no embedding/reranker config |
| `apps/api/config.py` | 60% | basic settings | old Pydantic v1 `class Config`; no `SecretStr`; no feature flags; no model names; env path depends on cwd |
| `pipelines/ingestion/parser.py` | 40% | PyMuPDF text per page, 50-char filter, SHA-256 helper | no column-aware extraction; no headings/sections; no title/authors/year; `total_pages` counts kept pages only |
| `pipelines/ingestion/chunker.py` | 35% | char splitting with overlap | 500 **chars** (~100 tokens) vs spec 600 tokens; page-scoped; no sections; inconsistent overlap; silent 1,000-chunk truncation |
| `pipelines/ingestion/embedder.py` | 50% | MiniLM 384d, normalized, batched | model reloaded per instance/paper; no device/thread/batch config; no ONNX; no shared singleton |
| `pipelines/ingestion/qdrant_store.py` | 45% | collection creation, hash ID, batched upsert | no payload indexes; no delete-by-paper; ID collision across papers; no versioning; no snapshot |
| `pipelines/ingestion/ingest.py` | 40% | end-to-end single paper | no metadata; no arXiv rate limiting/user-agent; no timeout/status check; no resume; no CLI; relative imports break direct execution |
| `infra/docker-compose.yml` | 40% | qdrant/redis/postgres/langfuse | Langfuse DB `langfuse` does not exist; Langfuse v3 needs ClickHouse/MinIO/Redis; `latest` tag; no healthchecks; no api/web services; no resource limits |
| `apps/mcp_server/` | 0% | empty package | everything |
| `apps/web/` | 0% | empty directory | everything |
| `evals/` | 0% | empty dirs | dataset, metrics, runner, gate |
| `docs/` | 2% | spec only | architecture, ADRs, ablations, limitations |
| `tests/` | 0% | — | all tests |
| `.github/workflows/` | 0% | — | all CI |

### 2.4 Correctness bugs found in existing code

1. **Cross-paper chunk collision** — point ID is `sha256(chunk_text)[:32]`. Identical text from two papers overwrites the same point, mixing payloads. Must hash `paper_id + chunk_hash`.
2. **Stale chunks never deleted** — changing chunk size leaves old points in the collection forever. Must delete by `paper_id` (or `pipeline_version`) before upsert.
3. **Chunking is ~5× too small** — 500 chars ≈ 100–120 tokens; the embedding model supports 512 tokens. This fragments context and hurts retrieval.
4. **Page-scoped chunks** — a chunk can never span a section boundary; metadata has no `section`, so comparison and citation quality suffer.
5. **Two-column PDFs** — `page.get_text()` interleaves columns on many arXiv papers. The spec explicitly flags this. Must use block/column sorting.
6. **arXiv etiquette** — no `User-Agent`, no 3-second delay, no retry. Risk of 403/429 blocks.
7. **Download validation** — `requests.get()` without `raise_for_status()` can write an HTML error page as `2305.14314.pdf`.
8. **No resume** — a 500-paper run that crashes at paper 400 restarts from zero.
9. **`apps/__init__.py` missing** — `from apps.api...` imports fail. Package is not installable.
10. **No `.gitignore` / no git** — `.env` and PDFs are at risk of being committed.
11. **Docker Compose Langfuse is broken** — DB and required services are missing.
12. **Version mismatch** — qdrant-client 1.20 against server 1.12, with `check_compatibility=False` hiding it.
13. **`requests` used but not declared** in `pyproject.toml`.
14. **`chunk_index` resets per page** — not globally unique; citation IDs are ambiguous.

---

## 3. Non-negotiable constraints and their consequences

| Constraint | Consequence |
|---|---|
| 8 GB RAM, no GPU | No local 7B+ model. No self-hosted Langfuse. No Docling-by-default. Run one heavy model at a time. |
| Free only | Free API tiers have hard token caps. Judge calls must be cached and sampled. CI eval must be deterministic-first. |
| End-to-end open source | Prefer OSI licenses. PyMuPDF (AGPL) forces an AGPL repo or a parser swap. Hosted free APIs are allowed only with open-weight models. |
| Windows laptop | Provide PowerShell scripts. Avoid Make-only workflows. |
| Public demo | Must fit free hosting: HF Spaces CPU + small baked index, or Qdrant Cloud free tier. |

### 3.1 Memory budget (worst case)

| Component | RAM |
|---|---|
| Windows 11 + browser + editor | 2.5–3.5 GB |
| Docker Desktop + Qdrant | 1.5–2.0 GB |
| FastAPI + Python + torch + bge-small | 1.2–1.8 GB |
| MiniLM reranker | +0.2 GB |
| Ollama `llama3.2:1b` (only when loaded) | +1.5 GB |
| Postgres + Redis | +0.3 GB |
| **Total if everything runs** | **7.2–9.3 GB → swap/OOM** |

**Rule:** never run Qdrant + Postgres + Redis + Ollama + reranker + browser simultaneously. Recommended default: Docker only for Qdrant; SQLite for sessions and BM25; Ollama unloaded (`keep_alive=0`).

---

## 4. Recommended free / open-source stack

| Layer | Choice | License | Cost | Why it fits this laptop |
|---|---|---|---|---|
| LLM inference | **Groq free tier** (`openai/gpt-oss-120b`, `gpt-oss-20b`, `qwen/qwen3.8-27b`) | open-weight models | free: 30 RPM, 1K RPD, 8K TPM, 200K TPD | no GPU needed; fast |
| LLM fallback | Cerebras free / GitHub Models / OpenRouter `:free` | open-weight models | free tiers | avoids single-provider 429 |
| Offline fallback | Ollama `llama3.2:1b` | Llama license (not OSI) | free | router/rewrite/emergency only |
| Gateway | LiteLLM | MIT | free | provider-agnostic, retries, fallbacks |
| Embeddings | `BAAI/bge-small-en-v1.5` (384d, 33M) | MIT | free | ~0.13 GB, CPU-friendly |
| Reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2` (22M) | Apache-2.0 | free | ~0.09 GB, fast on CPU |
| Vector DB | Qdrant | Apache-2.0 | free local; Cloud free tier ~1 GB | filters + snapshots |
| Sparse retrieval | **SQLite FTS5 BM25** | SQLite public domain | free | zero extra service, disk-based, low RAM |
| Orchestration | LangGraph | MIT | free | explicit state machine |
| API | FastAPI + sse-starlette | MIT/BSD | free | async + SSE |
| Sessions / eval runs | SQLite (`aiosqlite`) default; Postgres optional | MIT/BSD | free | saves ~200 MB |
| Semantic cache | SQLite + NumPy (Redis optional) | MIT | free | one less service |
| Evaluation | custom metrics + optional RAGAS | Apache-2.0 | free | deterministic metrics cost 0 tokens |
| Tracing | **Langfuse Cloud Hobby** (50k units/mo) + JSONL fallback | MIT core | free | self-host needs ~21.5 GB RAM (confirmed) |
| MCP | official `mcp` Python SDK | MIT | free | stdio + streamable HTTP |
| Frontend | React + Vite + TypeScript + Tailwind + Recharts | MIT | free | light, fast build |
| CI/CD | GitHub Actions | free for public repos | free | eval gate |
| API deploy | Hugging Face Spaces (Docker, CPU) | free | free | 2 vCPU / 16 GB, sleeps when idle |
| Web deploy | Vercel / Netlify / Cloudflare Pages | free | free | static |
| Demo index | Qdrant Cloud free tier or baked local-mode snapshot | Apache-2.0 | free | avoid 500-PDF rebuild on Space |
| Fine-tuning (stretch) | Google Colab free T4 | free | free | not possible locally |
| Parsing | **Decision needed:** PyMuPDF (AGPL-3.0) vs pdfplumber/pypdf (MIT) | see §12.1 | free | license compatibility |

**Removed from the stack (deliberately):** self-hosted Langfuse, Kafka, Celery, Kubernetes, Prometheus/Grafana, Redis as a hard dependency, Docling as default parser. Each adds RAM/ops without adding portfolio value at this scale.

---

## 5. Target repository tree

```
research-pilot/
├── .github/workflows/            # GitHub ONLY reads here (spec's infra/github-actions is wrong)
│   ├── ci.yml
│   └── eval.yml
├── .gitignore                    # NEW
├── .env.example                  # NEW
├── LICENSE                       # NEW
├── README.md                     # NEW
├── pyproject.toml                # UPDATE
├── apps/
│   ├── __init__.py               # NEW (missing today)
│   ├── api/
│   │   ├── main.py               # NEW
│   │   ├── config.py             # UPDATE
│   │   ├── schemas.py            # NEW
│   │   ├── deps.py               # NEW
│   │   ├── routers/              # health, ask, papers, evals, admin
│   │   ├── agents/               # state, graph, nodes, tools, budgets
│   │   ├── retrieval/            # embeddings, qdrant, bm25, fusion, rerank, rewrite, pipeline
│   │   ├── guardrails/           # input, output, injection, pii
│   │   ├── verification/         # verifier
│   │   ├── llm/                  # gateway, routing, prompts loader
│   │   ├── prompts/v1/           # versioned .md prompts + manifest
│   │   ├── db/                   # session, models, repository
│   │   ├── cache/                # semantic cache
│   │   └── observability/        # tracing, metrics, logging
│   ├── mcp_server/               # server.py, tools.py
│   └── web/                      # Vite React app
├── pipelines/ingestion/          # arxiv_client, parser, quality, chunker, embedder,
│                                 # qdrant_store, bm25_index, manifest, pipeline, cli
├── evals/
│   ├── datasets/                 # golden_v1.jsonl, schema.md, seed_questions.py
│   ├── metrics/                  # retrieval.py, generation.py, judge.py
│   ├── configs/                  # dense.yaml, hybrid.yaml, hybrid_rerank.yaml
│   ├── fixtures/                 # mini_corpus.jsonl (CI)
│   ├── baselines/                # baseline_*.json
│   ├── run_eval.py
│   └── ci_gate.py
├── infra/
│   ├── docker-compose.yml        # UPDATE
│   ├── Dockerfile.api            # NEW
│   └── Dockerfile.web            # NEW
├── scripts/                      # dev.ps1, ingest.ps1, eval.ps1, smoke.ps1
├── tests/                        # unit + integration
├── data/                         # gitignored: papers/, indexes/, manifests
└── docs/
    ├── architecture.md
    ├── decisions.md
    ├── evaluation.md
    ├── ablations.md
    ├── deployment.md
    ├── security.md
    ├── limitations.md
    └── implementation-plan.md    # this file
```

**Important:** GitHub Actions workflows must live in `.github/workflows/`. Files in `infra/github-actions/` are never executed. This is a spec bug that would silently cost a week.

---

## 6. Gap analysis vs spec

### 6.1 Feature checklist (spec §2)

| # | Feature | Status |
|---|---|---|
| 1 | Cited Q&A (paper + page + chunk) | ✗ |
| 2 | Agentic research mode (planner, sub-questions, live arXiv fetch) | ✗ |
| 3 | Paper comparison as validated JSON | ✗ |
| 4 | Self-verification / groundedness / "I don't know" | ✗ |
| 5 | Streaming UI + citations + trace viewer | ✗ |
| 6 | Eval dashboard + ablations | ✗ |
| 7 | Admin ingestion with content-hash re-indexing | partial (single-paper script, hash not safe) |

### 6.2 Component scorecard

| Component | Spec § | Weight | Done | Evidence |
|---|---:|---:|---:|---|
| Ingestion | 4.1 | 12% | 35% | one paper, 1,289 chunks |
| Retrieval | 4.2 | 14% | 0% | no search code |
| Generation | 4.3 | 10% | 0% | no LLM gateway, no prompts |
| Agent + MCP | 4.4 | 14% | 0% | empty packages |
| Guardrails + verification | 4.5 | 10% | 0% | empty package |
| Evaluation | 4.6 | 14% | 0% | empty dirs |
| Observability + cache | 4.7 | 8% | 3% | compose entries only, Langfuse broken |
| Serving + deployment | 4.8 | 8% | 5% | config + partial compose |
| Frontend | 4.8 | 5% | 0% | empty |
| Infra + CI/CD | 4.8 | 3% | 10% | compose skeleton |
| Docs + tests | 4.9/§11 | 2% | 1% | spec only |
| **Total** | | **100%** | **≈7%** | |

### 6.3 Week-1 checklist (spec §8)

| Week-1 task | Status |
|---|---|
| Ingest ~500 papers | 0.2% (1 paper) |
| Baseline dense-only RAG | 0% |
| FastAPI `/ask` | 0% |
| Golden dataset | 0% |
| Eval harness + baseline scores | 0% |

**Week 1 is roughly 20% complete.**

### 6.4 Definition of done (spec §11)

| Item | Status |
|---|---|
| Public demo + video | ✗ |
| README with architecture + <5 command setup | ✗ |
| Eval suite + ablation table | ✗ |
| CI with eval gate | ✗ |
| Tracing screenshots | ✗ |
| Documented limitations | ✗ |

---

## 7. Phase 0 — Repository hygiene and unblocking (0.5 day)

**Goal:** make the project installable, runnable, licensable, and version-controlled.

| File | Action | What & why | Skip risk |
|---|---|---|---|
| `.gitignore` | NEW | Ignore `.env`, `data/papers/`, `data/indexes/`, `*.pdf`, `__pycache__`, `.venv`, `node_modules/`, `logs/`, `*.sqlite`, `evals/results/` | Secrets and copyrighted PDFs get committed; repo becomes gigabytes; accidental key leak |
| `LICENSE` | NEW | MIT (if parser swapped) or AGPL-3.0 (if keeping PyMuPDF). Decide in §13 | License violation; recruiters/companies cannot reuse; AGPL/MIT mismatch |
| `README.md` | NEW (skeleton) | Pitch, architecture, quickstart placeholder, status table | No entry point; project looks abandoned |
| `.env.example` | NEW | All variables with safe placeholders, free provider keys, feature flags | New machine cannot start; users copy real keys by mistake |
| `.env` | UPDATE | Remove OpenAI/Anthropic paid placeholders; add `GROQ_API_KEY`, model names, `EMBEDDING_MODEL`, `RERANKER_MODEL`, `QDRANT_MODE`, `DATABASE_URL=sqlite+aiosqlite:///./data/app.db`, `ENABLE_TRACING`, `ENABLE_CACHE` | Accidental billing; app fails without paid key; wrong embedding dims |
| `pyproject.toml` | UPDATE | Fix `[tool.setuptools.packages.find]` include `apps*`, `pipelines*`, `evals*`; add `apps/__init__.py`; pin upper bounds; move `ragas`/`langfuse` to extras; drop full `langchain`/`langchain-community` if unused; add `sse-starlette`, `tenacity`, `orjson`, `aiosqlite`, `tiktoken`, `numpy`, `mcp`, `slowapi`; add ruff/pytest/mypy config | `pip install -e .` installs nothing (true today); imports fail; dependency drift breaks the build |
| `apps/__init__.py` | NEW | Make `apps` a package | `from apps.api...` fails everywhere |
| `apps/api/config.py` | UPDATE | Pydantic Settings v2 (`SettingsConfigDict`), `SecretStr`, absolute env path, feature flags, model IDs, validation of dims | App crashes at import without OpenAI key; wrong env file loaded |
| `infra/docker-compose.yml` | UPDATE | Add `profiles: [core]` / `[full]`; healthchecks; pin image tags; remove/optional Langfuse; add `api` service; mem limits; fix or delete broken Langfuse block | `docker compose up` fails (missing DB/ClickHouse); OOM; non-reproducible builds |
| `scripts/smoke.ps1` | NEW | Parse the existing PDF → chunk → embed 5 chunks → search Qdrant → print top-1 | You cannot tell whether the environment works |
| Git | INIT | `git init`, first commit, GitHub remote | No history, no CI, no portfolio evidence |

**Exit criteria:** `pip install -e ".[dev]"` succeeds; `scripts/smoke.ps1` returns a relevant chunk; `git log` has one clean commit.

---

## 8. Phase 1 — Ingestion v2 + evaluation first + minimal RAG (Week 1, 6–8 days)

### 8.1 Ingestion v2

**Corpus strategy:** choose **5 topic clusters × 100 papers** (RAG, LoRA/QLoRA, agents, evaluation, embeddings) rather than 500 random papers. This makes comparison and multi-hop questions answerable and aligns with interview topics.

| File | Action | What & why | Skip risk |
|---|---|---|---|
| `pipelines/ingestion/arxiv_client.py` | NEW | Batch metadata via arXiv API (100 IDs/request), `User-Agent`, 3 s delay, exponential backoff; stream PDF with timeout, `raise_for_status`, content-type check, SHA-256; capture title, authors, year, categories, license | 403/429 blocks; corrupt PDFs; missing metadata means no filtering or proper citations |
| `pipelines/ingestion/parser.py` | UPDATE | `get_text("dict")` with block/column ordering; heading detection by font size/bold + regex; section tree; page spans; drop references/appendix; fix `total_pages`; per-page quality score; optional pdfplumber/Docling fallback | Two-column text is interleaved → garbage context → hallucinated answers and meaningless evals |
| `pipelines/ingestion/quality.py` | NEW | Alpha ratio, repetition, min tokens, equation density, header/footer removal, boilerplate detection | Garbage chunks poison the index; retrieval precision collapses |
| `pipelines/ingestion/chunker.py` | UPDATE | Token-based **450 tokens / 60 overlap** (`tiktoken`), section-aware, sentence boundaries, page start/end, global `chunk_index`, `chunk_hash`, metadata passthrough; remove silent 1,000 cap | Context too fragmented; spec's 400–600 token requirement unmet; recall and faithfulness suffer |
| `pipelines/ingestion/embedder.py` | UPDATE | Singleton model cache, `device="cpu"`, `torch.set_num_threads(4)`, batch 16–32, normalize, optional ONNX/optimum, read dim from model | Model reloads per paper (10× slower); OOM; 500-paper ingestion takes days |
| `pipelines/ingestion/qdrant_store.py` | UPDATE | Payload indexes (`paper_id`, `year`, `authors`, `section`, `license`); delete-by-`paper_id` before upsert; ID = hash(`paper_id + chunk_hash`); batch upsert; recreate on dim change; snapshot export | Stale/duplicate chunks; cross-paper collisions; wrong citations; slow filters |
| `pipelines/ingestion/manifest.py` | NEW | SQLite manifest: `arxiv_id, status, pdf_sha256, pages, chunks, pipeline_version, error, timestamps`; resume + retry | A crash at paper 400 restarts everything; no observability into failures |
| `pipelines/ingestion/bm25_index.py` | NEW | SQLite **FTS5** table, insert/update chunks, `bm25()` ranking, metadata filters | No exact-term matching; acronyms like QLoRA, RAG, MMLU are missed (a core spec feature) |
| `pipelines/ingestion/pipeline.py` | NEW | Orchestrator: download → parse → quality → chunk → embed → upsert → manifest → FTS; per-paper error isolation | Logic duplicated across scripts/API/MCP; hard to test |
| `pipelines/ingestion/cli.py` | NEW | `python -m pipelines.ingestion.cli --ids ... --file ... --query ... --limit 500 --resume --rebuild-fts` | Batch ingestion is manual and error-prone |
| `pipelines/ingestion/ingest.py` | UPDATE/DEPRECATE | Thin wrapper only; fix relative-import direct-run failure | Confusing duplicate entry points |
| `pipelines/ingestion/settings.py` | NEW | Ingestion-specific settings (env-driven) | Import cycle between API and pipelines |
| `tests/unit/test_chunker.py` | NEW | Token counts, overlap, section boundaries, page spans | Regressions go unnoticed |
| `tests/unit/test_parser.py` | NEW | Two-column fixture, heading detection, empty pages | Parser quality silently degrades |
| `tests/unit/test_quality.py` | NEW | Good vs garbage chunks | Junk enters the index |
| `data/arxiv_ids.txt` | NEW | 500 seed IDs from the 5 clusters | Random corpus; eval questions unanswerable |

**Acceptance:** 500 papers, ≥95% success, 60k–120k chunks, ingestion resumable, re-running one paper does not duplicate points, FTS query works.

### 8.2 Evaluation harness (build before features)

| File | Action | What & why | Skip risk |
|---|---|---|---|
| `evals/datasets/schema.md` | NEW | Fields: `id, question, type, gold_paper_ids, gold_chunk_ids, reference_answer, answerable, difficulty, notes` | Inconsistent dataset; metrics not comparable |
| `evals/datasets/golden_v1.jsonl` | NEW | **80 questions**: 30 factual, 20 multi-hop, 15 comparison, 15 unanswerable; manually reviewed | No baseline; cannot prove any improvement; resume bullets become guesses |
| `evals/datasets/seed_questions.py` | NEW | Generate candidate questions from chunks with a free LLM, dedupe, export draft | Manual authoring is slow and biased |
| `evals/metrics/retrieval.py` | NEW | Recall@k, MRR, nDCG@k, hit rate, per-type breakdown | Cannot tune retrieval; ablations impossible |
| `evals/metrics/generation.py` | NEW | Faithfulness, answer relevance, citation precision/recall, refusal accuracy | No guard against hallucination regressions |
| `evals/metrics/judge.py` | NEW | LiteLLM judge, temp 0, fixed prompt, JSON schema, retries, SQLite cache, token cap | Nondeterministic results; free quota burned on repeated judging |
| `evals/run_eval.py` | NEW | CLI: `--suite retrieval|generation|all`, `--config dense|hybrid|rerank`, `--limit`, `--out` | Ad-hoc measurements; no reproducibility |
| `evals/configs/*.yaml` | NEW | Dense, hybrid, hybrid+rerank, chunk-size variants | Config drift between runs |
| `evals/baselines/baseline_dense_v1.json` | NEW (generated) | First real numbers | No reference point for CI |
| `evals/ci_gate.py` | NEW | Compare to baseline; thresholds; non-zero exit | Silent quality regressions |
| `evals/fixtures/mini_corpus.jsonl` | NEW | 20 papers with chunks + vectors for CI (~10 MB) | CI would need to ingest 500 PDFs (too slow) |
| `evals/judge_calibration.md` | NEW | 30 human-labeled items; agreement rate | Judge is unvalidated and may be wrong |
| `docs/evaluation.md` | NEW | Protocol, metrics, judge calibration, limitations | Results are not defensible |

**Acceptance:** `python evals/run_eval.py --suite retrieval --config dense` produces Recall@5/MRR/nDCG; baseline JSON committed; judge agreement ≥80% on 30 items.

### 8.3 Minimal API (dense-only)

| File | Action | What & why | Skip risk |
|---|---|---|---|
| `apps/api/main.py` | NEW | FastAPI app factory, lifespan, CORS, exception handlers, router mount, `/health`, `/ready` | Nothing runs |
| `apps/api/schemas.py` | NEW | `AskRequest`, `Answer`, `Claim`, `Citation`, `StreamEvent`, `CompareRequest`, `EvalSummary` | Untyped contracts; structured output unvalidated |
| `apps/api/deps.py` | NEW | DI for settings, retriever, LLM, cache | Untestable endpoints |
| `apps/api/routers/health.py` | NEW | Liveness/readiness incl. Qdrant + DB checks | Deploy without health signal |
| `apps/api/routers/ask.py` | NEW | `POST /ask` JSON + SSE; dense top-k; citations; refusal | No product |
| `apps/api/routers/papers.py` | NEW | List/get papers, admin ingest trigger (auth) | No citation UI data; no admin |
| `apps/api/llm/gateway.py` | NEW | LiteLLM wrapper: routing (small=router/rewrite, strong=synthesis, judge=separate), retries, timeout, fallback chain Groq→Cerebras/OpenRouter→Ollama, token/cost accounting, JSON validation | One 429 kills the app; no cost tracking; provider lock-in |
| `apps/api/prompts/loader.py` | NEW | Load versioned `.md` prompts, hash, render, validate variables | Prompt drift; eval results not reproducible |
| `apps/api/prompts/v1/*.md` | NEW | `system_answer`, `rewrite`, `router`, `planner`, `verify`, `compare`, `judge` | Inline prompts untestable and unversioned |
| `apps/api/retrieval/embeddings.py` | NEW | Same model as ingestion; bge query prefix; query cache | Query/document mismatch destroys recall |
| `apps/api/retrieval/qdrant.py` | NEW | Search with filters, payload, top-k, dim check | — |
| `apps/api/retrieval/types.py` | NEW | `RetrievedChunk` dataclass | Inconsistent metadata |
| `apps/api/retrieval/pipeline.py` | NEW | `retrieve(query, filters, top_k)`; dense v1, hybrid later | Duplicated logic |
| `apps/api/db/session.py` | NEW | Async engine: SQLite default, Postgres optional | No persistence |
| `apps/api/db/models.py` | NEW | Session, Message, QueryLog, EvalRun, Feedback | No history or dashboard |
| `apps/api/db/repository.py` | NEW | CRUD helpers | SQL scattered everywhere |
| `apps/api/observability/logging.py` | NEW | JSON logs + request ID | Impossible to debug |
| `scripts/ingest.ps1`, `scripts/dev.ps1` | NEW | One-command workflows | Manual command errors |

**Acceptance:** `POST /ask` returns a cited answer from the 500-paper index; `/health` is green; p95 latency <5 s on CPU.

**Resource note:** 500 papers × ~200 chunks = ~100k chunks; bge-small CPU ≈ 30–50 chunks/s → 35–60 minutes of embedding. Disk ≈ 150 MB vectors + 200 MB FTS.

---

## 9. Phase 2 — Retrieval quality, generation, streaming UI (Week 2, 6–8 days)

| File | Action | What & why | Skip risk |
|---|---|---|---|
| `apps/api/retrieval/bm25.py` | NEW | Query SQLite FTS5 with filters; map to `RetrievedChunk` | No hybrid search |
| `apps/api/retrieval/fusion.py` | NEW | Reciprocal Rank Fusion (k=60), optional weights | Naive score blending is miscalibrated and worse than dense-only |
| `apps/api/retrieval/reranker.py` | NEW | CrossEncoder singleton, top-30 → top-5, thread cap, timeout fallback to RRF order | Precision stays mediocre; or latency explodes without fallback |
| `apps/api/retrieval/rewrite.py` | NEW | Standalone query rewrite with chat history + cache | Follow-ups ("what about its limitations?") fail |
| `apps/api/retrieval/diversity.py` | NEW | MMR / max 2 chunks per paper | Near-duplicate top-k wastes context |
| `apps/api/retrieval/pipeline.py` | UPDATE | dense → BM25 → RRF → rerank → filters → timings | — |
| `apps/api/routers/ask.py` | UPDATE | SSE token streaming, structured answer, citation IDs | No streaming UX |
| `apps/api/routers/compare.py` | NEW | Comparison endpoint returning validated table JSON | Feature #3 missing |
| `apps/api/prompts/v1/compare.md` | NEW | Comparison extraction prompt | Invalid/unsupported tables |
| `apps/web/package.json`, `vite.config.ts`, `tsconfig.json`, `index.html`, Tailwind configs | NEW | React + Vite + TS + Tailwind scaffold | No UI |
| `apps/web/src/main.tsx`, `App.tsx`, `styles.css` | NEW | App shell, routing | — |
| `apps/web/src/api/client.ts` | NEW | Typed fetch + SSE parser | Fragile ad-hoc fetching |
| `apps/web/src/hooks/useStream.ts` | NEW | Streaming state machine | Duplicated logic in components |
| `apps/web/src/components/ChatWindow.tsx`, `MessageBubble.tsx` | NEW | Chat UI with markdown rendering | — |
| `apps/web/src/components/CitationPanel.tsx`, `SourceCard.tsx` | NEW | Click citation → paper/page/chunk | Core differentiator missing |
| `apps/web/src/components/IngestForm.tsx` | NEW | Admin add-by-arXiv-ID | Feature #7 UI |
| `apps/web/src/types.ts` | NEW | Shared API types | Drift between API and UI |
| `evals/run_eval.py` | UPDATE | Config-driven runs, ablation output | No ablation table |
| `evals/baselines/baseline_hybrid_v1.json` | NEW | Hybrid numbers | No comparison |
| `docs/ablations.md` | UPDATE | Real table + analysis | Resume claims unsupported |
| `docs/decisions.md` | UPDATE | ADRs: RRF, reranker, chunk size, FTS5, SQLite | No engineering rationale |

**Ablation matrix (keep it small):**

| Config | Questions | Metrics |
|---|---|---|
| Dense top-5 | 80 | Recall@5, MRR, nDCG@10 |
| + BM25 + RRF | 80 | same |
| + reranker | 80 | same + latency |
| Chunk 300 / 450 / 600 tokens | 40 | Recall@5, faithfulness |
| Embedding small vs base (optional) | 40 | Recall@5, latency |

**Acceptance:** measured improvement over dense baseline; UI streams tokens; citation click opens the exact paper page; numbers written in `docs/ablations.md`.

---

## 10. Phase 3 — Agent, MCP, guardrails (Week 3, 6–8 days)

| File | Action | What & why | Skip risk |
|---|---|---|---|
| `apps/api/agents/state.py` | NEW | `TypedDict`: messages, sub-questions, evidence, steps, budgets, trace | Ad-hoc dict state; unreproducible agent |
| `apps/api/agents/nodes.py` | NEW | router, planner, retrieve, grade_evidence, fetch_new, synthesize, verify, repair | Opaque loop; cannot debug |
| `apps/api/agents/graph.py` | NEW | LangGraph `StateGraph`, conditional edges, recursion limit, checkpointer | Agent loops forever or loses state |
| `apps/api/agents/budgets.py` | NEW | Max steps/tokens/time; loop detection (query hash) | Runaway cost; free quota exhaustion |
| `apps/api/agents/tools.py` | NEW | `search_corpus`, `fetch_arxiv`, `calculator`; Pydantic schemas; output size caps | Junk tool output poisons the model; injection surface |
| `apps/api/routers/ask.py` | UPDATE | `mode=simple|research|compare`; agent streaming events | No agentic research mode |
| `apps/mcp_server/server.py` | NEW | MCP server (stdio + streamable HTTP) reusing retrieval/tools | MCP skill missing (spec highlight) |
| `apps/mcp_server/tools.py` | NEW | Tool wrappers with validation and limits | Duplicated logic; unsafe tools |
| `apps/mcp_server/README.md` | NEW | Client config example (Claude Desktop/other MCP clients) | Nobody can reuse it |
| `apps/api/guardrails/input.py` | NEW | Length/encoding checks, injection heuristics, PII regex, optional prompt-guard API | Prompt injection; abuse |
| `apps/api/guardrails/injection.py` | NEW | Delimiter wrapping, untrusted-data markers, retrieved-text screening | Indirect injection from PDFs |
| `apps/api/guardrails/output.py` | NEW | Citation existence, quote support, refusal threshold | Fake citations; unsupported claims |
| `apps/api/verification/verifier.py` | NEW | Claim-level deterministic checks + sampled LLM judge; one repair attempt | Hallucinations ship to users |
| `tests/test_injection.py` | NEW | 20 attack cases; blocked/total metric | No evidence of safety |
| `docs/security.md` | NEW | Threat model + results | Safety claims unverifiable |
| `evals/datasets/unanswerable.jsonl` | UPDATE | Ensure ≥15 unanswerable items | Model never learns to say "I don't know" |

**Acceptance:** research mode handles a 3-sub-question comparison; every claim has a valid citation; ≥90% of injection tests blocked; unanswerable refusal accuracy ≥80%.

**Cost guard:** free Groq tier allows 8K TPM. A research query with 5 chunks ≈ 3K tokens. Do not exceed 2 LLM calls per sub-question; use the 20B model for routing/rewrite.

---

## 11. Phase 4 — Observability, cache, CI/CD, deployment (Week 4, 5–7 days)

| File | Action | What & why | Skip risk |
|---|---|---|---|
| `apps/api/observability/tracing.py` | NEW | Langfuse SDK v3 wrapper, `@observe`, sampling, PII redaction, no-op when disabled | No traces for the portfolio; 50k-unit cap blown |
| `apps/api/observability/metrics.py` | NEW | p50/p95 latency, cost/query, cache hit rate, groundedness trend; persist to DB; `/metrics/summary` | No dashboard data |
| `apps/api/cache/semantic.py` | NEW | SQLite query-embedding cache; threshold 0.93; TTL 24h; verified answers only | Repeated queries burn quota; wrong cache hits if threshold too low |
| `apps/api/routers/evals.py` | NEW | Eval run summaries for dashboard | No dashboard |
| `apps/web/src/components/TraceViewer.tsx` | NEW | Show agent steps from trace events | Feature #5 incomplete |
| `apps/web/src/components/EvalDashboard.tsx` | NEW | Recharts: scores per release, ablations | Feature #6 missing |
| `.github/workflows/ci.yml` | NEW | ruff + mypy + pytest + web build | No quality gate |
| `.github/workflows/eval.yml` | NEW | Retrieval eval on `mini_corpus` + gate; concurrency; 15-min timeout | No eval gate (a core resume bullet) |
| `infra/Dockerfile.api` | NEW | Python 3.12-slim, non-root, CPU torch | No reproducible deploy |
| `infra/Dockerfile.web` | NEW | Multi-stage Vite build + nginx | Same |
| `infra/docker-compose.yml` | UPDATE | `core` profile (qdrant) and `app` profile (api+web); healthchecks; mem limits | Local stack OOM |
| `docs/deployment.md` | NEW | HF Spaces + Vercel + Qdrant Cloud + Langfuse Cloud + Neon/Upstash | Deployment is guesswork |
| `README.md` | UPDATE | Final pitch, diagram, quickstart, results, limitations | Not portfolio-ready |
| `docs/limitations.md` | NEW | Failure cases, corpus limits, judge bias | Honesty requirement |
| `scripts/demo.py` | NEW | Scripted 5-query demo + trace capture | Demo video takes hours |

### 11.1 Free deployment architecture (recommended)

```
Vercel (free)  ──►  Hugging Face Space (free CPU, Docker)
                        │
                        ├── Qdrant local mode (baked 100-paper index)
                        ├── SQLite FTS5 + sessions (ephemeral)
                        ├── bge-small + MiniLM reranker (CPU)
                        ├── Groq free API (generation, open-weight models)
                        └── Langfuse Cloud Hobby (sampled tracing)
```

Why this shape: no external DB to pay for, no 500-PDF rebuild on boot, one container, fits 16 GB. Keep the full 500-paper index locally for evals. Qdrant Cloud free tier is the alternative if you want server mode.

### 11.2 CI design that fits free tiers

- `ci.yml` runs on every PR: lint, types, unit tests, web build (no LLM calls).
- `eval.yml` runs retrieval-only on a 20-paper fixture: **0 tokens**, <2 minutes.
- Generation eval runs weekly or on demand (judge calls), not on every PR.
- Gate: fail if Recall@5 drops >0.05 absolute or MRR drops >0.03 vs baseline.
- Never put the eval gate behind a paid API.

---

## 12. Phase 5 — Optional stretch: fine-tune the embedder (2–3 days, Colab free T4)

| File | Action | What & why | Skip risk |
|---|---|---|---|
| `evals/finetune/generate_pairs.py` | NEW | Synthetic (question, positive chunk) pairs from corpus | No training data |
| `notebooks/finetune_embedder.ipynb` | NEW | Colab free T4, contrastive loss, bge-small | Impossible on 8 GB CPU |
| `docs/finetune.md` | NEW | Before/after Recall@5, honest analysis | Claim without evidence |

**Decision rule:** do this only if Phases 0–4 are complete and the baseline is stable. A small, honest improvement beats a big unverified claim.

---

## 13. Decisions to confirm before implementation

| # | Decision | Options | Recommendation |
|---|---|---|---|
| 1 | Repo license | MIT + pdfplumber/pypdf, **or** AGPL-3.0 + PyMuPDF | **MIT + pdfplumber** for maximum reuse, unless parsing quality is unacceptable; then AGPL-3.0 |
| 2 | PDF parser | PyMuPDF (best quality, AGPL), pdfplumber (MIT), Docling (MIT, heavy) | Start with PyMuPDF for a 50-paper quality benchmark; decide license after measuring pdfplumber |
| 3 | LLM provider | Groq only, Groq + fallback, local Ollama only | **Groq primary + free fallbacks + Ollama offline** |
| 4 | Sessions DB | SQLite default, Postgres only | **SQLite default**, Postgres optional via env (saves RAM, same SQLAlchemy code) |
| 5 | Sparse retrieval | SQLite FTS5, Qdrant sparse vectors, rank-bm25 in RAM | **SQLite FTS5** (lowest RAM, zero service) |
| 6 | Tracing | Langfuse Cloud Hobby, local JSONL only, OTel + Phoenix | **Langfuse Cloud Hobby + JSONL fallback** |
| 7 | Public demo corpus | 100 papers baked in, or 500 via Qdrant Cloud | **100-paper baked demo** + local 500-paper eval index |
| 8 | Scope | Keep 4 weeks or extend to 6 | **6 weeks part-time** is realistic on this hardware |

---

## 14. Progress checklist (update as you go)

### Phase 0
- [ ] `.gitignore`, `LICENSE`, `README.md`, `.env.example`
- [ ] `pyproject.toml` packaging fixed
- [ ] `apps/__init__.py`
- [ ] `config.py` rewritten
- [ ] `docker-compose.yml` fixed (Langfuse removed/optional)
- [ ] smoke test passes
- [ ] git initialized + GitHub remote

### Phase 1
- [ ] arXiv client with rate limiting + metadata
- [ ] column-aware parser + sections + quality filter
- [ ] token-based section-aware chunker
- [ ] singleton embedder (bge-small)
- [ ] idempotent Qdrant store + payload indexes
- [ ] resume manifest
- [ ] SQLite FTS5 index
- [ ] batch CLI
- [ ] 500 papers ingested (≥95% success)
- [ ] golden set v1 (80 Q, manually reviewed)
- [ ] retrieval metrics + baseline JSON
- [ ] generation judge + calibration
- [ ] FastAPI `/ask` dense + SSE
- [ ] `/health`, `/ready`

### Phase 2
- [ ] BM25 + RRF
- [ ] cross-encoder reranker
- [ ] query rewrite
- [ ] citation panel UI
- [ ] streaming chat UI
- [ ] comparison endpoint
- [ ] ablation table with real numbers

### Phase 3
- [ ] LangGraph router/planner/retrieve/verify
- [ ] step + token budgets + loop detection
- [ ] MCP server + 3 tools
- [ ] input/output/injection guardrails
- [ ] verifier + refusal
- [ ] injection test results

### Phase 4
- [ ] Langfuse tracing (sampled)
- [ ] semantic cache
- [ ] metrics dashboard
- [ ] CI (lint/types/tests)
- [ ] eval gate
- [ ] Docker images
- [ ] public demo + video
- [ ] README + limitations + ADRs

### Phase 5 (optional)
- [ ] synthetic pairs
- [ ] Colab fine-tune
- [ ] before/after Recall@5

---

## 15. Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Free-tier token cap hit during eval | High | High | Deterministic metrics first; judge cache; sample generation eval; 2 providers |
| OOM on 8 GB | High | High | SQLite default; one heavy model at a time; unload Ollama; Docker only Qdrant; mem limits |
| arXiv rate limit / block | Medium | Medium | 3 s delay, UA, retries; OpenAlex/Crossref for metadata; cache PDFs |
| Two-column PDF garbage | High | High | Column-aware parser + quality filter + manual spot checks |
| PyMuPDF AGPL conflict | High | Medium | Decide license in Phase 0; benchmark pdfplumber |
| Hallucinated citations | Medium | High | Citation existence check + quote support + verifier + refusal |
| Judge bias / nondeterminism | High | Medium | Temp 0, fixed prompts, 30-item calibration, report agreement |
| Langfuse self-host OOM | Certain if attempted | High | Do not self-host; use Cloud Hobby or JSONL |
| CI eval too slow | Medium | Medium | 20-paper fixture, retrieval-only gate |
| Public PDF redistribution | Medium | High | Never commit PDFs; check arXiv licenses; demo uses derived index only |
| Model/dep version drift | High | Medium | Pin upper bounds; lockfile; CI install |
| Scope creep | High | High | Follow phases; no Kubernetes/Kafka/multi-tenant |

### 15.1 Data licensing note

arXiv papers are not uniformly licensed. Some allow redistribution, many do not. Therefore:
- Never commit `data/papers/*.pdf`.
- Do not publish raw PDFs in the demo.
- Prefer a demo corpus filtered by arXiv license metadata (CC-BY / CC-BY-SA / public domain).
- Document this in `docs/limitations.md`.

### 15.2 Free-tier math (why the eval design matters)

Groq free tier (verified Nov 2026): 30 RPM, 1,000 RPD, **8,000 TPM**, **200,000 TPD** per model.

| Query type | Tokens (approx) | Queries/day at 200K TPD |
|---|---:|---:|
| Simple Q&A (2.5K in + 400 out) | 2,900 | ~68 |
| Research mode (3 sub-questions + verify) | 7,000–9,000 | ~22–28 |
| Full generation eval per question (answer + judge) | 7,000 | ~28 |

**Conclusion:** 80-question generation eval ≈ 560K tokens → spread over 3 days or use a second free provider. Retrieval metrics cost 0 tokens and must be the CI gate.

---

## 16. What NOT to build (scope discipline)

- No self-hosted Langfuse, Kafka, Celery, Kubernetes, Prometheus/Grafana.
- No multi-tenant auth/RBAC (single demo key + IP rate limit is enough).
- No 7B+ local model, no local fine-tuning, no GPU-only libraries.
- No custom vector DB, no custom tokenizer, no custom PDF OCR pipeline.
- No feature before its baseline metric exists.

---

## 17. Definition of done mapping (spec §11)

| Spec item | Phase | Proof artifact |
|---|---|---|
| Public demo + video | 4 | HF Spaces URL + 2-min video |
| README, setup <5 commands | 0/4 | `README.md` + `scripts/*.ps1` |
| Eval suite + ablation table | 1/2 | `evals/baselines/*.json`, `docs/ablations.md` |
| CI with eval gate | 4 | `.github/workflows/eval.yml` + badge |
| Tracing screenshots | 4 | `docs/architecture.md` + Langfuse screenshots |
| Limitations documented | 4 | `docs/limitations.md` |

---

## 18. Recommended immediate next step (after approval)

**Phase 0 only**, in this order:

1. `git init` + `.gitignore` + `LICENSE` decision.
2. Fix `pyproject.toml` packaging + add `apps/__init__.py`.
3. Rewrite `config.py` for free providers and SQLite default.
4. Clean `docker-compose.yml` (remove broken Langfuse, add healthchecks).
5. Run `scripts/smoke.ps1` against the existing PDF and Qdrant.
6. Commit.

Do **not** start the agent, UI, or 500-paper ingestion until Phase 0 and the eval baseline are done.
