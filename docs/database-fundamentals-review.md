# Database Fundamentals: A General Review

An independent, vendor-neutral guide to what databases are, how they work,
how to choose among common types, and how to reason about reliability,
performance, and security. This guide is about databases generally; it is not
about any one application or codebase.

## 1. What is a database?

A **database** is an organized collection of data that software can store,
find, change, and protect. A **database management system (DBMS)** is the
software that manages that collection: it accepts requests, checks rules,
coordinates concurrent users, and reads or writes durable storage.

The words are often used loosely:

- **Database:** the organized data itself, or the logical store containing it.
- **DBMS / database server:** the program that manages the data and answers
  queries. Examples include PostgreSQL, MySQL, and MongoDB.
- **Database file:** one possible physical representation, as in SQLite. A
  database can also span many files, disks, or machines.
- **Database service:** a DBMS operated for clients over a network, often
  managed by a cloud provider.

Databases exist because applications need more than variables in memory.
Memory disappears when a process exits, makes sharing difficult, and does not
automatically coordinate simultaneous updates. A DBMS provides persistent
storage, query tools, constraints, transactions, and controlled access.

## 2. The main data concepts

### Data, schema, and records

- **Data** is the stored information: names, dates, amounts, relationships,
  events, or files.
- A **schema** describes the expected structure and rules for data.
- A **record** is one stored item. In a relational database it is usually a
  row; in a document database it may be a JSON-like document.
- A **field** is one named value within a record. Relational databases call
  fields columns; document databases often call them properties.
- A **data type** defines what values a field can hold, such as integer, text,
  date, decimal, boolean, or binary data.

Example library schema:

```text
Book(id, title, author, published_year)
Member(id, name, email)
Loan(id, book_id, member_id, borrowed_at, returned_at)
```

The schema is a model of the domain. It says what information exists and how
parts relate. A good schema represents important rules explicitly instead of
depending on every application caller to remember them.

### Keys and relationships

- A **primary key** uniquely identifies a row. It may be an integer, UUID, or
  another stable key.
- A **foreign key** stores a reference to a row in another table.
- A **unique constraint** says that duplicate values (or duplicate
  combinations of values) are forbidden.
- A **relationship** describes how records connect.

Common relational relationships:

- **One-to-one:** one user has one profile.
- **One-to-many:** one member can have many loans.
- **Many-to-many:** a student can take many courses and a course can have many
  students. This is usually represented with a linking table such as
  `Enrollment(student_id, course_id)`.

In the example, `Loan.book_id` points to `Book.id`, and `Loan.member_id`
points to `Member.id`. Those references let the database connect a loan to
the book and member without copying all their fields into the loan row.

### Constraints and integrity

A **constraint** is a rule the DBMS enforces on stored data. Examples:

- a primary key must be unique;
- a required field cannot be null;
- a price must be non-negative;
- a foreign key must point to an existing row;
- an email address must be unique within a table.

**Data integrity** means that stored information remains valid and internally
consistent. Enforcing critical rules in the database protects the data even
when it is written by a different application, a background job, or a manual
query.

## 3. Major database types

No database type is best for every problem. Choose based on data shape,
queries, consistency needs, operational skill, scale, and cost.

| Type | Data model | Often useful for | Main trade-off |
|---|---|---|---|
| Relational | Tables, rows, columns, relationships | Business records, transactions, reporting with joins | Schema and relationships need deliberate design |
| Document | JSON-like documents | Records with flexible, nested fields | Cross-document relationships and consistency can be harder |
| Key-value | Key maps directly to a value | Caches, sessions, simple lookups | Queries are limited when you need to search inside values |
| Wide-column | Rows organized around partition keys and column families | Large distributed workloads with known access patterns | Data modeling is tied closely to query patterns |
| Graph | Nodes and relationships | Social networks, dependency graphs, connected-path questions | Less convenient for ordinary tabular reporting |
| Time-series | Time-stamped measurements | Metrics, events, sensor readings | Specialized retention and aggregation choices |
| Search engine | Inverted indexes over text and fields | Full-text search, filtering, relevance ranking | Often a derived index, not the authoritative source of truth |
| Vector database/index | Numeric embedding vectors and similarity search | Finding semantically similar text, images, or code | Similarity is approximate and requires evaluation; metadata still matters |
| In-memory database | Data primarily held in RAM | Very fast temporary state or caching | Durability, memory capacity, and restart behavior need attention |

Many products combine several models. A relational database may include JSON
columns or vector search; a search engine may store structured fields. The
important question is the workload, not the product label.

