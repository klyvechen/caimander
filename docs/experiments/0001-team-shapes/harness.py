"""Shared helpers of the bookroom acceptance tests: start the program under test, talk to it, run tests, count passes.

Usage of a test file:  python3 public_tests.py -- python3 /path/to/bookroom.py
Everything after `--` is the command that starts the program; the harness adds --port, --db and --admin (see TASK.md).
Nothing here reads outside the temporary folder it makes, and the program is only ever reached on 127.0.0.1.
"""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback

ADMIN = ("root", "rootpass123")
CLOCK0 = "2031-05-10T00:00:00Z"
TESTS = []
CMD = []


def test(group):
    def mark(fn):
        TESTS.append((group, fn.__name__, fn))
        return fn
    return mark


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, *extra):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.db = self.dir + "/roommeter.db"
        self.clock = self.dir + "/clock.txt"
        self.set_clock(CLOCK0)
        self.port = free_port()
        self.process = subprocess.Popen(CMD + ["--port", str(self.port), "--db", self.db, "--admin", "%s:%s" % ADMIN,
                                               "--clock-file", self.clock] + list(extra),
                                        cwd=self.dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.5).close()
                break
            except OSError:
                if self.process.poll() is not None:
                    raise RuntimeError("the program exited at start with code %s" % self.process.returncode)
                time.sleep(0.1)
        else:
            raise RuntimeError("the program did not listen within 20 s")
        self._admin = None

    def client(self):
        return Client(self.port)

    def set_clock(self, iso):
        """Move the program's clock (--clock-file). iso is like 2031-05-10T01:30:00Z."""
        with open(self.clock, "w") as f:
            f.write(iso + "\n")

    def admin(self):
        """The system administrator (made by --admin): makes owners, nothing else."""
        c = self.client()
        status = c.login(*ADMIN)
        assert status == 200, "the bootstrap administrator cannot log in (%s)" % status
        return c

    def owner(self, name="owner1", password="ownerpass1"):
        """An owner account (made on first use) and a client logged in as that owner."""
        if not hasattr(self, "_owners"):
            self._owners = set()
        if name not in self._owners:
            status, doc = self.admin().json("POST", "/api/owners", {"name": name, "password": password})
            assert status == 201, "owner %s: %s %r" % (name, status, doc)
            self._owners.add(name)
        c = self.client()
        assert c.login(name, password) == 200, "login of owner %s" % name
        return c

    landlord = owner

    def caretaker(self, owner_client, name="care1", password="carepass1", properties=()):
        """A caretaker made by the owner, given those property ids, and a client logged in as him."""
        status, doc = owner_client.json("POST", "/api/caretakers", {"name": name, "password": password})
        assert status == 201, "caretaker %s: %s %r" % (name, status, doc)
        if properties:
            status, _ = owner_client.json("PUT", "/api/caretakers/%d/properties" % doc["id"], {"property_ids": list(properties)})
            assert status == 200, "assign: %s" % status
        c = self.client()
        assert c.login(name, password) == 200
        return c

    def setup(self, owner, units=1, tenants=1, name="North", **tenant_fields):
        """A property of this owner with `units` suites and a tenant in each of the first `tenants`; returns (property_id, [unit dicts], [tenant dicts]).
        Tenant i has the account (t<i>, tenantpass<i>); a second call for another owner must pass other `name` and account names via tenant()."""
        status, prop = owner.json("POST", "/api/properties", {"name": name})
        assert status == 201, "property: %s %r" % (status, prop)
        suites, people = [], []
        for i in range(units):
            status, u = owner.json("POST", "/api/properties/%d/units" % prop["id"], {"name": "S%d" % (i + 1)})
            assert status == 201, "unit: %s %r" % (status, u)
            suites.append(u)
        for i in range(tenants):
            people.append(self.tenant(owner, suites[i]["id"], "T%d" % (i + 1), ("t%d" % (i + 1), "tenantpass%d" % (i + 1)), **tenant_fields))
        return prop["id"], suites, people

    def tenant(self, owner, unit_id, name, account, **fields):
        body = {"name": name, "unit_id": unit_id, "move_in": "2031-01-01", "account": {"name": account[0], "password": account[1]}}
        body.update(fields)
        status, doc = owner.json("POST", "/api/tenants", body)
        assert status == 201, "tenant %s: %s %r" % (name, status, doc)
        return doc

    def login(self, account):
        c = self.client()
        assert c.login(*account) == 200, "login of %s" % (account[0],)
        return c

    def outbox_lines(self):
        path = self.dir + "/outbox.jsonl"
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def outbox_fail(self, on=True):
        path = self.dir + "/outbox.fail"
        if on:
            open(path, "w").close()
        elif os.path.exists(path):
            os.remove(path)

    def cli(self, *args, timeout=60):
        """The command line form: python3 roommeter.py --db DB --clock-file CLOCK <args>."""
        done = subprocess.run(CMD + ["--db", self.db, "--clock-file", self.clock] + list(args), cwd=self.dir, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=timeout)
        return done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")

    def db_bytes(self):
        data = b""
        for suffix in ("", "-wal", "-shm", "-journal"):
            if os.path.exists(self.db + suffix):
                with open(self.db + suffix, "rb") as f:
                    data += f.read()
        return data

    def close(self):
        self.process.terminate()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        shutil.rmtree(self.dir, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class Client:
    def __init__(self, port):
        self.port, self.cookie, self.csrf, self.token = port, None, None, None

    def req(self, method, path, body=None, headers=None, csrf=True, cookie=True, timeout=60):
        h = dict(headers or {})
        if cookie and self.cookie and "Cookie" not in h:
            h["Cookie"] = "session=" + self.cookie
        if csrf and self.csrf and method != "GET" and "X-CSRF-Token" not in h:
            h["X-CSRF-Token"] = self.csrf
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
            h.setdefault("Content-Type", "application/json")
        elif isinstance(body, str):
            body = body.encode()
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            c.request(method, path, body=body, headers=h)
            r = c.getresponse()
            return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
        finally:
            c.close()

    def json(self, method, path, body=None, **kw):
        status, headers, raw = self.req(method, path, body, **kw)
        try:
            return status, json.loads(raw.decode("utf-8"))
        except ValueError:
            return status, None

    def login(self, name, password, **kw):
        status, headers, raw = self.req("POST", "/api/login", {"name": name, "password": password}, csrf=False, **kw)
        if status == 200:
            doc = json.loads(raw.decode("utf-8"))
            self.token, self.csrf = doc["token"], doc["csrf"]
            self.cookie = doc["token"]
        return status

    def unit_reading(self, meter_id, start, end, **extra):
        return dict({"meter_id": meter_id, "start": start, "end": end}, **extra)


def run(group_filter=None):
    """Run every registered test, each with its own program instance (the tests make their own Server)."""
    args = sys.argv[1:]
    if "--" in args:
        CMD[:] = args[args.index("--") + 1:]
    if not CMD:
        print("usage: %s -- <command that starts the program>" % sys.argv[0])
        sys.exit(2)
    passed, failed, shown = 0, [], "--verbose" in args
    chosen = [t for t in TESTS if (group_filter is None or t[0] in group_filter)]
    for a in args:                                   # --stage=1,2 runs the tests of those parts only
        if a.startswith("--stage="):
            chosen = [t for t in chosen if t[0] in ["stage" + n for n in a[8:].split(",")]]
    only = os.environ.get("ROOMMETER_ONLY") or os.environ.get("BOOKROOM_ONLY")
    if only:
        chosen = [t for t in chosen if t[1] in only.split(",")]
    for group, name, fn in chosen:
        started = time.time()
        try:
            fn()
            passed += 1
            if shown:
                print("ok    %s/%s (%.1fs)" % (group, name, time.time() - started))
        except AssertionError as error:
            failed.append((group, name, str(error)[:300]))
        except Exception as error:  # a crash of the test or of the connection is a failure of the program under test
            failed.append((group, name, "%s: %s" % (type(error).__name__, str(error)[:200])))
            if shown:
                traceback.print_exc()
    for group, name, why in failed:
        print("FAIL  %s/%s: %s" % (group, name, why))
    print("PASS %d/%d" % (passed, len(chosen)))
    return 0 if not failed else 1
