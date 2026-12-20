import pytest


@pytest.mark.parametrize("path", ["/v1/items", "/v1/research/sessions", "/v1/reports/library", "/v1/auth/me"])
def test_unauthenticated_private_routes_are_not_cacheable(client, path):
    result = client.get(path)
    assert result.status_code in {401, 403}
    assert result.headers.get_list("cache-control") == ["no-store"]


@pytest.mark.parametrize("path", ["/v1/items", "/v1/research/sessions", "/v1/reports/library", "/v1/auth/me"])
def test_authenticated_api_reads_are_not_cacheable(client, auth_headers, path):
    result = client.get(path, headers=auth_headers["analyst"])
    assert result.status_code == 200
    assert result.headers.get_list("cache-control") == ["no-store"]


def test_middleware_preflight_and_unknown_routes_are_private(client):
    result = client.options("/v1/items", headers={
        "Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET",
    })
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    assert client.get("/v1/not-a-real-resource").headers["cache-control"] == "no-store"
