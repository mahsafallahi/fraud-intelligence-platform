"""Every published port binds 127.0.0.1 (Phase 9, docs/phase9_design.md §1.4, stop S15). Runs in CI."""

import copy

import pytest
import yaml

from tests.conftest import PROJECT_ROOT

COMPOSE = PROJECT_ROOT / "docker-compose.yml"


def port_problems(doc: dict) -> list[str]:
    problems = []
    for name, svc in (doc.get("services") or {}).items():
        if svc.get("network_mode") == "host":
            problems.append(f"{name}: network_mode host")
        for p in svc.get("ports") or []:
            if isinstance(p, dict):                                   # long syntax
                if str(p.get("host_ip")) != "127.0.0.1":
                    problems.append(f"{name}: {p}")
            elif not str(p).startswith("127.0.0.1:") or str(p).count(":") != 2:
                problems.append(f"{name}: {p}")
    return problems


@pytest.fixture(scope="module")
def compose():
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))


def test_every_port_is_loopback_only(compose):
    assert port_problems(compose) == []
    assert "network_mode: host" not in COMPOSE.read_text(encoding="utf-8")


def test_api_and_assistant_publish_exactly_their_port(compose):
    s = compose["services"]
    assert s["api"]["ports"] == ["127.0.0.1:8000:8000"]
    assert s["assistant"]["ports"] == ["127.0.0.1:8001:8001"]
    assert s["api"]["profiles"] == ["api"] and s["assistant"]["profiles"] == ["assistant"]


def test_assistant_reaches_ollama_on_the_host_without_exposing_it(compose):
    a = compose["services"]["assistant"]
    assert a["environment"]["OLLAMA_URL"] == "http://host.docker.internal:11434"
    assert "host.docker.internal:host-gateway" in a["extra_hosts"]
    assert a["read_only"] is True
    assert all(v.endswith(":ro") for v in a["volumes"])
    assert "OLLAMA_HOST" not in COMPOSE.read_text(encoding="utf-8")


@pytest.mark.parametrize("bad", ["8000:8000", "0.0.0.0:8000:8000", {"target": 8000, "published": 8000},
                                 {"target": 8000, "published": 8000, "host_ip": "0.0.0.0"}])
def test_positive_control_a_public_port_is_found(compose, bad):
    doc = copy.deepcopy(compose)
    doc["services"]["api"]["ports"] = [bad]
    assert port_problems(doc) == [f"api: {bad}"]
    doc = copy.deepcopy(compose)
    doc["services"]["api"]["network_mode"] = "host"
    assert "api: network_mode host" in port_problems(doc)
