from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security.check_distribution_readiness import assess

HASH = "a" * 64
TODAY = date(2026, 12, 20)


class DistributionGateTests(unittest.TestCase):
    def resolved(self):
        # Entirely synthetic record; never a project license approval.
        return {"schema_version": 1, "sources_lock_sha256": HASH, "disposition": "resolved",
                "delivery_model": "public-oci-images-via-ghcr",
                "owner": "synthetic release owner", "reviewer": "synthetic independent reviewer",
                "reviewed": "2026-12-20", "license_basis": "Synthetic documented basis; no actual license choice",
                "evidence": ["https://example.test/review"],
                "source_delivery_references": ["https://example.test/source-manifest"],
                "source_artifact": {"url": "https://github.com/PatrikSi/threatlens/releases/download/sources-postgres-16.16-"
                                          + HASH[:12] + "/postgres-16.16-apt-sources.zip",
                                    "sha256": HASH, "source_manifest_sha256": HASH, "bytes": 123},
                "application_source_artifacts": {
                    component: {"url": "https://github.com/PatrikSi/threatlens/releases/download/" + prefix + HASH[:12] + "/" + filename,
                                "sha256": HASH, "source_manifest_sha256": HASH, "bytes": 123}
                    for component, prefix, filename in (("backend", "sources-backend-apt-", "backend-apt-sources.zip"),
                                                        ("web", "sources-web-alpine-", "web-alpine-sources.zip"))}}

    def test_pending_record_blocks_external_publication_without_changing_local_quality(self):
        result = assess({**self.resolved(), "disposition": "pending"}, source_hash=HASH, today=TODAY)
        self.assertFalse(result["publication_allowed"])
        self.assertFalse(result["legal_clearance"])

    def test_source_lock_change_invalidates_an_older_resolved_record(self):
        self.assertFalse(assess(self.resolved(), source_hash="b" * 64, today=TODAY)["publication_allowed"])

    def test_complete_bound_record_satisfies_only_the_engineering_prerequisite(self):
        result = assess(self.resolved(), source_hash=HASH, today=TODAY)
        self.assertTrue(result["publication_allowed"])
        self.assertFalse(result["legal_clearance"])

    def test_resolved_label_without_actual_owner_evidence_or_source_delivery_cannot_pass(self):
        for field in ("owner", "reviewer", "delivery_model", "license_basis", "reviewed", "evidence", "source_delivery_references", "source_artifact", "application_source_artifacts"):
            record = self.resolved()
            record.pop(field)
            with self.subTest(field=field):
                self.assertFalse(assess(record, source_hash=HASH, today=TODAY)["publication_allowed"])

    def test_partial_or_mislabeled_application_sources_cannot_pass(self):
        record = self.resolved()
        for changed in ({"backend": record["application_source_artifacts"]["backend"]},
                        {"backend": record["application_source_artifacts"]["web"], "web": record["application_source_artifacts"]["backend"]}):
            with self.subTest(changed=changed):
                self.assertFalse(assess({**record, "application_source_artifacts": changed}, source_hash=HASH, today=TODAY)["publication_allowed"])

    def test_credential_bearing_references_or_future_review_cannot_pass(self):
        for changes in ({"evidence": ["https://user:secret@example.test/review"]},
                        {"source_delivery_references": ["https://example.test/source?token=synthetic"]},
                        {"delivery_model": "private-local-tests"},
                        {"reviewed": "2026-12-21"}, {"reviewer": "synthetic release owner"}):
            with self.subTest(changes=changes):
                self.assertFalse(assess({**self.resolved(), **changes}, source_hash=HASH, today=TODAY)["publication_allowed"])


if __name__ == "__main__":
    unittest.main()
