"""Tests for the persistent push connection."""
import push_listener
from push_listener import PushListener


class FakeDevice:
    """Replays queued messages; stops the listener when they run out."""

    def __init__(self, status, messages, on_exhausted):
        self._status = status
        self._messages = list(messages)
        self._on_exhausted = on_exhausted
        self.heartbeats = 0
        self.closed = False

    def set_socketPersistent(self, persist):
        assert persist

    def status(self):
        return self._status

    def receive(self):
        if not self._messages:
            self._on_exhausted()
            return None
        message = self._messages.pop(0)
        if isinstance(message, Exception):
            raise message
        return message

    def heartbeat(self, nowait=False):
        self.heartbeats += 1

    def close(self):
        self.closed = True


class Recorder:
    """Collects callbacks and hands out one fake device per session."""

    def __init__(self, sessions):
        self.sessions = sessions
        self.devices = []
        self.dps = []
        self.connected = []
        self.listener = None

    def create_device(self):
        status, messages, last = self.sessions[len(self.devices)]
        on_exhausted = self.listener.stop if last else lambda: None
        device = FakeDevice(status, messages, on_exhausted)
        self.devices.append(device)
        return device

    def start(self, monkeypatch, clock=None):
        monkeypatch.setattr(push_listener, "RECONNECT_DELAY", 0)
        self.listener = PushListener(
            self.create_device,
            self.dps.append,
            self.connected.append,
            **({"clock": clock} if clock else {}),
        )
        self.listener.run()


def test_forwards_pushed_dps_and_ignores_empty_messages(monkeypatch):
    recorder = Recorder(
        [({"dps": {"5": "charging"}}, [None, {"dps": {"15": "frame"}}, {}], True)]
    )

    recorder.start(monkeypatch)

    assert recorder.dps == [{"15": "frame"}]
    assert recorder.connected == [True, False]
    assert recorder.devices[0].closed


def test_reconnects_after_an_error_message(monkeypatch):
    recorder = Recorder(
        [
            ({"dps": {}}, [{"Error": "Network Error", "Err": "905"}], False),
            ({"Error": "Device unreachable"}, [], False),
            ({"dps": {}}, [{"dps": {"5": "cleaning"}}], True),
        ]
    )

    recorder.start(monkeypatch)

    assert recorder.dps == [{"5": "cleaning"}]
    # The failed status in session two never counts as connected.
    assert recorder.connected == [True, False, True, False]
    assert all(device.closed for device in recorder.devices)


def test_reconnects_after_a_socket_error(monkeypatch):
    recorder = Recorder(
        [
            ({"dps": {}}, [OSError("connection reset")], False),
            ({"dps": {}}, [{"dps": {"1": True}}], True),
        ]
    )

    recorder.start(monkeypatch)

    assert recorder.dps == [{"1": True}]
    assert len(recorder.devices) == 2


def test_sends_heartbeats(monkeypatch):
    ticks = iter(range(0, 1000, 6))
    recorder = Recorder([({"dps": {}}, [None, None, None, None], True)])

    recorder.start(monkeypatch, clock=lambda: next(ticks))

    assert recorder.devices[0].heartbeats >= 1
