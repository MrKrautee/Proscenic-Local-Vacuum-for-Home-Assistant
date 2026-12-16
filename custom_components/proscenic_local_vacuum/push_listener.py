"""Keep a connection open to receive the messages the vacuum pushes on its own.

Polling only returns the current DPS values. Some reports, like the saved zone
list, are only pushed while a client is connected, so a second, persistent
connection listens for them. The vacuum accepts it next to the polling and
command connections.

This module has no Home Assistant dependencies so it can be unit tested on its own.
"""
from __future__ import annotations

from collections.abc import Callable
import logging
import threading
import time
from typing import Any, Protocol

_LOGGER = logging.getLogger(__name__)

HEARTBEAT_INTERVAL = 10.0  # seconds; keeps the vacuum from dropping the socket
RECONNECT_DELAY = 10.0  # seconds


class PushDevice(Protocol):
    """The part of tinytuya.Device the listener uses."""

    def set_socketPersistent(self, persist: bool) -> None: ...
    def status(self) -> Any: ...
    def receive(self) -> Any: ...
    def heartbeat(self, nowait: bool = False) -> Any: ...
    def close(self) -> None: ...


class PushConnectionError(Exception):
    """Raised when the vacuum reports an error on the push connection."""


class PushListener:
    """Receive pushed DPS values until stopped, reconnecting after errors.

    Args:
        create_device: Returns a new, unconnected device.
        on_dps: Called with every pushed DPS dict.
        on_connected: Called with True after connecting and False after the
            connection was lost; pushes in between may have been missed.
        clock: Monotonic clock, replaceable in tests.
    """

    def __init__(
        self,
        create_device: Callable[[], PushDevice],
        on_dps: Callable[[dict[str, Any]], None],
        on_connected: Callable[[bool], None],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize the listener."""
        self._create_device = create_device
        self._on_dps = on_dps
        self._on_connected = on_connected
        self._clock = clock
        self._stop = threading.Event()
        self._device: PushDevice | None = None

    def run(self) -> None:
        """Listen until stop() is called (blocking)."""
        while not self._stop.is_set():
            try:
                self._run_session()
            except Exception as err:  # noqa: BLE001 - tinytuya raises socket errors
                if not self._stop.is_set():
                    _LOGGER.debug("Push connection lost: %s", err)
            finally:
                self._close()
            self._stop.wait(RECONNECT_DELAY)

    def stop(self) -> None:
        """Stop listening; safe to call from any thread."""
        self._stop.set()
        self._close()

    def _run_session(self) -> None:
        device = self._device = self._create_device()
        device.set_socketPersistent(True)
        self._check(device.status())
        self._on_connected(True)
        try:
            self._receive_until_stopped(device)
        finally:
            self._on_connected(False)

    def _receive_until_stopped(self, device: PushDevice) -> None:
        last_heartbeat = self._clock()
        while not self._stop.is_set():
            if self._clock() - last_heartbeat >= HEARTBEAT_INTERVAL:
                device.heartbeat(nowait=True)
                last_heartbeat = self._clock()
            message = device.receive()
            if not message:
                continue
            self._check(message)
            if isinstance(dps := message.get("dps"), dict) and dps:
                self._on_dps(dps)

    @staticmethod
    def _check(message: Any) -> None:
        if not isinstance(message, dict) or "Error" in message:
            raise PushConnectionError(str(message))

    def _close(self) -> None:
        device, self._device = self._device, None
        if device is not None:
            try:
                device.close()
            except Exception:  # closing a broken socket may fail
                _LOGGER.debug("Closing the push connection failed", exc_info=True)
