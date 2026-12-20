"""Exercise the mounted ASGI boundary that can shadow the product schema."""

from pathlib import Path
import sys

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts/operations"))
from qualification_workload import bind_product_openapi, product_navigation  # noqa: E402


@pytest.mark.parametrize("cursor", [False, True])
def test_qualification_schema_and_requests_bind_to_the_mounted_product(cursor):
    product, harness = FastAPI(), FastAPI()
    product.add_api_route("/v1/items", lambda: {"items": []}, methods=["GET"])
    product.add_api_route("/v1/stats/overview", lambda: {}, methods=["GET"])
    if cursor:
        product.add_api_route("/v1/items/library", lambda: {"items": [], "next_cursor": None}, methods=["GET"])
    harness.add_api_route("/__browser__/ready", lambda: {"ready": True}, methods=["GET"])
    harness.mount("/", product)
    with TestClient(harness) as client:
        # Reproduce the original shadowing, including FastAPI's cached schema.
        shadowed = client.get("/openapi.json").json()
        assert "/__browser__/ready" in shadowed["paths"]
        assert "/v1/items" not in shadowed["paths"]
        bind_product_openapi(harness, product)
        schema = client.get("/openapi.json").json()
        assert product_navigation(schema) == ("cursor" if cursor else "offset")
        assert "/__browser__/ready" not in schema["paths"]
        if cursor:
            assert client.get("/v1/items/library").json() == {"items": [], "next_cursor": None}
