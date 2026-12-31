"""Connection-level protection against slow / idle peers (Phase AI-11.2, M-2 + review H-1, round 4).

Every connection counts toward `limit_concurrency` (AI_HTTP_MAX_CONNECTIONS) until uvicorn's
`connection_lost` runs; while the limit is reached every request, health checks included, answers 503.
uvicorn's h11 protocol alone lets a peer hold a connection forever in three ways, all closed here,
each bounded by `header_timeout_seconds` (AI_HTTP_HEADER_TIMEOUT_SECONDS):

1. Waiting on the peer's INPUT (peer deadline). The server waits on its peer when
     idle      no request in progress, no byte of the next one yet (h11 `their_state` IDLE) - from
               the moment the connection opens, and again when the previous request completes;
     headers   the next request has started but its headers are incomplete (IDLE, bytes buffered);
     discard   the response is complete but the request body is not (`our_state` DONE, `their_state`
               SEND_BODY): the service answered before reading the body - 401 at admission, 413, 415,
               408, 503, or a route that takes no body. uvicorn discards further body bytes.
   Each wait gets a FRESH deadline when it begins (a phase change - which only a complete request,
   response or body can cause - plus, once per wait, the first byte of the next request: idle ->
   headers) and further bytes never restart it, so a trickling peer gains nothing
   and a new request never inherits what is left of the previous one's deadline. While a request is
   being served (headers complete, response not finished) no peer deadline applies: the application's
   own limits do (authenticated admission before any body byte is read, then the body-read deadline
   and the request timeout) - so a slow but authenticated upload is not cut short here.

2. Not reading OUR OUTPUT (write deadline, review round 3 RC-1). A peer that pipelines requests and
   never reads the responses (zero receive window) fills the transport buffer; asyncio then calls
   `pause_writing` and uvicorn's response `send()` waits for the buffer to drain - with no deadline,
   holding the connection and an application task. If writing stays paused this long, the connection
   is aborted (its buffered output is dropped: the peer was not reading it).

3. Closing with output the peer never reads (flush deadline, review round 3 RC-2). `transport.close()`
   waits until buffered output is flushed before the connection is released; against a zero-window
   peer that never happens, so a connection uvicorn "closed" (keep-alive timeout, `Connection: close`,
   an invalid request, a deadline above) stayed counted forever. Every close() is followed by abort()
   if the connection is not gone this long after.

Relies on uvicorn's H11Protocol (`self.conn`, `self.loop`, `self.transport`, `on_response_complete`) and
on public h11 / asyncio APIs (connection states, `Connection.trailing_data`, `pause_writing` /
`resume_writing`, `transport.close` / `abort`). uvicorn and h11 are pinned in ai/requirements.txt and the
behaviour is exercised over real sockets in ai/tests/test_http_service.py.
"""
import asyncio
from typing import Any, Callable, Optional, cast

import h11
from uvicorn.protocols.http.h11_impl import H11Protocol

IDLE, HEADERS, DISCARD = "idle", "headers", "discard"


class _FlushBoundedTransport:
    """The connection's transport as uvicorn sees it: every attribute is the real transport's, except that
    close() - whoever calls it, uvicorn included - also starts the flush deadline."""
    __slots__ = ("_transport", "_on_close")

    def __init__(self, transport: Any, on_close: Callable[[], None]):
        self._transport, self._on_close = transport, on_close

    def close(self) -> None:
        self._transport.close()
        self._on_close()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._transport, name)


