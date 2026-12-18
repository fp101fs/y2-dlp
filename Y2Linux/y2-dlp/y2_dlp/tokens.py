"""One-time phone tokens for a song's Edit Metadata / Delete Track.

Reborn asks for one over the IPC socket (`issue_token`) when the listener picks
either item in a song's hold menu, and shows the companion address that
carries it as a QR code. The token names that exact file and that action, runs
out after 10 minutes and works once: the phone's Save or final Delete uses it.
Reading it (the phone opening the page) does not.
"""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass
from typing import Callable

TOKEN_TTL = 600.0
ACTIONS = ("edit", "delete")
EXPIRED_MESSAGE = "This code has run out. Pick the song on the Y2 again."


class TokenError(ValueError):
    """The token is unknown, used or past its 10 minutes."""


@dataclass
class Ticket:
    token: str
    action: str
    path: str
    issued: float
    used: bool = False

    def public(self) -> dict[str, str]:
        return {"token": self.token, "action": self.action, "path": self.path}


class TokenStore:
    def __init__(self, clock: Callable[[], float] = time.monotonic, ttl: float = TOKEN_TTL) -> None:
        self._clock = clock
        self._ttl = ttl
        self._lock = threading.Lock()
        self._tickets: dict[str, Ticket] = {}

    def issue(self, path: str, action: str) -> Ticket:
        if action not in ACTIONS:
            raise ValueError(f"Unknown action: {action}")
        if not path:
            raise ValueError("Give the song's file")
        with self._lock:
            self._prune()
            token = secrets.token_urlsafe(6)
            while token in self._tickets:
                token = secrets.token_urlsafe(6)
            ticket = Ticket(token, action, path, self._clock())
            self._tickets[token] = ticket
            return ticket

    def get(self, token: str, action: str | None = None) -> Ticket:
        """The live ticket for `token` (and `action`, when given)."""
        with self._lock:
            self._prune()
            ticket = self._tickets.get(token or "")
            if ticket is None or ticket.used or (action is not None and ticket.action != action):
                raise TokenError(EXPIRED_MESSAGE)
            return ticket

    def use(self, token: str, action: str) -> Ticket:
        """Spend the ticket: it works once."""
        with self._lock:
            self._prune()
            ticket = self._tickets.get(token or "")
            if ticket is None or ticket.used or ticket.action != action:
                raise TokenError(EXPIRED_MESSAGE)
            ticket.used = True
            return ticket

    def _prune(self) -> None:
        now = self._clock()
        for key in [k for k, t in self._tickets.items() if now - t.issued >= self._ttl]:
            del self._tickets[key]
