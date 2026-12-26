"""The LAN scan, through a stand-in for the optional tinytuya."""

import importlib
import logging
import sys
import types

_wizard = importlib.import_module("tuyawizard.wizard")


def use_scanner(monkeypatch, scan):
    monkeypatch.setitem(sys.modules, "tinytuya", types.SimpleNamespace(deviceScan=scan))


def test_scan_fills_in_ip_and_version(monkeypatch):
    calls = []

    def scan(**kwargs):
        calls.append(kwargs)
        return {
            "a": {"gwId": "a", "ip": "192.0.2.1", "version": "3.4"},
            "b": {"gwId": "b", "ip": "192.0.2.2", "version": ""},
        }

    use_scanner(monkeypatch, scan)
    devices = [{"id": "a", "ip": ""}, {"id": "b", "version": "3.3"}, {"id": "c"}]
    _wizard.postprocess_devices(devices, "scan")
    assert devices == [
        {"id": "a", "ip": "192.0.2.1", "version": "3.4"},
        {"id": "b", "ip": "192.0.2.2", "version": "3.3"},
        {"id": "c"},
    ]
    # Announcements only: no connection to the devices, no output.
    assert calls == [{"verbose": False, "poll": False, "byID": True}]


def test_missing_tinytuya_is_logged(monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "tinytuya", None)
    with caplog.at_level(logging.WARNING):
        assert _wizard.scan_devices() == []
    assert "pip install tinytuya" in caplog.text


def test_failed_scan_is_logged_and_keeps_the_rest(monkeypatch, caplog):
    def scan(**kwargs):
        raise OSError("Address already in use")

    use_scanner(monkeypatch, scan)
    devices = [
        {"id": "g", "local_key": "k", "category": "wg2"},
        {"id": "s", "local_key": "k", "sub": True, "node_id": "1"},
    ]
    with caplog.at_level(logging.WARNING):
        _wizard.postprocess_devices(devices, "all")
    assert devices[1]["parent"] == "g"
    assert "Address already in use" in caplog.text
