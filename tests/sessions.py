"""Signed-in test sessions: one TestClient per person, like separate phones.

    shed = Shed(create_app(db_path=":memory:"))
    shed.weaver("Ganesh").post("/api/parse", json=...)   # signed in as Ganesh
    shed.owner().get("/api/owner/summary")               # signed in as the owner

All sessions sign in to the demo shed through /api/auth/demo.
"""

from fastapi.testclient import TestClient

from app import db

DEMO_PIN = "1234"


class Shed:
    def __init__(self, app):
        self.app = app
        self.sessions: dict[tuple, TestClient] = {}
        self.last: TestClient | None = None        # whoever acted most recently
        self.entry_session: dict[int, TestClient] = {}  # entry id -> who logged it

    @property
    def conn(self):
        return self.app.state.conn

    def _session(self, key: tuple, body: dict) -> TestClient:
        if key not in self.sessions:
            c = TestClient(self.app)
            r = c.post("/api/auth/demo", json=body)
            assert r.status_code == 200, r.text
            self.sessions[key] = c
        self.last = self.sessions[key]
        return self.last

    def owner(self) -> TestClient:
        return self._session(("owner",), {"role": "owner"})

    def weaver(self, name: str) -> TestClient:
        return self._session(("weaver", name), {"role": "weaver", "weaver": name})

    def as_role(self, role: str, weaver: str | None = "Ganesh") -> TestClient:
        return self.owner() if role == "owner" else self.weaver(weaver or "Ganesh")

    def anonymous(self) -> TestClient:
        return TestClient(self.app)

    # Plain requests: owner pages as the owner, anything else as whoever acted last.
    def _pick(self, path: str) -> TestClient:
        if path.startswith("/api/owner"):
            return self.owner()
        return self.last or self.weaver("Ganesh")

    def get(self, path, **kw):
        return self._pick(path).get(path, **kw)

    def post(self, path, **kw):
        return self._pick(path).post(path, **kw)

    def weaver_id(self, name: str) -> int:
        return db.get_weaver(self.conn, db.demo_shed_id(self.conn), name)["id"]
