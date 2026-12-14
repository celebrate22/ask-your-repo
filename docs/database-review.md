# Database Layer Review — Ask Your Repo

**Review type:** implementation and design review  
**Scope:** SQLAlchemy models, SQLite configuration, persistence operations,
transactions, and their connection to ingestion and query flows.  
**Audience:** developers reviewing or discussing the Ask Your Repo project.

## Executive summary

The database layer stores a repository index as three related record types:
repository, file, and chunk. It preserves the source text and line ranges
needed for retrieval and citations. SQLAlchemy provides the mapping between
Python objects and database rows. SQLite is suitable for the current local
learning stage.

The strongest design choice is that indexing replaces a repository's saved
index as a transaction and refuses to save a scan with skipped files. This
avoids replacing a complete index with a partial one. The schema also has
unique constraints that support the intended one-current-index-per-repository
behavior.

This is a useful first persistence layer, not yet a production-ready database
system. There is no schema migration tool, no automated stale-index detection,
limited handling of concurrent indexing, no deletion/listing workflow, and no
database lifecycle cleanup at app shutdown. SQLite tests do not prove
PostgreSQL compatibility. Existing SQLite databases may not receive new
constraints because `create_all` creates missing tables but does not migrate
existing ones.

## 1. Current design

### Data model

```text
RepositoryRecord 1 ────── * FileRecord 1 ────── * ChunkRecord
```

| Model | Stored information | Relationship |
|---|---|---|
| `RepositoryRecord` | Integer ID, repository URL, optional revision | Has many files |
| `FileRecord` | Integer ID, repository-relative path, parent repository ID | Belongs to a repository; has many chunks |
| `ChunkRecord` | Integer ID, stable chunk ID, kind, names, inclusive line range, source text, part numbers, parent file ID | Belongs to a file |

Primary keys are database-generated integer IDs. `ChunkRecord.chunk_id` stores
the chunker's stable content-derived identifier separately from the database
primary key. This separation lets the database use its own row identity while
retaining the chunk identifier produced during ingestion.

The schema enforces:

- one repository row per exact URL (`uq_repositories_url`);
- one file path per repository (`uq_files_repository_path`);
- one chunk ID per file (`uq_chunks_file_chunk_id`).

The ORM relationships use `back_populates` on both ends. Parent collections
have `cascade="all, delete-orphan"`, so SQLAlchemy can persist or remove the
object graph through its relationships. Foreign keys also declare
`ondelete="CASCADE"`.

### Database setup

`create_db_engine(database_url)` validates that the URL is not blank and calls
SQLAlchemy's `create_engine`. `create_session_factory(engine)` returns a
factory that creates short-lived SQLAlchemy sessions.

At application construction, `create_app_from_env()` reads
`DATABASE_URL` and `ALLOWED_REPOSITORY_ROOT`, creates the engine, calls
`Base.metadata.create_all(engine)`, and stores a session factory on the app.
The HTTP dependency opens one session for a request and closes it afterwards.

SQLite can store this database in one local file. No separate server is
required. PostgreSQL is not the configured runtime yet; using a PostgreSQL
URL would also require installing a suitable driver and testing the dialect.

### Write path

```text
chunk_repo(root)
    ↓ ChunkScan(chunks, skipped)
index_repository(session, URL, root, revision)
    ↓ if skipped is empty
save_scan(session, URL, revision, scan)
    ↓
RepositoryRecord → FileRecord(s) → ChunkRecord(s)
```

`index_repository` always returns the scan report. It calls `save_scan` only
when `scan.skipped` is empty. Consequently, a partially parsed repository is
not stored and cannot replace an existing complete index. The API can return
the skipped-file records to its caller.

`save_scan` independently checks `scan.skipped`, groups chunks by their path,
and constructs the related records. It maps the chunker's `Chunk.id` into the
database model's `chunk_id` field, then copies the remaining metadata and
source text.

Replacement is performed inside `session.begin()`:

1. Find the previous record by exact repository URL.
2. Delete it, if it exists.
3. Flush the delete so the URL unique constraint is free before insertion.
4. Add the new repository object graph.
5. Commit when the transaction context exits successfully; otherwise roll
   back.

The flush is not a commit. It sends pending SQL statements while leaving them
inside the transaction. If a later insert fails, rollback restores the old
index. The operation assumes it owns the session transaction; callers should
pass a fresh session with no already-active transaction.

### Read path

`load_chunks(session, repository_url)` joins chunks to files and repositories,
filters by URL, and sorts by path, start line, and chunk-row ID. It reconstructs
`Chunk` instances so retrieval can use the same object shape as fresh
ingestion. `contains_eager` tells SQLAlchemy to populate the joined file
relationship from the query, avoiding a separate file lookup for each chunk.

