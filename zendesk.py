"""
Zendesk connection: settings and REST calls (standard Ticketing API).

Zendesk only receives a finished result. Routing and urgency are decided
before this file is used, by router.py and urgency.py.

Sign-in uses an OAuth client with the "client credentials" flow, because
Zendesk accounts created since 28 July 2026 cannot use API tokens:
https://developer.zendesk.com/documentation/authentication/oauth-migration/

The settings are in .streamlit/secrets.toml, which git ignores. The secret
and the access token are never logged, shown or saved in the database.
"""

import os
import re
import threading
import time
import tomllib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import requests


# RESOLVEIQ_SETTINGS can point to a settings file kept in another folder.
SETTINGS_PATH = Path(os.environ.get("RESOLVEIQ_SETTINGS")
                     or Path(__file__).parent / ".streamlit" / "secrets.toml")
SCOPE = "tickets:read tickets:write"
TIMEOUT = (5, 15)   # seconds to connect, seconds to wait for an answer


class ZendeskError(Exception):
    """A failed call. `retry` is True when trying again later may work."""

    def __init__(self, message, retry=False, wait=None):
        super().__init__(message)
        self.retry = retry
        self.wait = wait   # seconds Zendesk asked us to wait, if it did


@dataclass(frozen=True)
class Settings:
    base_url: str
    client_id: str
    client_secret: str = field(repr=False)
    is_test: bool = False   # True for the local stand-in in tests/fake_zendesk.py

    @property
    def account(self):
        host = urlsplit(self.base_url).netloc
        return f"Test server ({host})" if self.is_test else host

    def ticket_link(self, ticket_id):
        return None if self.is_test else f"{self.base_url}/agent/tickets/{ticket_id}"


def load_settings(path=SETTINGS_PATH):
    """Return (settings, problem). Both are None when Zendesk is not set up."""
    try:
        section = tomllib.loads(Path(path).read_text(encoding="utf-8-sig")).get("zendesk")
    except FileNotFoundError:
        return None, None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError):
        return None, "The settings file .streamlit/secrets.toml could not be read. Check its quotes and = signs."
    if section is None:
        return None, None
    if not isinstance(section, dict):
        return None, "The settings file needs a [zendesk] section."

    values = {name: str(section.get(name, "")).strip()
              for name in ("subdomain", "client_id", "client_secret", "test_url")}
    needed = ["client_id", "client_secret"] + ([] if values["test_url"] else ["subdomain"])
    missing = [name for name in needed if not values[name]]
    if missing:
        return None, f"The settings file has no value for: {', '.join(missing)}."

    if values["test_url"]:
        url = urlsplit(values["test_url"])
        if url.scheme != "http" or url.hostname not in ("127.0.0.1", "localhost"):
            return None, "test_url may only point to this computer (http://127.0.0.1)."
        return Settings(f"http://{url.netloc}", values["client_id"], values["client_secret"], True), None

    # "acme", "acme.zendesk.com" and "https://acme.zendesk.com/agent" all mean acme.
    name = re.sub(r"^https?://", "", values["subdomain"].lower()).split("/")[0].removesuffix(".zendesk.com")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        return None, "The subdomain is not valid. It is the part before .zendesk.com."
    return Settings(f"https://{name}.zendesk.com", values["client_id"], values["client_secret"]), None


@lru_cache(maxsize=4)
def get_client(settings):
    """One client per account, so its access token is reused."""
    return ZendeskClient(settings)


def describe(response):
    """Zendesk's own explanation of an error, shortened."""
    try:
        body = response.json()
    except ValueError:
        return ""
    if not isinstance(body, dict):
        return ""
    error, details = body.get("error"), body.get("details")
    if isinstance(error, dict):   # some errors are {"error": {"title", "message"}}
        parts = [error.get("title"), error.get("message")]
    else:
        parts = [error, body.get("description")]
    for name, problems in (details.items() if isinstance(details, dict) else ()):
        for problem in (problems if isinstance(problems, list) else ()):
            if isinstance(problem, dict):
                parts.append(f"{name} {problem.get('description')}")
    return ": ".join(str(part) for part in parts if part)[:300]


def wait_seconds(response):
    value = response.headers.get("Retry-After", "")
    return int(value) if value.isdigit() else None


