# System Thinking Workbook: Ask Your Repo

A self-study guide for learning to reason about software as a connected
system. It uses the actual Ask Your Repo project as a practice ground. You do
not need to finish the project before using this workbook.

## How to use this workbook

Use a notebook or a copy of the templates below. Spend about 20–30 minutes on
one exercise at a time. When you make a claim, label it as one of:

- **Fact:** supported by code, a test, or a measured run.
- **Assumption:** believed to be true but not checked yet.
- **Hypothesis:** a prediction that needs an experiment.
- **Decision:** a chosen behavior, including its trade-off.

The goal is not to sound complicated. The goal is to notice connections,
predict consequences, and explain what evidence would change your mind.

In this workbook, “dangerously intelligent” means **hard to fool**: you can
spot hidden assumptions, follow effects across boundaries, and distinguish a
working test fake from a real capability.

## The project map

```text
LOCAL REPOSITORY
  └─ index_repository
       ├─ find Python files
       ├─ read and parse source
       ├─ make chunks with paths and line ranges
       └─ save a complete scan to SQLite

QUESTION
  └─ /query or /answer
       ├─ load stored chunks
       ├─ keyword_search ranks evidence
       ├─ build_prompt formats question and evidence
       ├─ /query returns prompt + evidence
       └─ /answer calls an injected model function
              └─ citation validator removes unsupported locations
```

The project currently has no real model provider configured. The fake model in
tests returns fixed text so the application flow can be checked without a
paid service. The environment-based app therefore returns 503 from `/answer`
until a model callable is supplied.

## A repeatable reasoning loop

For every feature, use this six-step loop:

1. **Name the goal.** What problem is this part solving?
2. **Draw the boundary.** What is inside this part and outside it?
3. **Trace the flow.** What data comes in, changes, and goes out?
4. **Break the happy path.** What if input is wrong, missing, stale, huge, or
   unavailable?
5. **Find evidence.** Which test, metric, log, or observation checks it?
6. **Explain the trade-off.** What did the design make safer or simpler, and
   what did it make harder?

Do not jump from “the code ran” to “the system works.” Scope each claim. For
example: “The query route returned the expected chunk for this fixture and
question” is more defensible than “search is accurate.”

# Part I — Learn to see the system

## Lesson 1: Boundaries and responsibilities

A **system boundary** is the line around the part you are discussing. The same
project can be viewed at several scales: one function, one component, the HTTP
application, the developer's machine, or the application plus future external
services.

### Exercise 1A — Draw three boundaries

Draw three boxes and write what is inside and outside each:

1. `chunk_repo`.
2. A `POST /query` from HTTP request to HTTP response.
3. The developer workflow from obtaining a repository to viewing evidence.

Label arrows with actual values, not just “data.” Examples: `root: Path`,
`ChunkScan`, `repository_url: str`, `question: str`, `list[dict]`.

### Exercise 1B — Responsibility test

For each component, finish: “This component is responsible for ___; it is not
responsible for ___.”

- Walker
- Extractor
- Chunker
- Storage
- Retriever
- Prompt builder
- Citation validator
- API route

Then find where two responsibilities meet. Connections are common bug sites.
For example, storage maps `Chunk.id` into database field `chunk_id`; a wrong
mapping can break persistence even if each model works alone.

### Check

A useful boundary map has a caller, callee, named inputs and outputs, and at
least one error path. If every box says “does the whole project,” the
boundaries are too vague.

## Lesson 2: Trace information, not just function calls

For ingestion, information changes form:

```text
folder path → relative file paths → decoded source strings → AST nodes
            → Chunk objects → Repository/File/Chunk database rows
```

At each arrow, ask: what was added, discarded, assumed, and recoverable?

### Exercise 2A — Trace one function

Use this file:

```python
from time import time

def token_is_expired(token, now):
    return now >= token["expires_at"]
```

Write the function chunk's path, kind, local and qualified name, line range,
text, ID inputs, and database fields. Then answer: is the original byte
encoding stored? Are original line endings stored? Why?

### Exercise 2B — Trace one question

Follow this request through the system:

```json
{
  "repository_url": "local://demo",
  "question": "Where does the code check token expiry?",
  "top_k": 5
}
```

