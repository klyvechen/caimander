"""SQLite (WAL) and its migrations (SPEC 16.2). Time is UTC text `YYYY-MM-DDTHH:MM:SSZ`. Likes and favourites carry no time."""
import contextlib
import os
import sqlite3
import time

ROLES = "('user', 'maintainer', 'admin')"
STATES = "('draft', 'pending', 'returned', 'approved', 'pr_open', 'published', 'scan_failed', 'closed', 'withdrawn')"

MIGRATIONS = [(1, """
CREATE TABLE users (
  id INTEGER PRIMARY KEY, github_id INTEGER NOT NULL UNIQUE, login TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'user' CHECK (role IN %(roles)s),
  github_created TEXT NOT NULL, created TEXT NOT NULL, last_signin TEXT);
CREATE TABLE sessions (
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created TEXT NOT NULL, expires TEXT NOT NULL);
CREATE INDEX sessions_user ON sessions(user_id);
CREATE TABLE oauth_attempts (
  state_hash TEXT PRIMARY KEY, verifier TEXT NOT NULL, expires TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE consents (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, notice_version TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE submissions (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  state TEXT NOT NULL CHECK (state IN %(states)s), workflow BLOB NOT NULL, content_hash TEXT NOT NULL,
  scan_result TEXT, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE INDEX submissions_user ON submissions(user_id);
CREATE INDEX submissions_state ON submissions(state);
CREATE TABLE reviews (
  id INTEGER PRIMARY KEY, submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
  maintainer_id INTEGER NOT NULL, decision TEXT NOT NULL CHECK (decision IN ('approve', 'return')),
  reason TEXT, hash_approved TEXT, at TEXT NOT NULL);
CREATE TABLE workflow_owners (workflow_id TEXT PRIMARY KEY, owner_github_id INTEGER);
CREATE TABLE reservations (
  workflow_id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires TEXT NOT NULL);
CREATE TABLE likes (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, workflow_id TEXT NOT NULL, PRIMARY KEY (user_id, workflow_id));
CREATE TABLE favourites (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, workflow_id TEXT NOT NULL, PRIMARY KEY (user_id, workflow_id));
CREATE TABLE blocks (id_hash TEXT PRIMARY KEY, reason_code TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE deletions (id_hash TEXT PRIMARY KEY, at TEXT NOT NULL);
CREATE TABLE audit (id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, target TEXT);
""" % {"roles": ROLES, "states": STATES}),
    # The sign-in attempt is bound to the browser that started it by a handle in a short-lived cookie (only its hash is kept).
    (2, "ALTER TABLE oauth_attempts ADD COLUMN handle_hash TEXT NOT NULL DEFAULT '';\nCREATE INDEX oauth_attempts_expires ON oauth_attempts(expires);"),
    # The maintainers file as the worker last copied it, and when. Decisions read only this, never `users.role`.
    (3, """
CREATE TABLE role_cache (github_id INTEGER PRIMARY KEY, role TEXT NOT NULL CHECK (role IN ('maintainer', 'admin')));
CREATE TABLE maintainer_sync (id INTEGER PRIMARY KEY CHECK (id = 1), synced_at TEXT, refresh_requested INTEGER NOT NULL DEFAULT 0);
INSERT INTO maintainer_sync (id) VALUES (1);
"""),
    # Limits and the pause switch (SPEC 16.12). Counters are keyed hashes or account ids, kept 24 hours.
    (4, """
CREATE TABLE rate_events (rule TEXT NOT NULL, key TEXT NOT NULL, at INTEGER NOT NULL);
CREATE INDEX rate_events_key ON rate_events(rule, key, at);
CREATE TABLE intake_state (id INTEGER PRIMARY KEY CHECK (id = 1), paused INTEGER NOT NULL DEFAULT 0, changed_at TEXT);
INSERT INTO intake_state (id) VALUES (1);
"""),
    # Submissions (SPEC 16.15): the id of the workflow, the licence and notice statements with their time, the hash a return
    # was made on (an unchanged resubmission is refused), and the contributors a maintainer has yet to confirm.
    (5, """
ALTER TABLE submissions ADD COLUMN workflow_id TEXT NOT NULL DEFAULT '';
ALTER TABLE submissions ADD COLUMN licence_at TEXT;
ALTER TABLE submissions ADD COLUMN notice_version TEXT;
ALTER TABLE submissions ADD COLUMN returned_hash TEXT;
ALTER TABLE submissions ADD COLUMN claimed TEXT NOT NULL DEFAULT '[]';
CREATE INDEX submissions_workflow ON submissions(workflow_id);
"""),
    # One live submission per workflow id, whatever the code does (SPEC 16.15).
    (6, """
CREATE UNIQUE INDEX submissions_live ON submissions(workflow_id)
  WHERE workflow_id != '' AND state IN ('draft', 'pending', 'returned', 'approved', 'pr_open', 'scan_failed', 'closed');
"""),
    # The contributors a maintainer has confirmed (SPEC 16.16).
    (7, "ALTER TABLE submissions ADD COLUMN confirmed TEXT NOT NULL DEFAULT '[]';"),
    # Who confirmed a contributor (GitHub numeric ids): the same person may not then approve it (SPEC 16.16).
    (8, "ALTER TABLE submissions ADD COLUMN confirmed_by TEXT NOT NULL DEFAULT '[]';"),

    # The pull request (SPEC 16.17), the comments and review texts of maintainers taken from it, and the back-off of a failing job.
    (9, """
ALTER TABLE submissions ADD COLUMN pr_number INTEGER;
ALTER TABLE submissions ADD COLUMN pr_branch TEXT;
ALTER TABLE submissions ADD COLUMN close_reason TEXT;
ALTER TABLE submissions ADD COLUMN pr_fail INTEGER NOT NULL DEFAULT 0;
ALTER TABLE submissions ADD COLUMN pr_next TEXT;
ALTER TABLE submissions ADD COLUMN pr_retry INTEGER NOT NULL DEFAULT 0;
CREATE TABLE pr_notes (
  submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE, kind TEXT NOT NULL, note_id INTEGER NOT NULL, github_id INTEGER NOT NULL,
  body TEXT NOT NULL, updated TEXT NOT NULL, PRIMARY KEY (submission_id, kind, note_id));
"""),
    # The published workflows as the worker last read them from the files, and the search index over them (SPEC 16.18).
    (10, """
CREATE TABLE published (workflow_id TEXT PRIMARY KEY, title_en TEXT NOT NULL, title_zh TEXT NOT NULL, summary_en TEXT NOT NULL,
  summary_zh TEXT NOT NULL, industry TEXT NOT NULL, agents INTEGER NOT NULL);
CREATE VIRTUAL TABLE search_index USING fts5(workflow_id UNINDEXED, title, summary, roles, tokenize = 'unicode61 remove_diacritics 2');
CREATE TABLE index_state (id INTEGER PRIMARY KEY CHECK (id = 1), fingerprint TEXT, built TEXT);
INSERT INTO index_state (id) VALUES (1);
"""), (11, """
CREATE TABLE stray_check (id INTEGER PRIMARY KEY CHECK (id = 1), due INTEGER NOT NULL);
INSERT INTO stray_check (id, due) VALUES (1, 0);
"""), (12, "autoincrement"), (13, """
ALTER TABLE oauth_attempts ADD COLUMN lang TEXT;
""")]


