"""Sending one notification, and deciding whether a failure is worth repeating.

The only interesting judgement in this module is **retryable or not**, and
it is worth stating plainly. A delivery that failed because the receiver
was restarting should be tried again; a delivery that failed because the
URL is wrong, or the credentials are wrong, or the body is not acceptable,
will fail identically six times and then be declared dead six backoffs
later. Retrying a permanent failure is not caution, it is latency added to
a wrong answer, and it hides the real problem behind a queue that looks
busy.

So: connection problems, timeouts, 5xx and 429 are retryable; every other
4xx is not. For SMTP the same split falls out of the protocol itself —
4xx is "try later" by definition and 5xx is "do not".

Why `smtplib` in a thread rather than an async SMTP library
----------------------------------------------------------
`aiosmtplib` would be the natural async choice and was rejected on
dependency grounds: sending happens in the worker, never on a request
path, so blocking one thread for the length of an SMTP conversation costs
nothing that matters. `asyncio.to_thread` keeps the event loop free, and
the standard library's client is one fewer package to track for
vulnerabilities in a financial deployment.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any, Final

import httpx

from src.common.clock import utc_now
from src.notifications.constants import (
    EVENT_HEADER,
    MAX_BODY_BYTES,
    SIGNATURE_HEADER,
    SIGNATURE_SCHEME,
    SIGNATURE_TIMESTAMP_HEADER,
)

#: HTTP statuses worth another attempt. 408 and 429 are explicit
#: invitations to retry; 5xx is the receiver's problem, not the body's.
_RETRYABLE_STATUSES: Final[frozenset[int]] = frozenset({408, 429})


@dataclass(frozen=True, slots=True)
class DeliveryOutcome:
    """The result of one attempt, in the two dimensions the caller needs."""

    delivered: bool
    detail: str
    #: Only meaningful when ``delivered`` is false. ``False`` means the
    #: delivery is dead on this attempt rather than after the budget.
    retryable: bool = True

    @classmethod
    def success(cls, detail: str) -> DeliveryOutcome:
        return cls(delivered=True, detail=detail, retryable=False)

    @classmethod
    def transient(cls, detail: str) -> DeliveryOutcome:
        return cls(delivered=False, detail=detail, retryable=True)

    @classmethod
    def permanent(cls, detail: str) -> DeliveryOutcome:
        return cls(delivered=False, detail=detail, retryable=False)


def sign_body(secret: str, timestamp: str, body: bytes) -> str:
    """HMAC-SHA256 over ``timestamp.body``, in the scheme-prefixed form.

    The timestamp is inside the signed material, not merely alongside it:
    signing only the body lets an interceptor replay a valid message
    forever, and a receiver that wants to reject stale deliveries needs
    the time to be part of what it verified.
    """
    material = timestamp.encode() + b"." + body
    digest = hmac.new(secret.encode(), material, hashlib.sha256).hexdigest()
    return f"{SIGNATURE_SCHEME}={digest}"


class WebhookSender:
    """POSTs one payload as JSON, signed when the channel has a secret."""

    __slots__ = ("_client", "_timeout")

    def __init__(self, client: httpx.AsyncClient, timeout_seconds: float) -> None:
        self._client = client
        self._timeout = timeout_seconds

    async def send(self, config: dict[str, Any], payload: dict[str, Any]) -> DeliveryOutcome:
        """POST one payload. The event name is read from the payload itself.

        Taking it from the body rather than as a parameter keeps the two
        from ever disagreeing, and lets the channel test — which is not a
        real event and never reaches the outbox — use the same sender as
        everything else.
        """
        url = str(config.get("url") or "")
        if not url:
            return DeliveryOutcome.permanent("The channel has no URL configured.")

        # Separators without spaces, keys in their given order: the bytes
        # that are signed must be exactly the bytes that are sent, so the
        # body is serialised once and handed to httpx as content rather
        # than re-encoded by `json=`.
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
        if len(body) > MAX_BODY_BYTES:  # pragma: no cover - payloads are small by design
            return DeliveryOutcome.permanent(f"Payload exceeds {MAX_BODY_BYTES} bytes.")

        timestamp = utc_now().isoformat()
        headers = {
            "Content-Type": "application/json",
            EVENT_HEADER: str(payload.get("event", "")),
            SIGNATURE_TIMESTAMP_HEADER: timestamp,
        }
        secret = str(config.get("secret") or "")
        if secret:
            headers[SIGNATURE_HEADER] = sign_body(secret, timestamp, body)
        extra = config.get("headers")
        if isinstance(extra, dict):
            # Configured headers cannot overwrite the signature or the
            # content type: a channel that can rewrite those can make a
            # signed body unverifiable and blame this service for it.
            for key, value in extra.items():
                if key.lower() not in {h.lower() for h in headers}:
                    headers[str(key)] = str(value)

        try:
            response = await self._client.post(
                url, content=body, headers=headers, timeout=self._timeout
            )
        except httpx.TimeoutException:
            return DeliveryOutcome.transient(f"Timed out after {self._timeout:.0f}s.")
        except httpx.HTTPError as exc:
            return DeliveryOutcome.transient(f"{type(exc).__name__}: {str(exc)[:160]}")

        if response.is_success:
            return DeliveryOutcome.success(f"HTTP {response.status_code}")
        if response.status_code >= 500 or response.status_code in _RETRYABLE_STATUSES:
            return DeliveryOutcome.transient(f"HTTP {response.status_code}")
        # The receiver's body is not stored: it is somebody else's text,
        # of unknown size and content, and the status code is the part
        # that decides anything.
        return DeliveryOutcome.permanent(f"HTTP {response.status_code}")


class EmailSender:
    """Sends one plain-text message over SMTP.

    Plain text rather than HTML, deliberately. An HTML body invites
    styling, styling invites a template, and a template invites somebody to
    put the alert's detail into it — which is the one thing a notification
    may not carry. A short text message is also the form least likely to
    be mangled by a corporate mail gateway.
    """

    __slots__ = ("_timeout",)

    def __init__(self, timeout_seconds: float) -> None:
        self._timeout = timeout_seconds

    async def send(self, config: dict[str, Any], payload: dict[str, Any]) -> DeliveryOutcome:
        recipients = [str(r) for r in (config.get("recipients") or []) if str(r).strip()]
        if not recipients:
            return DeliveryOutcome.permanent("The channel has no recipients configured.")
        host = str(config.get("host") or "")
        if not host:
            return DeliveryOutcome.permanent("The channel has no SMTP host configured.")

        message = self._compose(config, payload, recipients)
        try:
            return await asyncio.to_thread(self._send_blocking, config, message, recipients)
        except smtplib.SMTPResponseException as exc:
            detail = f"SMTP {exc.smtp_code}: {exc.smtp_error!r}"[:200]
            # 4xx is "try again later" in the protocol itself; 5xx is a
            # refusal that will be repeated.
            return (
                DeliveryOutcome.transient(detail)
                if 400 <= exc.smtp_code < 500
                else DeliveryOutcome.permanent(detail)
            )
        except smtplib.SMTPRecipientsRefused as exc:  # pragma: no cover - defensive
            return DeliveryOutcome.permanent(f"Every recipient refused: {str(exc)[:160]}")
        except (OSError, smtplib.SMTPException) as exc:
            return DeliveryOutcome.transient(f"{type(exc).__name__}: {str(exc)[:160]}")

    def _compose(
        self,
        config: dict[str, Any],
        payload: dict[str, Any],
        recipients: list[str],
    ) -> EmailMessage:
        sender = str(config.get("sender") or "aml-copilot@localhost")
        label = str(payload.get("event_label") or "Notification")
        entity = payload.get("entity", {})
        environment = str(payload.get("environment", ""))
        prefix = "" if environment == "production" else f"[{environment}] "

        message = EmailMessage()
        message["Subject"] = f"{prefix}{label}"
        message["From"] = sender
        message["To"] = ", ".join(recipients)
        # Lets a receiving mail client thread repeated notifications about
        # the same entity, and gives a human something to quote.
        message["X-AML-Event"] = str(payload.get("event", ""))

        detail_lines = "\n".join(
            f"  {key}: {value}" for key, value in payload.get("detail", {}).items()
        )
        message.set_content(
            f"{label}\n\n"
            f"  {entity.get('type', 'item')}: {entity.get('id', '')}\n"
            f"  at: {payload.get('occurred_at', '')}\n"
            f"{detail_lines}\n\n"
            f"Open the case in the console:\n  {payload.get('link', '')}\n\n"
            "This message carries no customer, account or amount detail by design.\n"
            "Everything about the case is behind authentication in the console.\n"
        )
        return message

    def _send_blocking(
        self,
        config: dict[str, Any],
        message: EmailMessage,
        recipients: list[str],
    ) -> DeliveryOutcome:
        """The blocking half, run in a thread.

        Separate from ``send`` so the async path holds no SMTP state and
        the exception handling lives in one place.
        """
        host = str(config["host"])
        port = int(config.get("port") or 25)
        username = str(config.get("username") or "")
        password = str(config.get("password") or "")

        if config.get("use_tls"):
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                host, port, timeout=self._timeout, context=ssl.create_default_context()
            )
        else:
            client = smtplib.SMTP(host, port, timeout=self._timeout)

        try:
            if config.get("use_starttls") and not config.get("use_tls"):
                client.starttls(context=ssl.create_default_context())
                client.ehlo()
            if username:
                client.login(username, password)
            client.send_message(message, to_addrs=recipients)
        finally:
            # `quit` can itself raise on a half-closed socket; the message
            # has already been accepted at that point, so a failure to say
            # goodbye politely must not turn a delivered notification into
            # a retry that sends it twice.
            try:
                client.quit()
            except smtplib.SMTPException:
                client.close()
        return DeliveryOutcome.success(f"SMTP accepted for {len(recipients)} recipient(s)")


__all__ = ["DeliveryOutcome", "EmailSender", "WebhookSender", "sign_body"]
