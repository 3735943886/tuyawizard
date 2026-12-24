"""Linking sub-devices to gateways, including gateways the cloud sends without a key."""

import copy
import importlib
import json
import logging

import pytest

_wizard = importlib.import_module("tuyawizard.wizard")
_main = importlib.import_module("tuyawizard.__main__")
postprocess = _wizard.postprocess_devices


def gateway(id, key="", **kw):
    """As the cloud sends a gateway with a key; `**CHILDLIKE` as it sends one without."""
    return {"id": id, "name": id, "category": "wg2", "sub": False, "ip": "203.0.113.1", "local_key": key, **kw}


CHILDLIKE = {"sub": True, "node_id": "n"}


def sub(id, key, **kw):
    return {"id": id, "name": id, "category": "mcs", "sub": True, "node_id": "c" + id, "ip": "", "local_key": key, **kw}


def links(devices):
    return {d["id"]: d.get("parent") for d in devices if d["id"].startswith("s")}


def keys(devices):
    return {d["id"]: d["local_key"] for d in devices if d["id"].startswith("g")}


def two_keyless():
    return [gateway("g1", **CHILDLIKE), gateway("g2", **CHILDLIKE),
            sub("s1", "A"), sub("s2", "A"), sub("s3", "B")]


def test_equal_keys_link():
    devices = [gateway("g1", "A"), gateway("g2", "B"), sub("s1", "A"), sub("s2", "B")]
    assert postprocess(devices, "parent")["assigned"] == 2
    assert links(devices) == {"s1": "g1", "s2": "g2"}


@pytest.mark.parametrize("extra", [
    CHILDLIKE, {}, {"sub": None}, {"sub": True}, {**CHILDLIKE, "ip": ""}, {**CHILDLIKE, "category": "new"},
])
def test_single_keyless_gateway_is_assumed(extra):
    devices = [gateway("g0", "Z"), gateway("g1", **extra), sub("s1", "A"), sub("s2", "A")]
    context = postprocess(devices, "parent")
    assert links(devices) == {"s1": "g1", "s2": "g1"} and keys(devices)["g1"] == "A"
    assert context["fallback_summary"]["assumed_parent"]["id"] == "g1"
    assert not context["missing_local_key_parents"] and not context["missing_parent_match"]


def test_several_keyless_gateways_are_reported_not_guessed():
    devices = two_keyless()
    before = copy.deepcopy(devices)
    context = postprocess(devices, "parent")
    assert devices == before
    assert [g["id"] for g in context["missing_local_key_parents"]] == ["g1", "g2"]
    assert {k: [d["id"] for d in v] for k, v in context["missing_parent_match"].items()} == {
        "A": ["s1", "s2"], "B": ["s3"]}


def test_previous_links_settle_several_even_with_new_keys():
    previous = [gateway("g1", "old1"), gateway("g2", "old2"), sub("s1", "old2", parent="g2"),
                sub("s2", "old2", parent="g2"), sub("s3", "old1", parent="g1")]
    devices = two_keyless()
    context = postprocess(devices, "parent", previous=previous)
    assert links(devices) == {"s1": "g2", "s2": "g2", "s3": "g1"}
    assert keys(devices) == {"g1": "B", "g2": "A"}
    assert context["assigned"] == 3 and len(context["previous_matches"]) == 2


def test_previous_links_leave_the_last_pair_to_elimination():
    devices = two_keyless()
    postprocess(devices, "parent", previous=[sub("s1", "A", parent="g2")])
    assert links(devices) == {"s1": "g2", "s2": "g2", "s3": "g1"}


def test_cloud_key_beats_previous_link():
    devices = [gateway("g1", "A"), gateway("g2", **CHILDLIKE), sub("s1", "A")]
    postprocess(devices, "parent", previous=[sub("s1", "A", parent="g2")])
    assert links(devices) == {"s1": "g1"} and keys(devices)["g2"] == ""


def test_moved_subdevice_is_outvoted():
    devices = two_keyless() + [sub("s4", "B"), sub("s5", "B")]
    previous = [sub("s1", "A", parent="g1"), sub("s2", "A", parent="g1"), sub("s3", "A", parent="g1"),
                sub("s4", "B", parent="g2"), sub("s5", "B", parent="g2")]
    postprocess(devices, "parent", previous=previous)
    assert links(devices) == {"s1": "g1", "s2": "g1", "s3": "g2", "s4": "g2", "s5": "g2"}


@pytest.mark.parametrize("previous", [
    [sub("s1", "A", parent="g1"), sub("s2", "A", parent="g2")],     # a tie
    [sub("s1", "A", parent="g1"), sub("s3", "B", parent="g1")],     # one gateway, two groups
    [sub("s1", "A", parent="gone")],                                # no longer in the list
])
def test_unclear_previous_links_decide_nothing(previous):
    devices = two_keyless()
    postprocess(devices, "parent", previous=previous)
    assert set(links(devices).values()) == {None}