def _autoincrement(conn):
    """Migration 12: `users` and `submissions` never give an id again after a row is deleted (an audit entry or a record line that names
    `submission:7` must not come to mean somebody else's). SQLite cannot change a key in place, so each table is made again from its own
    definition, with the rows copied, the way SQLite's documentation describes (the caller has foreign keys off and a transaction open)."""
    for table in ("users", "submissions"):
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()[0]
        indexes = [r[0] for r in conn.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = ? AND sql IS NOT NULL", (table,))]
        if "id INTEGER PRIMARY KEY," not in sql:
            raise sqlite3.DatabaseError("unexpected definition of " + table)
        conn.execute(sql.replace("CREATE TABLE %s" % table, "CREATE TABLE %s_new" % table, 1).replace("id INTEGER PRIMARY KEY,", "id INTEGER PRIMARY KEY AUTOINCREMENT,", 1))
        conn.execute("INSERT INTO %s_new SELECT * FROM %s" % (table, table))
        conn.execute("DROP TABLE %s" % table)
        conn.execute("ALTER TABLE %s_new RENAME TO %s" % (table, table))
        for statement in indexes:
            conn.execute(statement)


class Unsupported(Exception):
    """This SQLite has no FTS5 with the tokenizer the search index needs (SQLite 3.27 or newer): the service does not start."""


def check_support():
    if sqlite3.sqlite_version_info < (3, 27, 0):
        raise Unsupported()
    probe = sqlite3.connect(":memory:")
    try:
        probe.execute("CREATE VIRTUAL TABLE t USING fts5(x, tokenize = 'unicode61 remove_diacritics 2')")
    except sqlite3.Error:
        raise Unsupported()
    finally:
        probe.close()


class TooNew(Exception):
    """The file was made by a newer version of the service: it is not touched."""


def connect(path):
    """New files are made 0600 before SQLite sees them, and SQLite gives -wal and -shm the mode of the main file. An existing
    file keeps the mode it has (in production the web process and the worker share it: 0660 and a group of their own)."""
    os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
    conn = sqlite3.connect(path, isolation_level=None, timeout=10)      # explicit transactions: a migration is all or nothing
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA secure_delete = ON")       # a deleted row is overwritten with zeros, not left in the free pages (SPEC 16.19)
    for attempt in range(100):          # the first switch to WAL needs the file to itself; another process may be doing the same
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            break
        except sqlite3.OperationalError:
            if attempt == 99:
                raise
            time.sleep(0.05)
    conn.row_factory = sqlite3.Row
    return conn


@contextlib.contextmanager
def immediate(conn):
    """One BEGIN IMMEDIATE ... COMMIT around a check and the write that depends on it (SPEC 16.12): the intake guard and the row
    it allows must be in the same one, or twelve requests at once all pass a cap of three."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def _run_autoincrement(conn, version):
    """Migration 12 with foreign keys off (dropping the parent table would otherwise take its children with it), one transaction, and a
    check of every foreign key before it is committed. True when this process did it."""
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if conn.execute("SELECT 1 FROM schema_migrations WHERE version = ?", (version,)).fetchone():
                conn.execute("ROLLBACK")                  # the other process did it while this one waited for the lock
                return False
            _autoincrement(conn)
            if conn.execute("PRAGMA foreign_key_check").fetchall():
                raise sqlite3.DatabaseError("foreign keys broken by migration %d" % version)
            conn.execute("INSERT INTO schema_migrations VALUES (?)", (version,))
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    return True


def migrate(conn):
    """Apply what is missing, in order, each in one transaction; safe to run again. Returns the versions applied now."""
    check_support()
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY)")
    done = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    if done - {v for v, _ in MIGRATIONS}:
        raise TooNew()
    applied = []
    for version, script in MIGRATIONS:
        if version in done:
            continue
        if script == "autoincrement":
            if _run_autoincrement(conn, version):
                applied.append(version)
            continue
        try:
            # IMMEDIATE takes the write lock first, so two processes starting together do not both run the script.
            conn.executescript("BEGIN IMMEDIATE;\n%s\nINSERT INTO schema_migrations VALUES (%d);\nCOMMIT;" % (script, version))
        except sqlite3.Error:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            if version in {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}:
                continue                # the other process finished it first
            raise
        applied.append(version)
    return applied