`prepare_query` first checks that a repository row exists, then loads its
chunks, calls keyword search, and builds a prompt. The existence check
distinguishes an unknown URL from a known repository with no chunks.

## 2. What is working well

### The schema preserves citation data

File path, inclusive source line range, and chunk text are stored together.
This is necessary for returning code with useful source locations after the
original indexing process has ended.

### The data model is normalized enough for this stage

Repository URL is not copied into every chunk row. A chunk reaches its file
and repository through foreign-key relationships. This reduces repeated
metadata and makes the hierarchy explicit.

### Constraints encode important identity rules

The unique constraints prevent duplicate exact URLs, duplicate paths within a
repository, and duplicate chunk IDs within a file. These database-level rules
protect the data even if application code makes a mistake.

### Partial scans preserve the last complete index

Skipping a broken file is reported rather than silently ignored. The indexer
does not write the partial result. This favors preserving a known-complete
index over freshness when any file cannot be processed.

### Replacement uses a transaction

Delete and insert are one unit of work. A failed replacement should not leave
the database halfway between the old and new index. The explicit flush also
addresses the unique-URL ordering issue seen with SQLite.

### Storage logic is separate from HTTP handling

`save_scan` and `load_chunks` are reusable Python functions. The API route does
not build SQLAlchemy rows itself. This separation supports direct tests and
future command-line or background-worker callers.

### Tests exercise round-trip behavior

Storage tests use in-memory SQLite to create tables, save repository/file/chunk
records, and load values back. Tests also cover replacement and preserving an
old index after a partial scan is rejected. These are useful behavioral
checks, though they are not a substitute for testing another database dialect.

## 3. Risks and gaps

### 3.1 Schema changes do not migrate existing databases

`Base.metadata.create_all` creates missing tables. It does not safely alter an
existing table to add or change a constraint or column. For example, adding
`uq_repositories_url` does not guarantee an older SQLite file now has that
constraint. Persistent data needs explicit migrations before schema evolution.

**Impact:** local tests against a fresh in-memory database may pass while an
older user's database has a different schema.

### 3.2 Repository URL identity is exact string identity

The unique key compares the stored URL as text. These can represent the same
remote repository but be treated as different repositories:

```text
https://github.com/org/project
https://github.com/org/project.git
git@github.com:org/project.git
```

There is no URL normalization or separate stable repository key. The system
also stores only one current revision per URL; it does not retain historical
revisions.

**Impact:** duplicate logical repositories or confusing re-index behavior are
possible if callers use inconsistent URL forms.

### 3.3 Concurrent replacement needs an explicit policy

The transaction protects one replacement, but two concurrent requests for
the same URL can race. Both may observe the old state or attempt inserts at
overlapping times. The unique constraint protects against duplicate rows, but
the losing request may fail with an unhandled integrity error and become an
HTTP 500.

**Impact:** one request can fail under concurrent indexing. The service does
not currently serialize index jobs, retry, or map this conflict to a
deliberate HTTP response.

### 3.4 Transaction ownership is implicit

`save_scan` opens `session.begin()`. SQLAlchemy sessions begin transactions
implicitly when queried. If a caller performs a query first and then calls
`save_scan` in the same session, `session.begin()` may fail because a
transaction is already active.

**Impact:** callers must know that `save_scan` expects a fresh/inactive
session. This contract should be documented or the transaction boundary
should be redesigned consistently across storage operations.

### 3.5 Skipped-file policy trades freshness for completeness

If one file fails to parse, no part of the scan is saved. The old index stays,
which avoids partial replacement, but can be stale. The API response reports
the scan failure; later query calls do not currently warn that the retained
index predates the failed attempt.

**Impact:** users may receive valid citations to old code unless revision or
freshness is exposed in query responses.

### 3.6 No stale-index detection or incremental update

`revision` is optional caller input. The project does not calculate a Git
commit or per-file content hash automatically. Re-indexing rescans and
replaces the repository as a whole.

**Impact:** the system cannot tell whether stored chunks match the current
filesystem without rescanning. It also cannot cheaply update only changed
files.

### 3.7 Some useful row invariants are not database constraints

There are no check constraints enforcing, for example:

- `start_line >= 1`;
- `end_line >= start_line`;
- `part >= 1` and `parts >= part`;
- `kind` belongs to the supported set.

The Python chunker currently creates valid rows, but a different writer or
future migration could insert inconsistent values.

### 3.8 SQLite and PostgreSQL behavior differ

SQLite is a practical local database, but SQLite tests cannot prove behavior
under PostgreSQL transaction isolation, locking, data types, URL handling, or
constraint errors. SQLite foreign-key enforcement is configuration-sensitive
for raw database operations; SQLAlchemy ORM cascades cover current ORM deletes,
but direct SQL deletes should be tested with foreign keys enabled.