### Relational versus non-relational

Relational databases organize data into tables and make relationships and
constraints central. They usually use SQL. “NoSQL” is a broad label for
non-relational systems, not one single data model; document, key-value,
wide-column, and graph stores behave differently from each other.

Choose relational data when entities have clear relationships, correctness
rules matter, and queries need joins or transactions across records. Consider
a non-relational model when its access pattern or data shape gives a concrete
benefit. “Flexible schema” does not mean “no schema”; it often means the rules
are enforced elsewhere, such as in application code.

## 4. SQL and the basic operations

**SQL** (Structured Query Language) is a language commonly used to define,
read, and modify relational data. The central operations are often summarized
as CRUD:

- **Create:** insert a record.
- **Read:** retrieve records.
- **Update:** change records.
- **Delete:** remove records.

Example SQL:

```sql
CREATE TABLE Member (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE
);

INSERT INTO Member (id, name, email)
VALUES (1, 'Amina', 'amina@example.test');

SELECT id, name
FROM Member
WHERE email = 'amina@example.test';

UPDATE Member
SET name = 'Amina Yusuf'
WHERE id = 1;

DELETE FROM Member
WHERE id = 1;
```

The exact syntax and data types vary among database systems. Applications
should use **parameterized queries** rather than building SQL by joining raw
user input into query strings. Parameterization keeps values separate from
SQL syntax and helps prevent SQL injection.

### Joins

A **join** combines related rows from multiple tables. For example, to list
loans with member and book names:

```sql
SELECT Member.name, Book.title, Loan.borrowed_at
FROM Loan
JOIN Member ON Loan.member_id = Member.id
JOIN Book ON Loan.book_id = Book.id;
```

Joins are powerful, but they should be understood. A missing or incorrect
join condition can produce duplicated rows or a huge result set.

## 5. Database internals: what happens to a query?

Exact internals differ by DBMS, but a typical query follows this path:

```text
Application
   │ sends SQL + parameters
   ▼
Connection / protocol layer
   ▼
Parser and validator
   ▼
Query planner / optimizer
   ▼
Execution engine
   ├─ uses indexes and caches when helpful
   └─ reads/writes data pages
   ▼
Storage engine and durable files
```

1. The application gets a connection and sends a statement and parameters.
2. The DBMS parses the statement and checks names, types, and permissions.
3. The planner considers ways to execute it, such as scanning a table or
   using an index.
4. The executor reads or changes the required rows.
5. The result or error travels back to the application.

The **query plan** is the DBMS's chosen execution strategy. A query that is
logically correct may still be slow if the plan reads too much data. Database
tools often show a plan so developers can see scans, joins, and estimated or
actual row counts.

### Memory and disk

Databases use memory to cache frequently accessed data pages, indexes, and
query work. Durable data is stored on disk or another persistent medium. A
cache can make repeated reads faster, but the database must still preserve its
durability guarantees when data is written.

Many DBMSs keep a **write-ahead log (WAL)** or similar recovery log. The system
records intended changes in a durable log before final data pages are written.
After a crash, the log can help redo committed work and undo incomplete work.
The exact recovery algorithm is database-specific.

## 6. Schema design and normalization

Database design starts with the information and rules the application needs,
not with choosing tables arbitrarily.

### A practical design sequence

1. Identify important entities, such as Book, Member, and Loan.
2. List their fields and decide which values are required.
3. Choose identifiers and relationships.
4. Define constraints that express real rules.
5. List the important queries and update patterns.
6. Choose indexes based on those queries, then measure.
7. Review what happens when records are updated or deleted.

### Normalization

**Normalization** is a set of design ideas for reducing accidental duplication
and update anomalies in relational tables.

Suppose a `Loan` row stores the member's name and email every time a book is
borrowed. If the email changes, many rows must be updated. If one row is
missed, the database disagrees with itself. Storing member data once in
`Member` and referencing it from `Loan` avoids that particular anomaly.

Common normal-form summaries:

- **First normal form (1NF):** fields hold values from a defined domain, not
  repeating lists packed into one cell; rows can be distinguished.
- **Second normal form (2NF):** in tables with composite keys, non-key fields
  depend on the whole key, not just part of it.
- **Third normal form (3NF):** non-key fields depend on the key, the whole key,
  and not on another non-key field.

These are useful lenses, not a goal to follow blindly. **Denormalization**
intentionally duplicates or precomputes data to improve a measured read
workload. It adds consistency work: every copy must be updated correctly.