Write each step and its output type:

```text
HTTP JSON → Pydantic request → SQLAlchemy session → Chunk list
          → ranked result dictionaries → prompt string → JSON response
```

For `/query`, stop at prompt and evidence. For `/answer`, add the injected
model function and citation validator.

### Check

`prepare_query` checks that the repository exists, loads chunks, searches, and
builds a prompt. It returns `(prompt, results)`. `/query` returns both.
`/answer` sends the prompt to a callable and returns answer, evidence, and
rejected citations.

## Lesson 3: Separate state from flow

A **flow** is something moving or happening. A **stock** is something that
accumulates and remains available. Here, a `ChunkScan` is temporary in-memory
data; SQLite rows are persistent indexed state; query results and prompts are
temporary request data.

```text
source folder ──indexing flow──► [stored repository index]
question ───────query flow─────► [temporary evidence + prompt]
```

### Exercise 3A — Ask about the stock

1. What remains after the app process stops?
2. What is recomputed for every question?
3. What happens to the old stock after a complete re-index?
4. What happens when the new scan has a skipped file?
5. What happens if the schema changes but no migration runs?

### Exercise 3B — Staleness timeline

Write a timeline with: source changes, a question arrives, and a re-index
occurs. Which version does retrieval use at each point? What could the
optional `revision` field tell us? What does the current code not do
automatically?

### Check

The database stores one current row per repository URL. A complete scan
replaces it inside a transaction. A scan with skipped files is returned but
not saved; the old index remains and may now be stale. `revision` is recorded
only if supplied; the code does not inspect Git automatically.

## Lesson 4: Follow failures across boundaries

A failure is not fully handled just because one function catches it. Follow
what the next component sees and what the user sees.

### Worked example — A syntax error during indexing

Assume a good index exists for `local://demo`. A new scan finds three files;
one has invalid Python syntax.

1. `chunk_repo` catches the syntax error for that file.
2. It adds `{file, error_type, message}` to `scan.skipped`.
3. It still returns chunks from the parseable files.
4. `index_repository` sees a non-empty skip list.
5. It does not call `save_scan`.
6. The old database index remains.
7. `/index` returns `indexed: false` with the skipped-file record.
8. A later query can still return old evidence, even though the folder changed.

The decision favors **availability and avoiding partial replacement** over
automatically refreshing all good files. The cost is possible stale results.
That is a system trade-off, not just exception handling.

### Exercise 4A — Failure propagation table

Fill this table using code. Name where the failure is handled.

| Failure | First component that sees it | Does the whole operation stop? | What caller/API sees |
|---|---|---|---|
| Root folder missing |  |  |  |
| One Python file has syntax error |  |  |  |
| Repository URL absent from DB |  |  |  |
| `top_k` is 0 |  |  |  |
| Database not configured |  |  |  |
| `/answer` has no model callable |  |  |  |
| Citation path was invented |  |  |  |

### Exercise 4B — Invariants

An **invariant** is a rule the system tries to keep true. Start with these and
add your own:

- A chunk's text and line range come from the same parsed source string.
- A partial scan does not replace a complete saved index.
- A recognized citation is accepted only if its location lies inside retrieved
  evidence.
- A query URL must identify an indexed repository.
- The index route's resolved path must remain under the allowed root.

For each invariant, ask whether it is enforced by a test, database constraint,
or only by prompt wording.

### Check

A missing root raises a filesystem error. A bad source file becomes a skip
record. An unknown repo becomes HTTP 404. Pydantic rejects invalid `top_k`
with 422. Missing DB/model configuration is 503. A recognized unsupported
citation is removed and returned in `rejected_citations`.

## Lesson 5: Transactions and reversibility

Replacing an index involves deleting old rows and inserting new ones. Without
a transaction, a crash between these steps could leave no index or a partial
index.

```text
BEGIN
  delete old repository (if present)
  flush delete so unique URL is free
  add new repository/files/chunks
COMMIT
```

`flush` sends SQL inside the transaction; it is not commit. If a later write
fails before commit, rollback restores the old rows and discards the new rows.

### Exercise 5A — Failure injection

Imagine the new insert fails after the old row was flushed for deletion.
Predict the final database state. What test could prove your prediction?