### 3.9 Engine lifecycle is incomplete

`create_app_from_env` stores the engine on `app.state`, but there is no explicit
FastAPI lifespan cleanup that disposes it on shutdown.

**Impact:** a short local process is usually fine, but explicit cleanup is
important for predictable resource use and test/application lifecycle.

### 3.10 Database setup happens in application construction

`create_app_from_env` calls `create_all` while building the app. This is simple
for learning, but schema creation, migrations, and production startup are not
separated. A deployment should make schema ownership and startup order
explicit.

### 3.11 Database URL handling needs operational care

`Settings` hides the database URL from its dataclass representation, which
helps avoid accidentally printing credentials. However, database URLs can
contain secrets and must not be logged or committed. `.env` is ignored by Git,
but the application does not automatically load `.env` files; it reads
process environment variables.

### 3.12 Query/index lifecycle and access controls are limited

The API has no authentication or authorization. The index route is restricted
to a configured filesystem root, but the database itself has no repository
ownership model. This is acceptable for a local learning service, not a
multi-user public service.

## 4. Recommendations, in priority order

### Priority 1 — Add schema migrations before keeping valuable data

Adopt a migration tool before changing persistent schemas further. Add a
migration that introduces the repository URL uniqueness constraint and checks
for duplicate URLs before applying it. Test upgrade and rollback against a
copy of an existing SQLite database.

### Priority 2 — Define repository identity

Decide whether identity means:

- normalized remote URL;
- a generated repository ID plus URL metadata; or
- URL plus revision, if keeping multiple historical indexes.

Document normalization rules and test equivalent URL forms. Keep one-current
index if simplicity is still the goal, but make the key explicit.

### Priority 3 — Make transaction ownership explicit

Choose one consistent contract:

- storage function owns a fresh transaction and rejects active sessions; or
- caller owns the transaction and storage function only stages changes.

Add tests for calling the function after a query in the same session and for
rollback after an injected database error.

### Priority 4 — Handle concurrent indexing

Serialize jobs per repository URL or use a database-supported upsert/locking
strategy. Catch expected integrity conflicts and return a clear status rather
than an opaque HTTP 500. Add a test with two sessions if the chosen database
supports the required behavior.

### Priority 5 — Record index freshness

Store the source revision and/or file content hashes. Expose indexed revision
and last successful indexing time to users. If a scan is partial, communicate
that the previous index remains and identify its revision.

### Priority 6 — Add check constraints and indexes deliberately

Add line/part validity constraints. Consider indexes for frequently filtered
columns, such as repository URL and repository/file relationships. Unique
constraints often create indexes already; inspect the actual query plan before
adding redundant indexes.

### Priority 7 — Manage engine lifecycle

Use a FastAPI lifespan function to create or receive the engine at startup and
dispose it on shutdown. Keep test app construction injectable so tests can use
in-memory SQLite without global state.

### Priority 8 — Test the production dialect

If PostgreSQL becomes the target, add a PostgreSQL integration test job. Test
migrations, cascade behavior, uniqueness, concurrent replacements, and
transaction rollback against PostgreSQL, not only SQLite.

### Priority 9 — Separate migrations from application startup

Use explicit deployment steps for schema migration. Avoid relying on
`create_all` as the production schema-management strategy. Keep a simple
development path if it helps learning, but make its scope clear.

## 5. Questions for a design review meeting

1. Is a repository URL a stable identity, or just metadata?
2. Should the system retain multiple revisions or only the latest?
3. What should happen when a scan skips one file: reject the whole refresh,
   retain old chunks for that file, or mark it unavailable?
4. Which layer owns the database transaction: `save_scan` or its caller?
5. How should concurrent indexing for one URL behave?
6. Which schema changes require migrations, and who runs them?
7. Is SQLite the intended long-term database or only a local learning step?
8. How will users know which revision their citations refer to?
9. What data may be stored from private repositories, and how is access
   controlled?
10. Which constraints belong in the database even if Python already validates
    the values?

## 6. Overall assessment

The current database design is a sound educational baseline: the table
relationships are understandable, citation fields are persisted, complete
index replacement is transactional, and storage functions are testable apart
from the HTTP layer. The all-or-nothing skipped-file policy is clear and
protects the last complete index.

The next database maturity step is not adding more tables. It is making the
existing behavior durable and operationally explicit: migrations, repository
identity, transaction ownership, concurrency policy, freshness metadata,
engine cleanup, and tests against the chosen production database.

This review describes the implementation at the time it was written. Any
future change to the models, storage functions, database configuration, or
indexing policy should be checked against the source and tests again.
