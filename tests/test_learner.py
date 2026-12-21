"""Regression coverage using Home Assistant events and real storage."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED

from custom_components.power_topology.learner import PowerTopologyLearner
from custom_components.power_topology.passive import observe, suggestions
from custom_components.power_topology.evidence import EvidenceBook


def test_direction_and_contradictions():
    book = EvidenceBook()
    ids = {x: f"sensor.{x}" for x in ["supply", "load", "duplicate", "other"]}
    now = datetime.now(timezone.utc)

    def frame(w, upstream):
        return dict(supply=upstream, load=w, duplicate=w, other=400)

    old = frame(0, 40)
    for i in range(8):
        watts = 75 if i % 2 == 0 else 0
        new = frame(watts, watts + 40)
        observe(book, old, new, ids, ids, now)
        old = new
    assert {r["parent_entity_id"] for r in suggestions(book, ids)} == {"sensor.supply"}
    assert book.get("load", "duplicate") is None
    for i in range(6):
        new = frame(75 if i % 2 == 0 else 0, 40)
        observe(book, old, new, ids, ids, now)
        old = new
    assert not suggestions(book, ids)


def test_same_device_and_gaps():
    book = EvidenceBook()
    ids = {"strip:1": "sensor.one", "strip:2": "sensor.two"}
    now = datetime.now(timezone.utc)
    for old in ({"strip:1": 30, "strip:2": 0}, {"strip:2": 0}):
        observe(book, old, {"strip:1": 80, "strip:2": 50}, ids, ids, now)
    assert not book.relationships


def test_restart(tmp_path):
    asyncio.run(restart(tmp_path))


async def restart(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    entry = SimpleNamespace(entry_id="test")
    registry = SimpleNamespace(entities={})
    devices = SimpleNamespace(async_get=lambda key: None)
    with (
        patch(
            "custom_components.power_topology.learner.er.async_get",
            return_value=registry,
        ),
        patch(
            "custom_components.power_topology.learner.dr.async_get",
            return_value=devices,
        ),
    ):
        learner = PowerTopologyLearner(hass, entry)
        await learner.async_start()
        assert learner.snapshot()["status"] == "waiting"
        for key in ["supply", "strip1", "strip2", "estimate"]:
            registry.entities["sensor." + key] = SimpleNamespace(
                id=key,
                unique_id=f"device-{key[-1]}-2820",
                device_id=key.rstrip("12"),
                disabled_by=None,
                platform="template" if key == "estimate" else "zha",
                original_device_class="power",
                device_class=None,
                unit_of_measurement="W",
            )
        attrs = {"device_class": "power", "unit_of_measurement": "W"}
        for key in registry.entities:
            hass.states.async_set(key, "0", attrs)
        for name, platform in [("one", "zha"), ("second", "other")]:
            registry.entities["switch." + name] = SimpleNamespace(
                device_id="strip",
                disabled_by=None,
                entity_category=None,
                platform=platform,
                unique_id="device-1",
            )
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await hass.async_block_till_done()
        assert learner.snapshot()["power_channels"] == 3
        assert learner.snapshot()["physical_power_devices"] == 2
        assert learner.snapshot()["unpaired_switches"] == 1
        assert learner.snapshot()["metered_switches"] == 1
        assert learner._switch_device_by_entity["switch.one"] == "strip:strip1"
        assert learner.snapshot()["channels_by_integration"] == {"zha": 3}
        hass.states.async_set("switch.one", "off")
        now = datetime.now(timezone.utc)
        for i in range(9):
            level = (i % 2) * 100
            hass.states.async_set("sensor.supply", str(30 + level), attrs)
            hass.states.async_set("sensor.strip1", str(level), attrs)
            await hass.async_block_till_done()
            learner._sample(now + timedelta(minutes=i))
        assert learner.snapshot()["status"] == "suspected"
        assert learner.snapshot()["confirmed_relationships"] == 0
        assert (
            learner.snapshot()["passive_suggestions"][0]["child_entity_id"]
            == "sensor.strip1"
        )
        hass.states.async_set("switch.one", "on")
        await asyncio.sleep(0)
        assert learner.snapshot()["observed_transitions"] == 1
        before = learner.snapshot()
        await learner.async_stop()
        replacement = PowerTopologyLearner(hass, entry)
        await replacement.async_start()
        assert replacement.snapshot() == before
        await replacement.async_stop()


def test_low_power_needs_repeated_unique_evidence():
    ids = {x: f"sensor.{x}" for x in ("parent", "camera", "other")}
    now = datetime.now(timezone.utc)

    def run(mirror):
        book = EvidenceBook()
        old = dict(parent=60, camera=0, other=30)
        for i in range(12):
            watts = 4 if i % 2 == 0 else 0
            new = dict(
                parent=60 + watts, camera=watts, other=30 + (watts if mirror else 0)
            )
            observe(book, old, new, ids, ids, now)
            book = EvidenceBook.from_dict(book.to_dict())
            if i < 11:
                assert not suggestions(book, ids)
            old = new
        return suggestions(book, ids)

    assert not run(True)
    rows = run(False)
    assert len(rows) == 1
    assert rows[0]["child_entity_id"] == "sensor.camera"
    assert rows[0]["parent_entity_id"] == "sensor.parent"