### Exercise 5B — Reversibility

Classify each as easy, costly, or hard to reverse:

- Build chunks in memory.
- Commit an index replacement.
- Publish an answer to a user.
- Delete a database file.
- Send repository code to a hosted model.
- Apply a database migration.

Designers often validate before committing durable state and retain a known-
good state until the replacement is ready. The project applies this to
partial scans and transactions.

## Lesson 6: Feedback loops, delays, and metrics

A **feedback loop** occurs when an outcome changes future behavior. The
intended retrieval improvement loop is:

```text
change search → run fixed questions → inspect Recall@k and MRR@k
     ▲                                         │
     └──────── use individual misses to improve ┘
```

The evaluator uses a small synthetic dataset. A high score there is weak
evidence about arbitrary repositories. A measurement only guides decisions
when it represents the real goal.

### Exercise 6A — Metric trap

Suppose you improve Recall@5 on the tiny fixture, but users say retrieved
evidence is worse. Give three possible causes. Consider dataset
representativeness, expected-chunk labels, question-level hit rate, precision,
latency, and per-question regressions.

### Exercise 6B — Design a measurement plan

Without coding, propose:

1. Three kinds of repository.
2. Five kinds of question.
3. How expected source chunks will be reviewed.
4. Which metrics matter and why.
5. What counts as a regression.
6. How to separate relevant evidence from a good final answer.

Keep per-question results; one average can hide a failure class.

### Check

This implementation's Recall@k is a **question-level hit rate**: a question
counts as a hit if at least one expected chunk is in the first `k`. It is not
the conventional fraction of all relevant documents retrieved when multiple
targets exist. MRR@k rewards finding the first acceptable result near rank 1.
Unanswerable examples are excluded from the denominators.

## Lesson 7: Interfaces and contracts

An interface is a promise at a boundary.

| Operation | Input contract | Output contract |
|---|---|---|
| `find_python_files` | Existing directory | Sorted relative `.py` paths; root errors raise |
| `chunk_repo` | Repository folder | `ChunkScan(chunks, skipped)` |
| `save_scan` | Session, URL, revision, complete scan | Saved graph; partial scan rejected |
| `keyword_search` | Chunks, question, positive `top_k` | Ranked copies with scores |
| `prepare_query` | Session, indexed URL, question | Prompt string and results |
| `validate_citations` | Answer and retrieved chunks | Clean answer and rejected-citation list |
| `POST /index` | URL, relative path, revision | Indexed flag, count, skipped records |
| `POST /query` | URL, question, `top_k` 1–20 | Prompt and evidence |

### Exercise 7A — Contract mismatch

The chunk model calls its ID `id`; the DB model calls it `chunk_id`. Why is
that okay with an explicit mapping? What happens if a developer assumes the
names are interchangeable?

### Exercise 7B — Change impact

Choose one change: rename `Chunk.path`; make line ranges exclusive; add a new
chunk kind; define repository identity as URL plus revision; change `/query`
response JSON. List affected producers, consumers, tests, docs, and stored
data. This is **change impact analysis**.

## Lesson 8: Leverage points and tests

A **leverage point** is a place where a small change can improve or damage
many downstream behaviors. Examples here:

- source decoding affects parsing, text, and citations;
- chunk boundaries affect retrieval and citation precision;
- metadata names affect ranking and answer labels;
- repository identity affects replacement and lookup;
- prompt structure affects model behavior;
- evaluation labels affect which changes appear successful.

### Exercise 8A — Rank leverage points

Rank those points for this project. For each, write one failure and one test
or measurement that would detect it. Defend the ranking in terms of project
goals.

### Exercise 8B — Test pyramid

For citation validation, design:

1. A unit test for a valid citation.
2. A unit test for an invented path.
3. An integration test through `answer_question` with a fake model.
4. An API test through `POST /answer`.

Explain what each catches that the others do not. Unit tests are focused;
integration tests test connections; API tests test the external contract. None
alone proves that the model's claim is true.

# Part II — Independent practice plan

## Suggested 10-session path