## 7. Indexes and performance

An **index** is an auxiliary structure that helps the database find rows
without examining every row. A common example is a B-tree index, which keeps
values ordered and supports efficient equality and range lookups. Other index
types support different query shapes.

Indexes can speed up reads but cost:

- extra storage;
- extra work on inserts, updates, and deletes;
- maintenance and cache space;
- possible complexity when selecting the right index.

An index on `Member.email` may help queries filtering by email. It will not
necessarily help a query filtering by a different field. A composite index's
column order can matter for which filters and sorts it supports.

Good performance workflow:

1. Measure the slow operation under realistic data volume.
2. Inspect the query and actual/estimated plan.
3. Check row counts, filters, joins, indexes, and returned data volume.
4. Change one thing at a time.
5. Measure again, including write impact and memory/storage cost.

Avoid adding indexes because a column “might be searched.” Indexes should
serve known access patterns. Also avoid returning every column or every row
when the application needs only a small subset.

## 8. Transactions, concurrency, and ACID

A **transaction** is a group of database operations treated as one unit. It
lets an application say: either all these changes succeed, or none of them
should remain.

The ACID properties are a useful model:

- **Atomicity:** a transaction succeeds as a whole or is rolled back.
- **Consistency:** transactions preserve defined constraints and invariants.
- **Isolation:** concurrent transactions do not produce unacceptable
  interference.
- **Durability:** once committed, data survives the failures the DBMS claims
  to handle.

ACID does not mean “no bugs” or “the data is semantically correct.” The DBMS
can enforce only rules that have been represented in its schema or
transaction logic.

### Concurrent access

Multiple requests may read and write at once. The DBMS coordinates them using
locks, multiversion concurrency control (MVCC), or other mechanisms.

**Isolation levels** describe which effects one transaction may observe from
another. Stronger isolation can simplify reasoning but may reduce concurrency
or cause retries. Weaker isolation can improve throughput but permit effects
such as non-repeatable reads or serialization anomalies. Names and exact
behavior vary by DBMS.

Applications must handle expected conflicts: a unique-key violation, a
serialization failure, a deadlock, or a timeout may require retrying or
returning a clear error. Retrying is safe only if the operation is designed
so that repeating it does not duplicate unintended effects.

## 9. Consistency, availability, replication, and sharding

These terms describe different design choices:

- **Consistency** can mean that reads observe the latest committed write, or
  more broadly that data obeys rules. Distributed systems use the word in
  specific ways, so name the exact guarantee.
- **Availability** means the service can respond to requests. A service may
  remain available while a replica is behind or unreachable.
- **Replication** keeps copies of data on multiple nodes, often for failover
  or read capacity. Replication is not automatically a backup.
- **Sharding** partitions data across machines, often by a key. It can add
  capacity but makes cross-shard queries, transactions, and rebalancing more
  complex.

The CAP theorem is a statement about trade-offs during a network partition in
a distributed system: a system cannot simultaneously guarantee both a
linearizable consistency model and availability for every request across the
partition. It is not a general rule that every database must choose only two
of “consistency, availability, and partition tolerance” in ordinary
operation. Partition tolerance is a reality once nodes communicate over an
unreliable network; the practical decision is how requests behave during that
partition.

Start with a single database when it satisfies the workload. Replication and
sharding solve particular capacity or availability problems, but introduce
operational and correctness costs.

## 10. Backups, recovery, and migrations

### Backups

A **backup** is a recoverable copy of data. A backup strategy should answer:

- How often are backups made?
- How long are they retained?
- Where are they stored, and who can access them?
- How much data loss is acceptable (recovery point objective, RPO)?
- How long can restoration take (recovery time objective, RTO)?
- Has restoration actually been tested?

Replication can copy accidental deletion or corruption to replicas; it is not
a substitute for a historical backup. A backup that has never been restored
is an unproven recovery plan.

### Migrations

A **migration** is a controlled change to database schema or data. Examples:
adding a column, adding a constraint, or backfilling values.

A migration should be reviewed for:

- compatibility with old and new application versions;
- lock duration and table size;
- data cleanup needed before a constraint can be added;
- rollback or forward-recovery strategy;
- behavior if deployment stops halfway through.

For larger systems, migrations are often staged: add a compatible structure,
deploy code that can use both forms, backfill, then remove the old structure.

## 11. Security and privacy

Database security is layered:

1. **Authentication:** establish which person or service is connecting.
2. **Authorization:** limit what that identity can read or change.
3. **Least privilege:** give each application role only required permissions.
4. **Network controls:** limit which hosts can reach the DBMS.
5. **Encryption in transit:** protect network connections where needed.
6. **Encryption at rest:** protect stored media and backups from certain
   physical-access threats.
7. **Secret management:** keep passwords and keys out of source code, logs,
   and public repositories.
8. **Audit and monitoring:** record important access and administrative
   changes without leaking sensitive values.
9. **Input safety:** use parameterized queries and validate application input.
10. **Data minimization and retention:** do not store more sensitive data or
    keep it longer than needed.

Encryption does not replace access control. A compromised application that
has authorized database credentials can still read what those credentials
permit.

## 12. Operations and observability

Operating a database means watching both correctness and resource health.
Useful signals include:

- connection count and pool saturation;
- query latency and slow-query frequency;
- CPU, memory, disk capacity, and I/O;
- lock waits, deadlocks, and transaction duration;
- replication lag, if replicated;
- error and timeout rates;
- backup success and restore test results;
- schema migration status.

Logs and metrics should avoid passwords, tokens, and unnecessary sensitive
query values. Alerts should be tied to user impact or a clear action, not every
small fluctuation.

## 13. How to choose a database

Start from requirements rather than popularity:

1. What data is authoritative, and what shape does it have?
2. What are the most common reads and writes?
3. Which updates must be atomic?
4. What correctness and consistency guarantees are needed?
5. How much data and throughput are expected now and later?
6. What are the latency, availability, and recovery goals?
7. Does the team know how to operate and back up the system?
8. What is the total cost, including hosting, maintenance, migration, and
   engineering time?
9. Can a simpler database meet the needs?

Examples:

- A small local tool may need an embedded database with simple backups.
- A transactional business application may benefit from a relational DBMS.
- A session cache may fit a key-value store, while a relational database
  remains the source of truth.
- A product search feature may maintain a search index derived from primary
  records.
- A semantic search feature may use vector indexes alongside structured
  metadata and access controls.

Many applications use more than one database, but every additional store adds
data synchronization, backup, monitoring, and failure modes. Add one only for
a clear workload need.

## 14. Common misconceptions

- **“NoSQL means no schema.”** Data still has a shape and rules; they may be
  enforced in application code or conventions instead of relational
  constraints.
- **“An index always makes queries faster.”** It can slow writes and may not
  match the query plan.
- **“Replication is a backup.”** Replication usually copies changes, including
  mistakes. Backups preserve recoverable history.
- **“A transaction makes all data correct.”** It protects a group of changes;
  it cannot infer the business rule that was never encoded.
- **“A successful query means a good design.”** It may be slow, insecure,
  incorrect for edge cases, or difficult to recover.
- **“The database is just storage.”** It also coordinates concurrency,
  enforces constraints, plans queries, and participates in the application's
  security and failure model.
- **“The biggest or newest database is safest.”** Operational skill, backups,
  constraints, and workload fit matter more than trendiness.

## 15. Review checklist

When reviewing any database-backed feature, ask:

### Data model

- Are entities and relationships clear?
- Are keys stable and unique at the right scope?
- Are required values and valid ranges enforced?
- Is duplication intentional and maintainable?

### Queries and performance

- Are queries parameterized?
- Do they fetch only needed rows and columns?
- Are joins and indexes aligned with actual access patterns?
- Has the query plan been measured at realistic data volume?

### Correctness and failure behavior

- Which operations need transactions?
- What happens on duplicate writes or concurrent updates?
- Can partial work remain after a failure?
- Are retries safe and bounded?

### Operations and security

- How are credentials stored and rotated?
- Who can read, write, or administer the database?
- How are backups restored and tested?
- How are schema changes deployed?
- What metrics reveal a problem before users report it?

## 16. Questions to check your understanding

1. Explain the difference between a database and a DBMS.
2. What problem does a foreign key solve?
3. Why can normalization prevent update anomalies?
4. What does an index trade in order to speed up some reads?
5. What does a transaction guarantee, and what does it not guarantee?
6. Why is replication not the same as backup?
7. What changes when a system is sharded?
8. Why should schema migrations be tested against existing data?
9. How do authentication and authorization differ?
10. What evidence would you gather before replacing a relational database
    with a document database?

## Conclusion

A database is one part of a larger system. Good database design connects the
shape of data to the application's queries, correctness rules, failure
behavior, security model, and operational capacity. The best design is not
the one with the most features; it is the simplest design that meets the
real requirements and can be operated and recovered reliably.