def test_keyless_wifi_device_is_not_assumed_but_can_be_known():
    plug = {"id": "g1", "name": "plug", "category": "cz", "sub": False, "ip": "203.0.113.1", "local_key": ""}
    devices = [dict(plug), sub("s1", "A")]
    context = postprocess(devices, "parent")
    assert links(devices) == {"s1": None}
    assert context["missing_local_key_parents"] == [{"id": "g1", "name": "plug", "gateway": False}]
    postprocess(devices, "parent", previous=[sub("s1", "A", parent="g1")])
    assert links(devices) == {"s1": "g1"}


def test_keyless_subdevice_is_never_a_gateway():
    devices = [sub("s1", ""), sub("s2", "A")]
    context = postprocess(devices, "parent")
    assert links(devices) == {"s1": None, "s2": None}
    assert [d["id"] for d in context["missing_local_key"]] == ["s1"]


def test_postprocess_is_repeatable():
    devices = [gateway("g1", **CHILDLIKE), sub("s1", "A")]
    postprocess(devices, "parent")
    once = copy.deepcopy(devices)
    postprocess(devices, "parent")
    assert devices == once


def test_cli_reads_previous_links_before_the_fetch_overwrites_them(tmp_path, monkeypatch):
    path = tmp_path / "devices.json"
    path.write_text(json.dumps([sub("s1", "A", parent="g2"), sub("s3", "B", parent="g1")]))
    monkeypatch.setattr(_main, "wizard", lambda **kw: path.write_text(json.dumps(two_keyless())))
    monkeypatch.setattr("sys.argv", ["tuyawizard", "-device-file", str(path), "--postprocess",
                                     "--postprocess-mode", "parent"])
    _main.main()
    assert links(json.loads(path.read_text())) == {"s1": "g2", "s2": "g2", "s3": "g1"}


def test_log_summary_accepts_every_outcome(caplog):
    caplog.set_level(logging.INFO)
    for previous in (None, [sub("s1", "A", parent="g1"), sub("s3", "B", parent="g2")]):
        _wizard.log_summary(postprocess(two_keyless(), "parent", previous=previous), logging.getLogger("t"))
    assert "as in the previous device list" in caplog.text


def choice(devices):
    groups = _wizard.gateway_groups(devices)["groups"]
    return {tuple(d["id"] for d in g["subdevices"]): g["parent"] for g in groups}


def test_gateway_groups_lists_only_what_can_be_chosen():
    devices = [gateway("g0", "Z"), sub("s0", "Z")] + two_keyless()
    postprocess(devices, "parent")
    listed = _wizard.gateway_groups(devices)
    assert [g["id"] for g in listed["gateways"]] == ["g1", "g2"]
    assert choice(devices) == {("s1", "s2"): None, ("s3",): None}
    assert "local_key" not in json.dumps(listed)


def test_assign_then_swap_then_keep_on_the_next_fetch():
    devices = two_keyless()
    _wizard.assign_gateway(devices, "s1", "g1")
    assert choice(devices) == {("s1", "s2"): "g1", ("s3",): None}
    _wizard.assign_gateway(devices, "s3", "g2")
    _wizard.assign_gateway(devices, "s2", "g2")                      # wrong way round: one choice swaps both
    assert links(devices) == {"s1": "g2", "s2": "g2", "s3": "g1"}
    assert keys(devices) == {"g1": "B", "g2": "A"}
    fetched = two_keyless()
    postprocess(fetched, "parent", previous=devices)
    assert links(fetched) == links(devices) and choice(fetched) == choice(devices)


def test_assign_moves_to_a_free_gateway_or_takes_one_over():
    devices = two_keyless()
    _wizard.assign_gateway(devices, "s1", "g1")
    _wizard.assign_gateway(devices, "s1", "g2")
    assert keys(devices) == {"g1": "", "g2": "A"} and "local_key_inferred" not in devices[0]
    _wizard.assign_gateway(devices, "s3", "g2")
    assert links(devices) == {"s1": None, "s2": None, "s3": "g2"} and keys(devices)["g2"] == "B"


@pytest.mark.parametrize("args", [("s1", "g0"), ("s1", "s3"), ("s0", "g1"), ("nope", "g1")])
def test_assign_refuses_what_is_not_listed(args):
    devices = [gateway("g0", "Z"), sub("s0", "Z")] + two_keyless()
    before = copy.deepcopy(devices)
    with pytest.raises(ValueError):
        _wizard.assign_gateway(devices, *args)
    assert devices == before


def test_an_inferred_gateway_flagged_sub_is_still_a_gateway_when_repeated():
    devices = [gateway("g1", sub=True), sub("s1", "A")]
    postprocess(devices, "parent")
    postprocess(devices, "parent")
    assert links(devices) == {"s1": "g1"} and choice(devices) == {("s1",): "g1"}
