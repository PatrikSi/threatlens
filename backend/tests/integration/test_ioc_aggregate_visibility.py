"""Cross-feed IOC labels must never disclose another observation's spelling."""

import uuid

import pytest
from sqlalchemy import select

from app.models.data_policy import HandlingLabel, UNRESTRICTED_HANDLING_LABEL_ID
from app.models.investigation import InvestigationActivity, InvestigationEvidence
from app.models.ioc import IOC, ItemIOC
from app.services.investigation_ioc_values import IOC_FORMAT_KEY, LEGACY_IOC_TITLE
from app.services.ioc_extraction import extract_iocs
from app.services.ioc_storage import replace_item_iocs
from tests.integration.test_investigation_data_policy_api import (
    _create_investigation,
    _create_item,
    _create_restricted_label,
    _search_candidates,
    _set_policy_mode,
)
from tests.integration.test_mcp_read_service import _call, _context


def _mcp_title(db, analyst, investigation):
    response = _call(
        db,
        _context(db, analyst),
        "get_investigation",
        {"investigation_id": investigation["id"]},
    )
    return response["data"]["evidence"][0]["title"]


@pytest.mark.parametrize("restricted_first", [False, True])
def test_shared_ioc_uses_normalized_value_in_graph_candidates_and_evidence(
    client, auth_headers, db_session, seed_users, monkeypatch, restricted_first
):
    headers = auth_headers["analyst"]
    investigation = _create_investigation(client, headers, title="Shared IOC")
    unrestricted = db_session.get(HandlingLabel, UNRESTRICTED_HANDLING_LABEL_ID)
    restricted = _create_restricted_label(db_session, seed_users)
    _, visible = _create_item(db_session, unrestricted, title="Visible observation")
    _, hidden = _create_item(db_session, restricted, title="Restricted observation")
    visible_raw, hidden_raw, normalized = (
        "Common.example",
        "WWW.COMMON[.]example",
        "common.example",
    )
    observations = [(visible, visible_raw), (hidden, hidden_raw)]
    if restricted_first:
        observations.reverse()
    for item, raw in observations:
        replace_item_iocs(
            db_session,
            item_id=item.id,
            extracted=extract_iocs(title=raw, summary=None, article_text=None),
        )
    db_session.commit()
    ioc = db_session.scalars(select(IOC).where(IOC.value_norm == normalized)).one()
    assert ioc.value_raw == observations[0][1]
    for item, raw in observations:
        link = db_session.scalar(select(ItemIOC).where(ItemIOC.item_id == item.id))
        assert link.evidence_json[0]["raw"] == raw
    _set_policy_mode(db_session, seed_users, monkeypatch, mode="enforced")

    node_id = f"ioc:{ioc.id}"
    for params in ({}, {"focus_node_id": node_id}):
        graph = client.get(f"/items/{visible.id}/graph", params=params, headers=headers)
        assert graph.status_code == 200, graph.text
        nodes = {node["id"]: node for node in graph.json()["nodes"]}
        assert nodes[node_id]["label"] == normalized
        assert f"item:{hidden.id}" not in nodes
        assert hidden_raw not in graph.text

    path = f"/investigations/{investigation['id']}"
    search = _search_candidates(
        client,
        f"{path}/evidence-candidates",
        params={"q": normalized, "source_types": "ioc", "range": "7d"},
        headers=headers,
    )
    assert search.status_code == 200, search.text
    candidate = search.json()["candidates"][0]
    assert candidate["title"] == f"Domain: {normalized}"
    assert candidate["metadata"]["value"] == normalized
    assert candidate["metadata"]["observation_count"] == 1
    assert hidden_raw not in search.text

    attached = client.post(
        f"{path}/evidence",
        headers=headers,
        json={
            "source_type": "ioc",
            "source_id": str(ioc.id),
            "expected_version": investigation["version"],
        },
    )
    assert attached.status_code == 200, attached.text
    evidence = attached.json()["evidence"][0]
    assert evidence["title_snapshot"] == f"domain: {normalized}"
    assert evidence["metadata_snapshot"]["value"] == normalized
    assert hidden_raw not in attached.text and IOC_FORMAT_KEY not in attached.text
    activity = client.get(f"{path}/activity", headers=headers)
    assert activity.status_code == 200, activity.text
    added = next(
        row
        for row in activity.json()["activities"]
        if row["action"] == "investigation.evidence_added"
    )
    assert added["details"]["source_title"] == evidence["title_snapshot"]
    assert hidden_raw not in activity.text and IOC_FORMAT_KEY not in activity.text
    assert (
        _mcp_title(db_session, seed_users["analyst"], investigation)
        == evidence["title_snapshot"]
    )


def test_legacy_ioc_evidence_and_activity_hide_unattributed_spelling(
    client, auth_headers, db_session, seed_users
):
    headers = auth_headers["analyst"]
    investigation = _create_investigation(client, headers, title="Legacy evidence")
    raw = "WWW.LEGACY[.]example"
    evidence = InvestigationEvidence(
        investigation_id=uuid.UUID(investigation["id"]),
        source_type="ioc",
        source_id=uuid.uuid4(),
        title_snapshot=f"domain: {raw}",
        metadata_snapshot_json={"ioc_type": "domain", "value": raw},
    )
    db_session.add(evidence)
    db_session.flush()
    activity = InvestigationActivity(
        investigation_id=evidence.investigation_id,
        action="investigation.evidence_added",
        entity_type="evidence",
        entity_id=evidence.id,
        details_json={
            "source_type": "ioc",
            "source_id": str(evidence.source_id),
            "source_title": evidence.title_snapshot,
        },
    )
    db_session.add(activity)
    db_session.commit()
    path = f"/investigations/{investigation['id']}"
    for suffix in ("", "/evidence", "/activity"):
        response = client.get(path + suffix, headers=headers)
        assert response.status_code == 200, response.text
        assert LEGACY_IOC_TITLE in response.text and raw not in response.text
        if suffix != "/activity":
            assert response.json()["evidence"][0]["metadata_snapshot"] == {
                "ioc_type": "domain"
            }
    assert (
        _mcp_title(db_session, seed_users["analyst"], investigation) == LEGACY_IOC_TITLE
    )
    db_session.refresh(evidence)
    db_session.refresh(activity)
    assert evidence.metadata_snapshot_json["value"] == raw
    assert raw in activity.details_json["source_title"]
    evidence_id = evidence.id
    removed = client.delete(
        f"{path}/evidence/{evidence_id}",
        headers=headers,
        params={"expected_version": investigation["version"]},
    )
    assert removed.status_code == 200, removed.text
    removal = db_session.scalar(
        select(InvestigationActivity).where(
            InvestigationActivity.action == "investigation.evidence_removed",
            InvestigationActivity.entity_id == evidence_id,
        )
    )
    assert removal.details_json["source_title"] == LEGACY_IOC_TITLE
