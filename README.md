# ask-your-repo

A learning project for exploring Python repositories, finding relevant code,
and eventually answering questions with source citations.

## Current capabilities

The project scans local Python repositories, stores code chunks in a SQLAlchemy
database, and retrieves relevant chunks with BM25-style keyword search. It can
format prompts and validate citations, and its FastAPI app exposes indexing,
query, and answer routes. Answer generation currently uses an injected model
function; no real model provider or embeddings are configured yet.

`chunk_repo(root)` finds Python files, reads and parses each source once, and
returns a `ChunkScan` with `chunks` and `skipped` records. A frozen `Chunk`
includes a stable ID, repository-relative `path`, `kind`, qualified name,
source line range, source `text`, and part metadata. The `search_text` property
adds location context for future embedding. Current keyword search tokenizes
source text and boosts path/name matches separately.

Chunk kinds are:

- `function`: functions and methods, including nested functions.
- `class`: the class header and its docstring, if present.
- `module`: consecutive top-level statements that are not direct definitions.

Chunks longer than 150 lines are divided into consecutive parts by default.
Their ranges are inclusive. `text` is built from the same decoded source string
that the parser used, split only at CRLF, CR, or LF boundaries.

For example:

```python
from ask_repo.ingestion.chunker import chunk_repo

scan = chunk_repo(".")
for chunk in scan.chunks:
    print(f"{chunk.path}:{chunk.start_line}-{chunk.end_line} [{chunk.kind}]")
    print(chunk.text)
for skipped in scan.skipped:
    print(f"Skipped {skipped['file']}: {skipped['error_type']}")
```

`make_chunks(path, source, *, max_lines=150)` is the pure source-to-chunks
function. It parses the supplied source and can be tested without filesystem
access. `walk_repo(root)` remains a separate helper that reports function
metadata and skipped files; `chunk_repo` performs its own scan so parsing and
chunk slicing use the same source string.

Install the package and development dependency, then run the tests:

```powershell
python -m pip install -e '.[dev]'
python -m pytest
```

Run the API locally with Uvicorn. In PowerShell, set a database URL and the
parent folder that contains repositories you allow the API to scan:

```powershell
$env:DATABASE_URL = "sqlite:///./ask_repo.sqlite3"
$env:ALLOWED_REPOSITORY_ROOT = "C:\\path\\to\\your\\repositories"
uvicorn ask_repo.api.app:create_app_from_env --factory --reload
```

The API creates the database tables when it starts. Open
`http://127.0.0.1:8000/health`; the response should be `{"status":"ok"}`.
The `/index` and `/query` routes use the configured database and repository
folder. Keep the server local while it has no authentication.

### API routes

- `POST /index` scans a local repository folder under
  `ALLOWED_REPOSITORY_ROOT` and stores its chunks.
- `POST /query` retrieves matching chunks and returns both the prompt and
  evidence. It does not generate an answer.
- `POST /answer` passes the prompt to a configured model function, then returns
  the answer, retrieved evidence, and citations the validator removed. The
  default app has no model configured, so this route returns `503` until one
  is supplied.

To index a checkout, send `POST /index` with its local folder name and a stable
repository identifier:

```json
{
  "repository_url": "https://github.com/example/project.git",
  "path": "project",
  "revision": "optional-commit-id"
}
```

The API scans the local folder named `project`; it does not clone the remote
URL. Then send `POST /query` with the same `repository_url` and a question.

The index route only reads folders beneath `ALLOWED_REPOSITORY_ROOT`. If any
Python files cannot be read or parsed, the response lists them and the partial
scan is not saved, so an existing complete index remains available. Citation
validation checks that cited paths and line ranges occur in retrieved chunks;
it does not prove that a citation supports the wording of an answer.

## Keyword retrieval evaluation

`keyword_search(chunks, query)` ranks chunks with BM25-style keyword matching
and gives extra weight to file and function names. It selects evidence; it does
not write answers.

The bundled questions use a small fixture repository, not this project's own
source. Run them from the project root:

```sh
PYTHONPATH=src python -m ask_repo.evals.run_eval tests/fixtures/sample_repo
```

Current fixture result: **Recall@5 100% and MRR@5 1.000** across six
answerable questions; one question is correctly marked unanswerable because
its expected function is absent. This synthetic set checks that the pipeline
runs; it is too small to measure general retrieval quality.
