"""The version initialize reports, and the 0.0.0 it falls back to without metadata."""

from importlib.metadata import PackageNotFoundError, version

import pytest

import hadathna_mcp.server as server
from hadathna_mcp.api import package_version

pytestmark = pytest.mark.anyio


def test_the_package_version_is_what_was_installed():
    assert package_version() == version("hadathana-mcp")


def test_missing_package_metadata_reports_0_0_0(monkeypatch):
    def missing(name: str) -> str:
        raise PackageNotFoundError(name)

    monkeypatch.setattr("hadathna_mcp.api.version", missing)

    assert package_version() == "0.0.0"


async def test_initialize_reports_the_package_version(connect):
    async with connect() as client:
        assert client.server_info is not None
        assert client.server_info.version == version("hadathana-mcp")


async def test_initialize_reports_the_fallback_version(connect, monkeypatch):
    monkeypatch.setattr(server, "package_version", lambda: "0.0.0")

    async with connect() as client:
        assert client.server_info is not None
        assert client.server_info.version == "0.0.0"