| Session | Focus | Deliverable |
|---:|---|---|
| 1 | System boundaries | Ingestion and query diagrams |
| 2 | Source-to-chunk trace | Field-by-field trace table |
| 3 | Save/load trace | Repository/file/chunk row sketch |
| 4 | BM25-style ranking | Example term matches and ranking intuition |
| 5 | HTTP flow | Request/response sequence diagrams |
| 6 | Partial scan failure | Failure table and trade-off |
| 7 | Citation checker | Valid, invalid, malformed, absent cases |
| 8 | Staleness and transactions | Timeline and recovery plan |
| 9 | Evaluation critique | Improved evaluation proposal |
| 10 | Oral defense | Five-minute system explanation |

At each session's end, write:

1. “The system does ___.”
2. “It can fail when ___.”
3. “I know this because ___.”

## Scenario cards

Trace cause → effect → response. Do not stop at the first function.

### A. The query returns no evidence

Is the repository missing, indexed with no chunks, or indexed with chunks
that do not match? Which response differs? Where would you inspect first?

### B. A citation has the wrong line

Could the cause be source reading, AST positions, slicing, DB mapping,
retrieval metadata, model output, or validation? Name a test for each boundary.

### C. A source file changes after indexing

What does a query return before re-indexing? Does current code detect the
change? What could hashes or Git revisions add? What complexity comes with
incremental updates?

### D. A malformed file appears

Does scanning continue? What does `/index` report? Is the old index retained?
What does the next query see? Explain freshness versus availability.

### E. A request supplies `path: "../../secrets"`

Which component checks it? Why resolve the path first? What security controls
are still absent before public deployment?

### F. A fake model returns nonsense with a real citation

Will the validator reject it? Why not? What would be needed to assess whether
the cited code supports the claim?

### G. A search change wins on the fixture but loses with users

Which feedback assumption failed? What evidence would you gather before
changing ranking again?

# Part III — Reusable templates

## System trace template

```text
Goal:
System boundary:
Trigger:
Input (name, type, example):
Steps (in order):
State read:
State changed:
Output (name, type, example):
Assumptions:
Failure paths:
Who observes each failure:
Tests or measurements:
Trade-off:
Open question:
```

## Change-impact template

```text
Proposed change:
Why:
Directly affected components:
Upstream producers:
Downstream consumers:
Stored-data/schema impact:
API/client impact:
Failure behavior changed:
Tests to update/add:
Docs to update:
Rollback plan:
```

## Scenario answer hints

Use these only after writing your own explanation.

- **A:** An unknown URL raises `ValueError`, mapped to 404. An indexed empty
  repository and a no-match search both produce an empty evidence list and a
  no-evidence prompt. Inspect stored chunks and search terms to tell them apart.
- **B:** Check source text and line splitting, AST range, chunk range/text, DB
  mapping, result metadata, model output, and validator in order. A round-trip
  test and a bad-citation test cover different boundaries.
- **C:** Queries use stored chunks until re-index. There is no automatic
  freshness check. Hashes/revisions could detect changes; incremental updates
  add consistency complexity.
- **D:** The bad file is recorded, scan continues, and `index_repository` does
  not save the partial scan. The old index remains and may be stale.
- **E:** The route resolves the candidate and checks it is within the allowed
  root. Authentication, rate limits, deployment binding, and further path
  hardening still need work before exposure.
- **F:** A valid path/range passes because the validator checks location, not
  whether code entails the answer. Claim-level evidence checking or reviewed
  evaluation is needed.
- **G:** The fixture may not represent real questions; labels or metric may be
  too narrow; an average may hide a question category regression. Add reviewed
  independent repositories and inspect each case.

## Oral defense checklist

Practice each answer in plain language, then at code depth:

- What happens to one `.py` file during ingestion?
- Why use AST rather than one regex for functions?
- How are nested names and decorators handled?
- What makes a chunk's citation range trustworthy?
- How are repository, file, and chunk database rows connected?
- Why do transactions matter when replacing an index?
- What raises a keyword-search score?
- What can the prompt protect against, and what can it not guarantee?
- What exactly does citation validation check?
- What does the fake model test prove and not prove?
- What would be needed to connect a real model safely?
- What evidence says the current retrieval baseline is useful?
- What are the top three production gaps?

If you can answer these while naming the relevant component and limits of the
evidence, you are reasoning about the system rather than memorizing filenames.
