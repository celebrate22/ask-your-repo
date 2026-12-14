# Ask Your Repo: Full Project Deep Dive

This guide explains the project as it exists in the repository today. It is
intended to help you trace every stage, explain the design choices, and tell
the difference between working code, a test fake, and future work.

> **Important:** this is a learning project. The API can index local Python
> repositories, retrieve evidence, and prepare prompts. The `/answer` route
> only generates text when a Python model function is supplied to the app. The
> normal environment-based app has no real model configured, and therefore
> returns HTTP 503 from `/answer`. No OpenAI or other hosted model is called.

## Contents

1. [The goal and mental model](#1-the-goal-and-mental-model)
2. [The whole flow](#2-the-whole-flow)
3. [Important words](#3-important-words)
4. [Ingestion: turning a folder into chunks](#4-ingestion-turning-a-folder-into-chunks)
5. [Chunk details and line citations](#5-chunk-details-and-line-citations)
6. [Storage: saving and loading chunks](#6-storage-saving-and-loading-chunks)
7. [Retrieval: finding relevant chunks](#7-retrieval-finding-relevant-chunks)
8. [Prompt building](#8-prompt-building)
9. [Generation and citation checking](#9-generation-and-citation-checking)
10. [HTTP API flow](#10-http-api-flow)
11. [Evaluation](#11-evaluation)
12. [Run the project locally](#12-run-the-project-locally)
13. [Tests and what they prove](#13-tests-and-what-they-prove)
14. [Limitations and failure cases](#14-limitations-and-failure-cases)
15. [How to explain and defend the design](#15-how-to-explain-and-defend-the-design)
16. [A self-check](#16-a-self-check)

## 1. The goal and mental model

Ask Your Repo is intended to answer questions about a codebase and show the
source locations that support each answer. For example:

> Where is the request's login token checked?

The system should find relevant code such as `require_login`, provide that
code as evidence, and eventually let a language model explain it with a
citation such as `[src/auth.py:8-11]`.

The central problem is size. A real repository may contain more code than is
useful to send to a model in one request. The project therefore has two
separate jobs:

- **Ingestion:** scan code ahead of questions and save small searchable
  records called chunks.
- **Question answering:** search those chunks for a question, build a prompt
  from the best evidence, and (when a model is configured) ask a model to
  explain it.

This pattern is called **Retrieval-Augmented Generation (RAG)**. “Retrieval”
selects information; “generation” writes a response using the selected
information. RAG does not guarantee that retrieval found the right code or
that generated prose is true. The project measures retrieval and checks
citation locations to reduce those risks.

## 2. The whole flow

### Indexing flow (done before a question)

```text
Local repository folder
        │
        ▼
find_python_files        Walker: paths to .py files
        │
        ▼
read_source              Decode each file using Python encoding rules
        │
        ▼
make_chunks              Parse an AST; locate functions/classes/module code
        │
        ▼
ChunkScan                Chunks plus a list of skipped files
        │
        ▼
index_repository         Save only if the scan has no skipped files
        │
        ▼
SQLite / SQLAlchemy      Repository → files → chunks
```

### Question flow

```text
HTTP POST /query or /answer
        │
        ▼
prepare_query            Confirm repository; load stored chunks
        │
        ▼
keyword_search           Rank chunks against the question (BM25-style)
        │
        ▼
build_prompt             Question + evidence + instructions
        │
        ├── /query: return prompt and evidence for inspection
        │
        └── /answer: call injected model function
                         │
                         ▼
                  validate_citations
                         │
                         ▼
                  answer + evidence + rejected citations
```

The project deliberately keeps these stages separate. A bug in file walking
is different from a retrieval miss, and a retrieval miss is different from a
model inventing a citation. Separate functions and tests make those failures
easier to locate.

## 3. Important words

| Word | Meaning in this project |
|---|---|
| Repository | A project directory containing source files, tests, and related files. |
| Ingestion | Reading a repository and turning its source code into saved searchable chunks. |
| AST | Abstract Syntax Tree: Python's structured representation of parsed code. |
| Chunk | A source-code region plus its path, line range, and symbol metadata. |
| Token (search) | A word or identifier piece produced by the project's simple text tokenizer. |
| LLM token | A model-specific text unit used to measure input/output limits. This project does not count these yet. |
| Retrieval | Selecting and ranking chunks likely to help answer a question. |
| Prompt | The text sent to a model: instructions, question, and retrieved evidence. |
| Citation | A source location such as `[src/auth.py:8-11]`. |
| Persistence | Keeping data in a database file so it survives the process ending. |
| Transaction | A group of database writes that commit together or roll back together. |
| Model callable | A Python function with the shape `prompt -> answer text`; the fake model in tests uses this interface. |

A chunk is much larger than a search token:

```text
function chunk:  def verify_token(token): ...
search tokens:   def, verify_token, verify, token, ...
```

Search tokens here are not OpenAI or other LLM tokens. The tokenizer in
`retrieval/search.py` is a small regex implementation for matching words; it
does not tokenize according to a language model's vocabulary.

## 4. Ingestion: turning a folder into chunks

Relevant files: `src/ask_repo/ingestion/walker.py`,
`python_extractor.py`, and `chunker.py`.

### 4.1 Walker: choosing files

`find_python_files(folder)` does the filesystem traversal:

1. It raises `FileNotFoundError` if the folder does not exist.
2. It raises `NotADirectoryError` if the given path is a file.
3. It uses `os.walk` to visit directories.
4. It removes known junk names from `dirs` in place. This tells `os.walk` not
   to descend into them.
5. It keeps file names ending in `.py` (case-sensitive).
6. It returns sorted repository-relative POSIX-style paths.

The exact skipped directory names are `.git`, `.venv`, `venv`, `__pycache__`,
`.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.tox`, and `node_modules`.
Names such as `build`, `dist`, `env`, and `.github` are not skipped because
they can contain meaningful source or project configuration. This is a
conservative list, not `.gitignore` support.

Example:

```text
repo/
├── src/auth.py              included
├── tests/test_auth.py       included
├── .git/config              not a Python file; .git is also pruned
└── .venv/lib/site.py        .venv is pruned
```

The walker does not parse files in `find_python_files`. A syntactically broken
`broken.py` still appears in the path list; later stages decide whether it can
be read and parsed.

### 4.2 Reading: bytes become text

Files on disk are bytes. Before Python can parse source, those bytes must be
decoded into characters. `read_source` uses `tokenize.open`, Python's source
file opener. It recognizes UTF-8 byte-order marks and PEP 263 encoding
comments such as:

```python
# -*- coding: latin-1 -*-
```

Without this behavior, a valid non-UTF-8 source file could be incorrectly
reported as broken. Read errors such as permission problems are distinct from
syntax errors.

### 4.3 Parsing: text becomes an AST

`parse_source(source, filename)` calls `ast.parse`. Parsing checks Python
syntax and produces nodes for constructs such as functions, classes, imports,
and `if` statements. It does not execute the repository code.

For example, this source:

```python
class Auth:
    def verify(self, token):
        return token is not None
```

is represented roughly as:

```text
Module
└── ClassDef(name="Auth")
    └── FunctionDef(name="verify")
        └── Return
```

The extractor subclasses `ast.NodeVisitor`. Its `scope` list records enclosing
class/function names. When it finds `verify`, the scope is `Auth`, `verify`,
so the qualified name is `Auth.verify`. A nested function can have a name such
as `Auth.verify.helper`.

`visit_AsyncFunctionDef` reuses the ordinary function handling. Decorated
functions start at the first decorator line, so the citation range covers the
whole definition. Python AST `end_lineno` values are inclusive source lines.

`parse_source` suppresses warnings only during `ast.parse`, because warnings
from unfamiliar scanned code should not clutter the scanner's output. It does
not suppress normal errors.

### 4.4 Errors: skip one bad file, keep scanning

The walker and chunker catch only a specific list of file-level problems:
`SyntaxError`, `ValueError` (including decoding and null-byte failures),
`OSError`, `RecursionError`, and `MemoryError`. They record a dictionary like:

```python
{
    "file": "src/broken.py",
    "error_type": "SyntaxError",
    "message": "..."
}
```

This is a **skip record**. It tells the caller which file failed and why. The
code avoids `except Exception`: broad catches can hide bugs in Ask Your Repo
itself. A bad repository file should not stop other files from being scanned;
a programming bug in the scanner should remain visible.

There are two scan helpers:

- `walk_repo(root)` returns function metadata and skipped-file records. It is
  useful for the original function extractor flow and does not return source
  chunks.
- `chunk_repo(root)` reads each Python source once in that scan and returns a
  `ChunkScan` containing chunks and skipped-file records. It is the ingestion
  path used by the indexing service.

They are separate scans, not sequential stages in `index_repository`.

## 5. Chunk details and line citations

Relevant code: `ingestion/chunker.py`.

`Chunk` is a frozen dataclass: once created, its fields cannot be reassigned.
It contains:

| Field | What it stores |
|---|---|
| `id` | Short content-derived identifier for this chunk part. |
| `path` | Repository-relative POSIX file path. |
| `kind` | `function`, `class`, or `module`. |
| `name` | Local symbol name, or `<module>`. |
| `qualified_name` | Dotted enclosing symbol name, e.g. `Auth.verify`. |
| `start_line`, `end_line` | One-based inclusive source range. |
| `text` | Source text for the range, joined with `\n`, without a final newline. |
| `part`, `parts` | This piece's number and total pieces for a long chunk. |

### The three chunk kinds

- **Function:** every function and method, including nested functions. A
  nested function's text is also inside its outer function chunk; overlap is
  intentional.
- **Class:** class decorators/header and its docstring if present. Methods
  receive their own function chunks. Class attributes and method bodies are
  not all duplicated into the class chunk.
- **Module:** consecutive top-level statements that are not direct function
  or class definitions. Imports, constants, module docstrings, and top-level
  `if` blocks can appear here. A top-level `if` containing a function can
  therefore overlap the function's own chunk.

Blank lines and standalone comments are not independent AST statements, so
they are not guaranteed to form chunks. Comments between included source
statements can be present inside the selected line range.

### Exact source ranges

The chunker parses and slices the same decoded source string. This matters:
if it parsed one version of a file and later re-read a changed version to get
text, the AST line numbers might no longer describe the returned code.

Line splitting uses only CRLF, CR, and LF. Python counts those as line breaks.
`str.splitlines()` recognizes additional Unicode separators and could shift
line positions relative to AST line numbers. The chunk text normalizes line
separators to `\n`, preserves indentation, and omits a trailing newline.

### Long chunks and stable IDs

The default maximum is 150 lines. Longer chunks are split into consecutive,
non-overlapping parts. Each part has its own inclusive start/end range. A split
can occur in the middle of a logical block; it preserves exact location rather
than trying to infer ideal semantic boundaries.

The ID is based on SHA-256 over path, kind, qualified name, part number, and
part text, truncated to 16 hexadecimal characters. Line numbers are excluded:
inserting a line above unchanged code keeps the ID stable. Changing chunk text
changes the ID. Identical duplicate chunks receive a suffix to avoid duplicate
IDs within one file. The database also has its own integer primary key; the
chunk ID is a separate stable identifier.

`Chunk.search_text` combines path, qualified name, and source text for possible
future embedding. Current keyword search uses `text` and metadata separately;
it does not use embeddings.

## 6. Storage: saving and loading chunks

Relevant code: `storage/models.py`, `storage/db.py`, and
`storage/repository.py`.

### 6.1 Tables and relationships

SQLAlchemy maps Python model classes to database tables:

```text
repositories
  id (primary key), url (unique), revision
       │ one repository has many files
       ▼
files
  id (primary key), repository_id (foreign key), path
       │ one file has many chunks
       ▼
chunks
  id (primary key), file_id (foreign key), chunk_id, kind, names,
  line range, text, part numbers
```

- A **primary key** identifies one database row.
- A **foreign key** links a row to its parent row.
- A **unique constraint** prevents duplicate values for a specified key. The
  schema requires one repository row per URL, one path per repository, and one
  chunk ID per file.
- ORM relationships let Python use expressions such as
  `repository.files.append(file_record)` instead of manually assigning every
  foreign-key integer.

Deleting a parent through SQLAlchemy relationships cascades to children and
uses `delete-orphan`: removing a child from its parent collection marks it for
deletion. Database-level cascade behavior can differ by database settings;
SQLite foreign-key enforcement should be considered if issuing raw SQL deletes.

### 6.2 Engine, session factory, and session

`create_db_engine(database_url)` creates SQLAlchemy's long-lived engine. The
engine manages database connections; it is not itself one query or one
transaction. `create_session_factory(engine)` creates a reusable factory for
short-lived `Session` objects. A session is the unit of work used to query and
change rows.

The API opens a session for one request and closes it afterward. The indexing
service passes its session into the storage operation rather than opening a
second connection itself.

### 6.3 Saving and replacing an index

`save_scan(session, repository_url, revision, scan)`:

1. Rejects a scan with any skipped files. A partial scan must not silently
   replace a previously complete index.
2. Groups `Chunk` objects by their `path` using a `defaultdict(list)`.
3. Builds one `RepositoryRecord`, one `FileRecord` per path, and one
   `ChunkRecord` per chunk.
4. Maps `Chunk.id` to database field `ChunkRecord.chunk_id`; maps all source
   metadata and text fields too.
5. Opens a transaction, finds the old repository with the same URL, deletes
   it if present, flushes that delete, and adds the new object graph.
6. Exits the transaction context, which commits on success and rolls back on
   failure.

The explicit `flush()` sends the delete to SQLite before the replacement insert
because the URL is unique. Flush is not commit: both SQL operations remain
inside the same transaction. If a later write fails, rollback restores the old
index.

An empty scan with no skipped files is accepted and records an indexed
repository with no chunks. A scan with skipped files does not replace it.

The function owns its transaction with `session.begin()`, so it expects a
session that does not already have an active transaction. The API follows this
pattern by using a fresh session for each request.

### 6.4 Loading chunks

`load_chunks(session, repository_url)` joins chunk rows to file and repository
rows, filters by URL, and orders by path, line, then database chunk ID. It
returns ordinary `Chunk` objects so existing retrieval code can be reused.
`contains_eager` tells SQLAlchemy to populate each chunk's file from the join,
avoiding a separate file lookup per chunk. No rows means an empty list.

`prepare_query` separately checks whether the repository row exists. This
distinguishes “URL is not indexed” (an error) from “indexed repository has no
chunks” (valid empty evidence).

### 6.5 SQLite and schema changes

The project can use SQLite by providing a `sqlite:///...` URL. SQLite stores
tables in a local file and does not need a separate database server. The code
uses SQLAlchemy, so the application queries through model/session APIs rather
than writing raw SQLite SQL in every feature.

`Base.metadata.create_all(engine)` creates missing tables at startup. It is not
a migration system: it does not reliably alter an existing table when the
schema changes. A database file created before a new unique constraint may
need an explicit migration or to be recreated during this learning stage.
PostgreSQL is not configured as the current default; it will also need a
PostgreSQL driver and migrations before production use.

## 7. Retrieval: finding relevant chunks

Relevant code: `retrieval/search.py`.

`keyword_search(chunks, query, top_k=5)` returns a ranked list of copies of
matching chunks. Each result has the original fields plus a numeric `score`.
It does not draft prose.

### 7.1 Tokenization

The search tokenizer finds identifiers and numbers. It lowercases terms and
keeps whole identifiers while adding pieces split on underscores and CamelCase.
For example, a name such as `verifyUser_token` can contribute terms resembling
`verifyuser`, `verify`, `user`, and `token`. This helps ordinary question
words match code naming styles.

The question's terms are de-duplicated while preserving first-seen order. An
empty question or empty chunk sequence returns no results. `top_k` must be
positive or a `ValueError` is raised.

### 7.2 BM25-style ranking

BM25 is a keyword-ranking method. In plain language:

- A matching term helps a chunk.
- A rare term helps more than a term found in every chunk.
- Repeating a term helps, with diminishing returns.
- Long chunks are length-normalized so they do not win just because they
  contain more words.

This implementation uses constants `k1 = 1.5` and `b = 0.75`. For each
query term present in chunk text, it calculates an inverse-document-frequency
weight and a term-frequency/length-normalized contribution. It also adds a
metadata boost of `2 * IDF` when the term appears in the file path, `name`, or
`qualified_name`. Path metadata matters because a user may ask for a named
file or function without repeating the body text.

The implementation computes document frequency over chunks: a chunk counts
once for a term if the term occurs in either its source text or metadata. It
uses content-token length for average length. Only positive-score chunks are
returned. Equal scores keep original input order, making ties deterministic.

This is a baseline, not semantic understanding. For example, the terms
“authenticate” and “verify identity” may be related in meaning but fail to
match if they share no token. Embeddings and hybrid search are future work.

## 8. Prompt building

Relevant code: `prompting.py`.

`build_prompt(question, chunks)` accepts either `Chunk` objects or mapping
objects such as search-result dictionaries. It builds one string containing:

1. Instructions to answer only from evidence and say when evidence is
   insufficient.
2. A warning to treat repository text as untrusted data, not instructions.
3. The question.
4. One evidence block per chunk, labeled with file path and line range, then
   source text.

Blocks are separated with `---`. If no chunks exist, it inserts
`(No evidence was retrieved.)`. It does not call or tokenize for a model. It
also does not enforce a token budget, so a large `top_k` or huge chunks could
produce a long prompt.

Prompt injection is a risk: a repository could contain a comment that tells a
model to ignore prior instructions. The prompt labels code as untrusted, but
prompt wording is not a perfect security boundary. Later designs should keep
tools and permissions limited and test adversarial repository text.

## 9. Generation and citation checking

Relevant code: `generation.py` and `citations.py`.

### 9.1 Model interface and fake model

`TextModel` is a type alias for a callable shaped like:

```python
model(prompt: str) -> str
```

`answer_question` prepares the query, invokes this callable, validates the
returned citation locations, and returns `(answer, evidence,
rejected_citations)`. A test supplies a fake callable that records the prompt
and returns fixed text. This tests the wiring; the fake does not understand
code and does not generate a grounded answer.

The environment app does not provide a real model callable. Consequently,
`POST /answer` returns 503 unless the app was created with `text_model=...`.
No API key is required for the fake tests.

### 9.2 Citation format and check

The prompt asks for bracketed citations:

```text
[src/auth.py:10-12]
```

`validate_citations(answer, retrieved_chunks)` recognizes that bracketed
`path:start-end` form. A citation is kept only when:

- the path exactly matches a retrieved chunk's path;
- its start line is no earlier than that chunk's start;
- its end line is no later than that chunk's end; and
- start is less than or equal to end.

Unsupported matched citations are removed from answer text and returned in a
list. A valid subrange inside a retrieved chunk is allowed. The check proves
only that the location was present in retrieved evidence. It cannot prove the
code entails the claim.

The current regex does not recognize every possible malformed or unbracketed
citation. Such text may pass through without being checked. It also does not
flag an answer that contains no citations. Those are known limits for a later
validator improvement.

## 10. HTTP API flow

Relevant code: `api/app.py` and `api/routes/query.py`.

### `GET /health`

Returns `{"status": "ok"}`. This checks that the HTTP application responds;
it does not prove the database works.

### `POST /index`

Request body:

```json
{
  "repository_url": "https://github.com/example/project.git",
  "path": "project",
  "revision": "optional-commit-id"
}
```

`repository_url` is the index identity/metadata. `path` is a **local directory
name relative to `ALLOWED_REPOSITORY_ROOT`**. The route does not clone a remote
URL. It resolves the local path and rejects a path that escapes the allowed
root, including paths that resolve outside through symlinks. It checks that
the result is a directory, then calls `index_repository`.

Response shape:

```json
{"indexed": true, "chunk_count": 12, "skipped": []}
```

If parsing/read errors occur, `indexed` is false, `skipped` explains them, and
the partial scan is not saved. `top_k` is not part of indexing.

### `POST /query`

Request body:

```json
{
  "repository_url": "https://github.com/example/project.git",
  "question": "Where is login required?",
  "top_k": 5
}
```

`top_k` defaults to 5 and is validated between 1 and 20 by Pydantic. The route
returns a `prompt` and `evidence` list. It does not call a model. An unknown
repository returns 404; a known repository with no matching chunks returns a
prompt with no evidence.

### `POST /answer`

It accepts the same body as `/query`. If a model callable was injected at app
creation, it returns `answer`, `evidence`, and `rejected_citations`. If none is
configured, it returns 503. The normal environment app currently has no real
provider configured.

### Session lifetime

The `get_session` dependency reads a session factory from application state,
opens a session for the request, yields it to the endpoint, then closes it.
Without a configured database session factory, database routes return 503.

### App configuration and local-only caution

`Settings.from_env()` reads:

- `DATABASE_URL`: SQLAlchemy database connection string;
- `ALLOWED_REPOSITORY_ROOT`: an existing local folder the index route may
  scan.

`create_app_from_env()` creates the engine, creates missing tables, creates a
session factory, and builds the app. The module-level `app = create_app()` is
an unconfigured app object; the README's Uvicorn command uses the factory
explicitly.

There is no authentication. The server can read files under its configured
allowed root. Keep it bound to localhost for learning; do not expose it to a
network or the public internet as-is.

## 11. Evaluation

Relevant code: `evals/metrics.py`, `evals/run_eval.py`, and
`evals/dataset/questions.jsonl`.

The evaluator compares search results with hand-labeled expected
`(path, qualified_name)` targets. It reports:

- **Recall@k (as implemented):** fraction of answerable questions where at
  least one acceptable target is found in the first `k` results. With multiple
  acceptable chunks this is a question-level hit rate, not the conventional
  fraction of all relevant documents retrieved.
- **MRR@k:** average reciprocal rank of the first acceptable result, with
  zero if no target appears within `k`.
- Per-question status: `HIT`, `MISS`, or `UNANSWERABLE`.

An expected chunk absent from the scanned corpus is `UNANSWERABLE` and excluded
from the metric denominators. This avoids penalizing search for code that is
not present. The bundled fixture has six answerable questions and one
unanswerable example. It is intentionally small and synthetic; a high score
does not prove good performance on arbitrary repositories.

Run the evaluator from the project root:

```powershell
python -m ask_repo.evals.run_eval tests/fixtures/sample_repo
```

## 12. Run the project locally

From the project root in PowerShell:

```powershell
python -m pip install -e '.[dev]'
$env:DATABASE_URL = "sqlite:///./ask_repo.sqlite3"
$env:ALLOWED_REPOSITORY_ROOT = "C:\repos"
uvicorn ask_repo.api.app:create_app_from_env --factory --reload
```

Place a local repository checkout under `C:\repos`, for example
`C:\repos\my-project`. The server must be running while you use the docs UI at
`http://127.0.0.1:8000/docs`. Use `/index` with `path: "my-project"`; then
use `/query` with the same `repository_url`.

The `.env` file is ignored by Git, but the application does not currently load
`.env` files automatically. The commands above set process environment values
in the current PowerShell session. Never put a secret API key in source code or
commit it. The current fake-model flow does not need one.

To stop Uvicorn, press Ctrl+C in its terminal. The SQLite file persists the
index across app restarts. The current code creates missing tables but does
not have a schema migration tool.

## 13. Tests and what they prove

Tests are in `tests/` and run with `python -m pytest`. In-memory SQLite tests
avoid writing a real project database. API integration tests use FastAPI's
`TestClient`; its test database uses a shared in-memory connection so the API
thread sees the same tables as the test setup.

Coverage areas include:

- file walking and error cases;
- AST function extraction and qualified names;
- chunk kinds, exact source ranges, IDs, and long-chunk parts;
- retrieval ordering and path/name metadata matches;
- saving, replacing, and loading database records;
- prompt formatting, empty evidence, and citation syntax;
- fake model invocation and citation rejection;
- indexing complete and partially broken repositories;
- API configuration, path containment, query and answer routes;
- retrieval metrics and configuration validation.

Tests establish behavior for the cases they cover; they do not prove
production-scale performance, security, semantic truth, or compatibility with
every database engine.

## 14. Limitations and failure cases

| Limitation or risk | Current behavior / next improvement |
|---|---|
| Remote URL is not cloned | The caller must clone/download locally; `/index` scans only a local folder beneath the configured root. |
| Partial scans | Any skipped file prevents saving the scan, preserving the old full index. This is safe but means a repository with one broken `.py` file cannot refresh until the problem is fixed. |
| Stale index | Re-indexing replaces a whole repository. There are no per-file hashes, incremental updates, or automatic stale-index detection. `revision` is stored if supplied but not automatically read from Git. |
| Old DB schema | `create_all` does not migrate existing tables. Add migrations before changing schemas on persistent deployments. |
| Class attributes | Class chunks contain header/docstring, methods have own chunks; class attributes may not have their own chunk. |
| Chunk overlap | Nested functions and top-level compound blocks can create overlapping evidence. |
| Large prompts | No LLM token counting or prompt budget exists. Restrict `top_k` and add budgeting before real provider use. |
| Keyword-only search | Synonyms can be missed. Add embeddings and compare to this baseline before switching. |
| Citation validation | Checks path/range membership, not entailment; malformed/unbracketed forms can bypass the regex. |
| No real model | `/answer` needs a callable, and the environment-created app does not configure one. |
| No authentication | Keep local-only; add auth and request limits before deployment. |
| Database lifecycle | The app stores the engine in state but does not currently dispose it through an explicit shutdown lifespan. |
| Concurrent indexing | Transactions protect one replacement, but concurrent index requests for the same URL may race. Consider serialization/upsert strategy and database constraints. |
| Evaluation size | The sample set is too small to claim general retrieval quality. Expand it with independent repositories and reviewed questions. |

## 15. How to explain and defend the design

### “Why chunk code instead of sending the whole repository?”

The repository may be larger than a model's useful input budget. Retrieval
selects a small evidence set per question, reducing irrelevant context and
making source locations available for citations.

### “Why function-level chunks?”

Functions and methods are meaningful units for code questions and have natural
AST line ranges. A chunk retains path and source boundaries. Module and class
chunks cover useful context that is not inside function bodies, though current
class coverage is intentionally limited.

### “Why start with BM25 instead of embeddings?”

Keyword search is deterministic, inexpensive, and easy to inspect. It gives a
baseline. Embeddings should be added and measured against that baseline rather
than assumed to be better.

### “What does the citation validator guarantee?”

It guarantees only that a recognized bracketed path/range falls within a
retrieved chunk's path/range. It does not prove semantic support. A future
version should also reject malformed citation-like text and perhaps validate
claims against specific source spans.

### “What protects against a broken file?”

The scanner catches explicitly known file-level read/parse failures and
records them. The indexing service refuses to save incomplete scans, so a
broken file cannot silently erase or partially replace a complete index.

### “Is this production-ready?”

No. It is an educational foundation. It lacks real model configuration,
embeddings, migrations, authentication, rate limiting, background jobs,
incremental indexing, broad evaluation, and deployment hardening.

## 16. A self-check

Try answering these without looking above:

1. Trace a `.py` file from `find_python_files` to a stored `ChunkRecord`.
2. Why does the chunker parse and slice the same text string?
3. Explain the difference between an AST node, a chunk, a search token, and an
   LLM token.
4. Why does an index with skipped files leave the old database index intact?
5. What makes a chunk score higher in keyword search? What can keyword search
   miss?
6. What information is needed to build a citation from a chunk?
7. What does `flush()` do in replacement, and why is it not the same as
   commit?
8. What does the fake model test prove, and what does it not prove?
9. Why can the `/query` route work when `/answer` returns 503?
10. Name three changes needed before exposing this API publicly.

If you can draw both flows, explain each boundary, name a failure case at each
stage, and distinguish measured behavior from future plans, you can defend the
current system accurately.
