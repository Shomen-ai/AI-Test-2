"""Доменная авторизация и первая регистрация на временной SQLite без доступа к AD."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import secrets
import ssl
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from ldap3.core.exceptions import LDAPSocketOpenError

from app.core import config, db
from app.main import app
from app.modules.auth import ldap_auth, service


class DomainLoginTest(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(
            config, DB_DRIVER="sqlite", SQLITE_PATH=home/"db.sqlite", JOBS_PATH=home/"jobs.sqlite",
            SERVICE_KEY_HASHES={}, MODELS_DIR=home, ADMIN_IDS=frozenset(),
            LDAP_URL="ldaps://directory.example.test:636", LDAP_DOMAIN="example.test",
            LDAP_BASE_DN="", LDAP_USER_ATTR="sAMAccountName", LDAP_TIMEOUT=4,
            LDAP_CA_FILE="", LDAP_NETBIOS="EXAMPLE", create=True,
        ))
        self.client = self.enterContext(TestClient(app))
        self.conn = self.enterContext(patch("ldap3.Connection"))
        self.link = self.conn.return_value
        self.link.bind.return_value = True
        self.password = secrets.token_urlsafe(24)

    def send(self, name="operator", action="login"):
        return self.client.post("/api/auth/" + action, json={"username": name, "password": self.password})

    def me(self, response):
        return self.client.get("/api/auth/me", headers={"Authorization": "Bearer " + response.json()["token"]})

    def test_domain_registration_after_bind_only(self):
        self.assertEqual(self.client.get("/api/auth/mode").json(), {"ldap": True})
        self.assertEqual(self.send(action="register").status_code, 403)
        self.assertIsNone(ldap_auth.authenticate("operator", ""))
        self.conn.assert_not_called()
        self.link.bind.return_value = False
        self.link.result = {"description":"invalidCredentials", "result":49}
        self.assertEqual(self.send().status_code, 401)
        self.assertEqual(db.query_all("SELECT id FROM dpis_users"), [])
        self.assertEqual(db.query_all("SELECT token FROM dpis_sessions"), [])
        self.link.bind.return_value = True
        first = self.send()
        self.assertEqual(first.status_code, 200)
        user = self.me(first).json()
        self.assertFalse(user["is_admin"])
        self.assertEqual(db.query_all("SELECT username, salt, password_hash FROM dpis_users"),
                         [{"username":"operator", "salt":None, "password_hash":None}])
        for alias in ("Operator", "operator@EXAMPLE.TEST", r"EXAMPLE\Operator"):
            response = self.send(alias)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["username"], "operator")
            self.assertEqual(user, self.me(response).json())
        self.assertEqual(self.link.bind.call_count, 5)
        self.assertEqual(self.conn.call_args.kwargs["user"].lower(), "operator@example.test")

    def test_foreign_domain_rejected_before_connection(self):
        for alias in ("operator@other.test", r"OTHER\operator"):
            self.assertEqual(self.send(alias).status_code, 401)
        self.conn.assert_not_called()

    def test_short_name_without_configured_domain(self):
        with patch.multiple(config, LDAP_DOMAIN="", LDAP_NETBIOS=""):
            self.assertEqual(self.send().status_code, 200)
            self.assertEqual(self.conn.call_args.kwargs["user"], "operator")
            self.assertEqual(self.send("operator@other.test").status_code, 401)
            self.assertEqual(self.send(r"EXAMPLE\operator").status_code, 401)
        self.assertEqual(self.link.bind.call_count, 1)

    def test_secure_connection_and_optional_lookup(self):
        with patch.object(config, "LDAP_BASE_DN", "DC=example,DC=test"):
            self.link.search.side_effect = LDAPSocketOpenError()
            self.assertEqual(self.send().status_code, 200)
        server = self.conn.call_args.args[0]
        self.assertTrue(server.ssl)
        self.assertEqual(server.tls.validate, ssl.CERT_REQUIRED)
        self.assertFalse(self.conn.call_args.kwargs["auto_referrals"])
        self.assertEqual(self.conn.call_args.kwargs["receive_timeout"], 4)
        self.link.start_tls.assert_not_called()
        self.link.unbind.assert_called_once()

    def test_plain_url_must_negotiate_starttls_before_bind(self):
        with patch.object(config, "LDAP_URL", "ldap://directory.example.test:389"):
            self.link.start_tls.return_value = False
            self.assertEqual(self.send().status_code, 503)
            self.link.bind.assert_not_called()
            self.link.start_tls.return_value = True
            self.assertEqual(self.send().status_code, 200)
            self.link.bind.assert_called_once()

    def test_outage_no_password_or_user_in_logs_and_no_registration(self):
        self.link.bind.side_effect = LDAPSocketOpenError("operator " + self.password)
        with self.assertLogs(ldap_auth.log, level="WARNING") as records:
            response = self.send()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(db.query_all("SELECT id FROM dpis_users"), [])
        for private in ("operator", self.password):
            self.assertNotIn(private, response.text + "".join(records.output))

    def test_local_and_domain_accounts_do_not_share_sessions_or_rights(self):
        with patch.object(config, "LDAP_URL", ""):
            local = self.send(action="register")
            self.assertEqual(local.status_code, 200)
            self.assertEqual(self.send().status_code, 200)
            self.assertEqual(self.me(local).status_code, 200)
        self.assertEqual(self.me(local).status_code, 401)
        self.assertEqual(self.send("OPERATOR").status_code, 409)
        self.assertEqual(self.send().status_code, 409)
        other = self.send("employee")
        self.assertEqual(other.status_code, 200)
        with patch.object(config, "LDAP_URL", ""):
            self.assertEqual(self.me(other).status_code, 401)
            self.assertEqual(self.send("employee").status_code, 401)

    def test_concurrent_first_logins(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = set(pool.map(service.user_id_for, ["Operator", "OPERATOR", "operator", "opErator"]))
        self.assertEqual(len(ids), 1)
        self.assertEqual(len(db.query_all("SELECT id FROM dpis_users")), 1)

    def test_existing_domain_id_and_case_are_preserved(self):
        db.execute("INSERT INTO dpis_users (id, username) VALUES (10, :u)", {"u": "Иванов"})
        response = self.send("иванов@example.test")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["username"], "Иванов")
        self.assertEqual(self.me(response).json()["id"], 10)

    def test_ambiguous_previous_accounts_are_not_merged(self):
        db.execute("INSERT INTO dpis_users (id, username) VALUES (10, :u)", {"u": "Operator"})
        db.execute("INSERT INTO dpis_users (id, username) VALUES (11, :u)", {"u": "operator"})
        self.assertEqual(self.send().status_code, 409)
        self.assertEqual(db.query_all("SELECT token FROM dpis_sessions"), [])

    def test_missing_ca_disallows_logins(self):
        with patch.object(config, "LDAP_CA_FILE", str(config.SQLITE_PATH.parent/"missing.pem")):
            with self.assertLogs(ldap_auth.log, level="WARNING"):
                self.assertEqual(self.send().status_code, 503)
        self.conn.assert_not_called()
