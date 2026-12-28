import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from services import app_database, security


STATE = {"profile": {"nome": "Ana"}, "workout_plans": [{"id": "p1"}]}


class AuthTest(unittest.TestCase):
    """Usa SQLite temporario, ou o PostgreSQL de TEST_DATABASE_URL se definido.

    ATENCAO: as tabelas de TEST_DATABASE_URL sao esvaziadas a cada teste.
    """

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(
            os.environ,
            {
                "DATABASE_URL": os.getenv("TEST_DATABASE_URL", ""),
                "FITSAAS_DB_PATH": os.path.join(folder.name, "test.sqlite3"),
                "HERMES_API_KEY": "",
            },
        )
        env.start()
        self.addCleanup(env.stop)

        for limiter in (
            security.login_limiter,
            security.register_limiter,
            security.agent_limiter,
        ):
            limiter._hits.clear()

        context = TestClient(app)
        self.client = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        with app_database._transaction() as db:
            db.execute("DELETE FROM accounts")

    def register(self, email="ana@example.com", state=STATE):
        response = self.client.post(
            "/api/auth/register",
            json={"email": email, "senha": "senha-forte", "state": state},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def login(self, senha, email="ana@example.com"):
        return self.client.post(
            "/api/auth/login", json={"email": email, "senha": senha}
        )

    @staticmethod
    def auth(session):
        return {"Authorization": f"Bearer {session['token']}"}

    def test_all_data_routes_require_session(self):
        public = {"/api/auth/register", "/api/auth/login"}
        checked = 0
        for path, methods in app.openapi()["paths"].items():
            if not path.startswith("/api") or path in public:
                continue
            for method in methods:
                for headers in ({}, {"Authorization": "Bearer invalido"}):
                    if path == "/api/auth/logout" and headers:
                        continue
                    response = self.client.request(
                        method, path, json={}, headers=headers
                    )
                    self.assertEqual(response.status_code, 401, f"{method} {path}")
                checked += 1
        self.assertGreaterEqual(checked, 8)

    def test_login_and_logout(self):
        self.register(email=" Ana@Example.com ")
        self.assertEqual(self.login("errada").status_code, 401)
        self.assertEqual(self.login("x", "nao@existe.com").status_code, 401)
        response = self.login("senha-forte")
        self.assertEqual(response.status_code, 200)
        headers = self.auth(response.json())
        self.assertEqual(self.client.get("/api/state", headers=headers).status_code, 200)
        self.client.post("/api/auth/logout", headers=headers)
        self.assertEqual(self.client.get("/api/state", headers=headers).status_code, 401)

    def test_expired_session_is_rejected(self):
        with patch.object(security, "SESSION_SECONDS", -1):
            session = self.register()
        response = self.client.get("/api/state", headers=self.auth(session))
        self.assertEqual(response.status_code, 401)

    def test_secrets_are_never_stored_or_returned_in_plain_text(self):
        session = self.register()
        with app_database._transaction() as db:
            account = db.execute("SELECT * FROM accounts").fetchone()
            stored = db.execute("SELECT * FROM sessions").fetchone()
        self.assertTrue(account["password_hash"].startswith("scrypt$"))
        self.assertNotEqual(stored["token_hash"], session["token"])
        body = self.client.get("/api/state", headers=self.auth(session)).text
        self.assertNotIn("password", body)
        self.assertNotIn("senha", body)

    def test_accounts_are_isolated(self):
        ana = self.register()
        bia = self.register("bia@example.com", {"profile": {"nome": "Bia"}})
        self.client.put(
            "/api/state",
            headers=self.auth(bia),
            json={"state": {"profile": {"nome": "Nova"}}, "revision": 1},
        )
        state = self.client.get("/api/state", headers=self.auth(ana)).json()["state"]
        self.assertEqual(state["profile"]["nome"], "Ana")
        self.assertEqual(state["workout_plans"], [{"id": "p1"}])

    def test_stale_revision_does_not_overwrite(self):
        headers = self.auth(self.register())
        first = self.client.put(
            "/api/state", headers=headers, json={"state": STATE, "revision": 1}
        )
        self.assertEqual(first.json(), {"revision": 2})
        stale = self.client.put(
            "/api/state", headers=headers, json={"state": {}, "revision": 1}
        )
        self.assertEqual(stale.status_code, 409)
        saved = self.client.get("/api/state", headers=headers).json()
        self.assertEqual(saved["state"]["profile"]["nome"], "Ana")

    def test_register_validation(self):
        self.register()
        for email, senha, expected in (
            ("ana@example.com", "senha-forte", 409),
            ("outra@example.com", "curta", 422),
            ("sem-arroba", "senha-forte", 422),
        ):
            response = self.client.post(
                "/api/auth/register",
                json={"email": email, "senha": senha, "state": {}},
            )
            self.assertEqual(response.status_code, expected)

    def test_oversized_state_is_rejected(self):
        headers = self.auth(self.register())
        big = {"profile": {"nome": "x" * (2 * 1024 * 1024)}}
        response = self.client.put(
            "/api/state", headers=headers, json={"state": big, "revision": 1}
        )
        self.assertEqual(response.status_code, 413)

    def test_login_attempts_are_limited(self):
        self.register()
        for _ in range(10):
            self.assertEqual(self.login("errada").status_code, 401)
        self.assertEqual(self.login("senha-forte").status_code, 429)

    def test_agent_falls_back_and_logs_failure(self):
        headers = self.auth(self.register())
        with self.assertLogs("uvicorn.error", "WARNING"):
            response = self.client.post(
                "/api/agent", headers=headers, json={"message": "oi"}
            )
        self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()
