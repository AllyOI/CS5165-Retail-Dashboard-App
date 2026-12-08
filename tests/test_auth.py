"""
Unit tests for Step #2: web server setup, authentication (Username, Email, Password),
protected routes, and blueprint integration.

Run:
    python -m unittest discover -s tests -v
"""
from pathlib import Path
import tempfile
import unittest

from app import create_app


class TestStep2AuthAndServer(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self._tmpdir.name) / "test.db"
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret-key",
                "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.app.config["DB_ENGINE"].dispose()
        self._tmpdir.cleanup()

    def test_health_endpoint_is_public(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json(), {"status": "ok"})

    def test_protected_routes_redirect_to_login(self):
        for path in ("/", "/dashboard", "/search", "/upload"):
            res = self.client.get(path)
            self.assertEqual(res.status_code, 302, f"Expected redirect for {path}")
            self.assertIn("/login", res.headers["Location"])

    def test_login_and_register_contain_required_fields(self):
        for path in ("/login", "/register"):
            res = self.client.get(path)
            body = res.get_data(as_text=True)
            self.assertEqual(res.status_code, 200)
            self.assertIn('name="username"', body)
            self.assertIn('name="email"', body)
            self.assertIn('name="password"', body)

    def test_register_logout_and_login_flow(self):
        # Register
        res = self.client.post(
            "/register",
            data={
                "username": "elliot",
                "email": "elliot@uc.edu",
                "password": "password123",
                "confirm_password": "password123",
            },
            follow_redirects=True,
        )
        body = res.get_data(as_text=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn("Welcome, elliot", body)
        self.assertIn("elliot@uc.edu", body)

        # Duplicate registration rejected after logout
        self.client.post("/logout")
        dup = self.client.post(
            "/register",
            data={
                "username": "elliot",
                "email": "elliot@uc.edu",
                "password": "password123",
                "confirm_password": "password123",
            },
            follow_redirects=True,
        )
        self.assertIn("already registered", dup.get_data(as_text=True))

        # Wrong email or password rejected
        bad = self.client.post(
            "/login",
            data={
                "username": "elliot",
                "email": "wrong@uc.edu",
                "password": "password123",
            },
            follow_redirects=True,
        )
        self.assertIn("Invalid username, email, or password.", bad.get_data(as_text=True))

        # Valid login succeeds
        ok = self.client.post(
            "/login",
            data={
                "username": "elliot",
                "email": "ELLIOT@uc.edu",
                "password": "password123",
            },
            follow_redirects=True,
        )
        self.assertEqual(ok.status_code, 200)
        self.assertIn("Welcome, elliot", ok.get_data(as_text=True))

        # Authenticated routes return 200
        self.assertEqual(self.client.get("/search").status_code, 200)
        self.assertEqual(self.client.get("/upload").status_code, 200)


if __name__ == "__main__":
    unittest.main()
