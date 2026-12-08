"""Read-only smoke tests for a MOSS instance.

These tests only send GET requests, so they are safe to run against
production. The checks themselves live in expectations.yml.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import requests
import yaml

CONFIG = yaml.safe_load(
    (Path(__file__).parent / "expectations.yml").read_text(encoding="utf-8")
)
# With only MOSS_BASE_URL set (e.g. a local deployment), no instance is
# selected, so no per-instance skips apply.
INSTANCE = os.environ.get("MOSS_INSTANCE") or (
    None if os.environ.get("MOSS_BASE_URL") else "dev"
)
TIMEOUT = float(os.environ.get("MOSS_TIMEOUT", "30"))


def _base_url() -> str:
    url = os.environ.get("MOSS_BASE_URL") or CONFIG["instances"].get(INSTANCE)
    if not url:
        raise pytest.UsageError(
            f"Unknown MOSS_INSTANCE {INSTANCE!r}; set MOSS_BASE_URL or use one of "
            f"{sorted(CONFIG['instances'])}"
        )
    return url.rstrip("/")


BASE_URL = _base_url()


@pytest.fixture(scope="session")
def session() -> requests.Session:
    with requests.Session() as s:
        s.headers["User-Agent"] = "moss-smoke-tests"
        yield s


@pytest.mark.parametrize("check", CONFIG["checks"], ids=lambda c: c["id"])
def test_check(session: requests.Session, check: dict) -> None:
    reason = (check.get("skip") or {}).get(INSTANCE)
    if reason:
        pytest.skip(reason)

    url = BASE_URL + check["path"]
    response = session.get(url, headers={"Accept": check["accept"]}, timeout=TIMEOUT)

    assert response.status_code == check["status"], (
        f"GET {url} (Accept: {check['accept']}) returned {response.status_code}, "
        f"expected {check['status']}: {response.text[:300]}"
    )
    if "content_type" in check:
        content_type = response.headers.get("Content-Type", "")
        assert content_type.startswith(check["content_type"]), (
            f"GET {url} returned Content-Type {content_type!r}, "
            f"expected {check['content_type']!r}"
        )
    if "contains" in check:
        assert check["contains"] in response.text, (
            f"GET {url} body does not contain {check['contains']!r}: "
            f"{response.text[:300]}"
        )


def test_modules_have_self_links(session: requests.Session) -> None:
    response = session.get(
        f"{BASE_URL}/modules",
        headers={"Accept": "application/hal+json"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    modules = response.json()["_embedded"]["modules"]
    assert modules, "no modules are registered"
    for module in modules:
        assert module.get("id"), f"module without id: {module}"
        assert module["_links"]["self"]["href"], f"module without self link: {module}"


def test_sparql_returns_a_binding(session: requests.Session) -> None:
    response = session.get(
        f"{BASE_URL}/sparql",
        params={"query": "SELECT * WHERE { ?s ?p ?o } LIMIT 1"},
        headers={"Accept": "application/sparql-results+json"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    bindings = response.json()["results"]["bindings"]
    assert len(bindings) == 1, f"expected one binding, got {bindings}"