class HeaderTimeoutH11Protocol(H11Protocol):
    header_timeout_seconds: float = 5.0

    def connection_made(self, transport) -> None:  # type: ignore[override]
        self._lost = False
        self._peer_phase: Optional[str] = None
        self._first_byte_seen = False
        self._peer_deadline: Optional[Any] = None
        self._write_deadline: Optional[Any] = None
        self._flush_deadline: Optional[Any] = None
        self._raw_transport = transport
        # duck-typed stand-in for the real transport (see _FlushBoundedTransport)
        super().connection_made(cast(asyncio.Transport, _FlushBoundedTransport(transport, self._start_flush_deadline)))
        self._sync_peer_deadline()                    # a connection that never sends anything is closed too

    def data_received(self, data: bytes) -> None:
        super().data_received(data)
        self._sync_peer_deadline()

    def on_response_complete(self) -> None:
        super().on_response_complete()
        if not self.transport.is_closing():
            self._sync_peer_deadline()

    def pause_writing(self) -> None:
        super().pause_writing()
        if self._write_deadline is None and not self._lost:
            self._write_deadline = self.loop.call_later(self.header_timeout_seconds, self._abort, "_write_deadline")

    def resume_writing(self) -> None:
        super().resume_writing()
        self._cancel("_write_deadline")

    def connection_lost(self, exc: Optional[Exception]) -> None:
        self._lost = True                             # before uvicorn's own close(): no new deadline from here
        for name in ("_peer_deadline", "_write_deadline", "_flush_deadline"):
            self._cancel(name)
        super().connection_lost(exc)

    # ---- peer deadline ----
    def peer_phase(self) -> Optional[str]:
        """What the server is waiting for from its peer, or None while a request is being served."""
        their = self.conn.their_state
        if their is h11.IDLE:
            return HEADERS if self.conn.trailing_data[0] else IDLE
        if their is h11.SEND_BODY and self.conn.our_state is h11.DONE:
            return DISCARD
        return None

    def _sync_peer_deadline(self) -> None:
        previous, phase = self._peer_phase, self.peer_phase()
        if phase == previous:
            return                                    # same wait: its deadline keeps running, bytes never restart it
        self._peer_phase = phase
        if phase is None:
            self._cancel("_peer_deadline")            # a request is being served: the application's limits apply
            return
        if previous in (IDLE, HEADERS) and phase in (IDLE, HEADERS):
            # Still waiting for the same next request. Its first byte starts the header deadline afresh - once:
            # bytes consumed without producing a request (headers -> idle -> headers) never restart it again.
            if phase == HEADERS and not self._first_byte_seen:
                self._first_byte_seen = True
                self._restart_peer_deadline()
            return
        # A new wait (connection opened, response completed, or the answered request's body completed).
        self._first_byte_seen = phase == HEADERS
        self._restart_peer_deadline()

    def _restart_peer_deadline(self) -> None:
        self._cancel("_peer_deadline")
        if not self._lost:
            self._peer_deadline = self.loop.call_later(self.header_timeout_seconds, self._peer_deadline_expired)

    def _peer_deadline_expired(self) -> None:
        self._peer_deadline = None
        if not self._lost and self.peer_phase() is not None and not self.transport.is_closing():
            self.transport.close()                    # graceful (flushes); the flush deadline bounds that

    # ---- flush / write deadlines ----
    def _start_flush_deadline(self) -> None:
        if self._flush_deadline is None and not self._lost:
            self._flush_deadline = self.loop.call_later(self.header_timeout_seconds, self._abort, "_flush_deadline")

    def _abort(self, name: str) -> None:
        setattr(self, name, None)
        if self._lost or self._raw_transport is None:
            return
        for other in ("_peer_deadline", "_write_deadline", "_flush_deadline"):
            self._cancel(other)                       # one abort, whichever deadline fired first
        transport, self._raw_transport = self._raw_transport, None
        transport.abort()                             # frees its place under limit_concurrency (connection_lost)

    def _cancel(self, name: str) -> None:
        handle = getattr(self, name, None)
        if handle is not None:
            handle.cancel()
            setattr(self, name, None)


def protocol_with_header_timeout(seconds: float) -> type:
    """A HeaderTimeoutH11Protocol subclass bound to the configured deadline (uvicorn takes a protocol class)."""
    return type("ConfiguredHeaderTimeoutH11Protocol", (HeaderTimeoutH11Protocol,), {"header_timeout_seconds": seconds})