class ZendeskClient:
    def __init__(self, settings):
        self.settings = settings
        self._token = None
        self._token_ends = 0.0
        self._lock = threading.Lock()

    # ---------------- Calls used by the app ----------------

    def check(self):
        """Raise ZendeskError unless we can sign in and read tickets."""
        self._call("GET", "/api/v2/tickets.json", params={"per_page": 1})

    def create_ticket(self, ticket, key):
        """Create a ticket and return its id. Zendesk remembers `key` for two
        hours and returns the same ticket if the request is repeated."""
        body = self._call("POST", "/api/v2/tickets.json", json={"ticket": ticket},
                          headers={"Idempotency-Key": key})
        return self._ticket_id(body.get("ticket"))

    def find_ticket(self, external_id):
        """Id of the ticket we created earlier with this external id, or None."""
        body = self._call("GET", "/api/v2/tickets.json", params={"external_id": external_id})
        found = [t for t in body.get("tickets") or [] if t.get("external_id") == external_id]
        return self._ticket_id(found[0]) if found else None

    def add_note(self, ticket_id, text):
        """Add an internal note, which only the support team can see."""
        self._call("PUT", f"/api/v2/tickets/{int(ticket_id)}.json",
                   json={"ticket": {"comment": {"body": text, "public": False}}})

    # ---------------- Internals ----------------

    @staticmethod
    def _ticket_id(ticket):
        if not isinstance(ticket, dict) or not isinstance(ticket.get("id"), int):
            raise ZendeskError("Zendesk answered without a ticket ID.", retry=True)
        return ticket["id"]

    def _send(self, method, path, **options):
        try:
            # No redirects: the secret and token must only go to this address.
            return requests.request(method, self.settings.base_url + path, timeout=TIMEOUT,
                                    allow_redirects=False, **options)
        except requests.RequestException as error:
            raise ZendeskError(f"Could not reach Zendesk ({type(error).__name__}).", retry=True) from None

    def _sign_in(self):
        with self._lock:
            if self._token and time.monotonic() < self._token_ends:
                return self._token
            response = self._send("POST", "/oauth/tokens", data={
                "grant_type": "client_credentials",
                "client_id": self.settings.client_id,
                "client_secret": self.settings.client_secret,
                "scope": SCOPE,
            })
            if response.status_code in (400, 401, 403):
                raise ZendeskError("Zendesk refused the sign-in. Check the client ID and secret, that the "
                                   "client is Confidential, and that its allowed scopes include "
                                   "tickets:read and tickets:write.")
            body = self._read(response)
            token = body.get("access_token")
            if not token:
                raise ZendeskError("Zendesk's sign-in answer had no access token.", retry=True)
            self._token = token
            # Renew a minute early. New clients get 30 minutes by default.
            self._token_ends = time.monotonic() + (body.get("expires_in") or 1800) - 60
            return token

    def _call(self, method, path, headers=None, **options):
        for attempt in (1, 2):
            token = self._sign_in()
            response = self._send(method, path, **options,
                                  headers={**(headers or {}), "Authorization": f"Bearer {token}"})
            if response.status_code != 401 or attempt == 2:
                return self._read(response)
            with self._lock:   # the token was ended early: sign in again once
                if self._token == token:
                    self._token = None

    @staticmethod
    def _read(response):
        code = response.status_code
        if 200 <= code < 300:
            try:
                body = response.json()
            except ValueError:
                body = None
            if not isinstance(body, dict):
                raise ZendeskError("Zendesk's answer could not be read.", retry=True)
            return body

        detail = describe(response)
        detail = f" {detail}" if detail else ""
        if code == 429:
            raise ZendeskError("Zendesk's request limit was reached (error 429).", retry=True,
                               wait=wait_seconds(response))
        if code == 409 or code >= 500:
            raise ZendeskError(f"Zendesk is temporarily unavailable (error {code}).{detail}",
                               retry=True, wait=wait_seconds(response))
        if code == 401:
            raise ZendeskError("Zendesk did not accept the access token (error 401).")
        if code == 403:
            raise ZendeskError(f"The Zendesk client is not allowed to do this (error 403).{detail}")
        if code == 404 or 300 <= code < 400:
            raise ZendeskError(f"Zendesk did not find this address or ticket (error {code}). Check the subdomain.")
        raise ZendeskError(f"Zendesk rejected the request (error {code}).{detail}")
