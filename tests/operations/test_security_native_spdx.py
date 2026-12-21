"""Keep Trivy's native Docker SPDX identity form strict and local-only."""
from __future__ import annotations

import copy
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security.image_inventory import inventory
from security_image_fixtures import digest, records


class NativeSpdxTests(unittest.TestCase):
    def fixture(self):
        identity = digest("native-container")
        scan, sbom = records("backend", "linux/arm64", identity, identity)
        layers = [digest("layer-a"), digest("layer-a"), digest("layer-b")]
        scan["Metadata"]["DiffIDs"] = layers
        scan["Metadata"]["ImageConfig"]["rootfs"] = {"type": "layers", "diff_ids": layers.copy()}
        root = sbom["packages"][0]
        root.pop("externalRefs")
        root.update(SPDXID="SPDXRef-ContainerImage-native", primaryPackagePurpose="CONTAINER", annotations=[
            {"annotator": "Tool: trivy-0.76.2", "annotationType": "OTHER", "comment": comment}
            for comment in ["ImageID: " + identity, *("DiffID: " + value for value in sorted(layers))]
        ])
        return scan, sbom, identity

    def assess(self, scan, sbom, identity, **options):
        return inventory(scan, sbom, {"schema_version": 1, "exceptions": []},
                         image="threatlens-backend:review", platform="linux/arm64", today=date(2026, 12, 21),
                         local_image_id=identity, **options)

    def test_exact_native_container_configuration_and_all_layer_occurrences_are_bound(self):
        result = self.assess(*self.fixture())
        self.assertEqual(result["subject"]["kind"], "docker_image_id")
        self.assertEqual(result["subject"]["platform"], "linux/arm64")
        self.assertEqual(result["blocking_findings"], 0)

    def test_missing_conflicting_or_repeated_image_identity_is_rejected(self):
        for change in ("missing", "wrong", "duplicate", "wrong-tool", "wrong-root", "duplicate-root"):
            scan, sbom, identity = self.fixture()
            root = sbom["packages"][0]
            if change == "missing":
                root["annotations"].pop(0)
            elif change == "wrong":
                root["annotations"][0]["comment"] = "ImageID: " + digest("another")
            elif change == "duplicate":
                root["annotations"].append(copy.deepcopy(root["annotations"][0]))
            elif change == "wrong-tool":
                root["annotations"][0]["annotator"] = "Unreviewed source"
            elif change == "wrong-root":
                root["primaryPackagePurpose"] = "LIBRARY"
            else:
                sbom["packages"].append(copy.deepcopy(root))
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.assess(scan, sbom, identity)

    def test_incomplete_or_contradictory_rootfs_layers_are_rejected(self):
        for change in ("missing", "extra", "duplicate-lost", "configuration", "metadata", "missing-rootfs"):
            scan, sbom, identity = self.fixture()
            root = sbom["packages"][0]
            if change in {"missing", "duplicate-lost"}:
                root["annotations"].pop(1)
            elif change == "extra":
                root["annotations"].append({"annotator": "Tool: trivy-0.76.2", "annotationType": "OTHER",
                                             "comment": "DiffID: " + digest("unrelated")})
            elif change == "configuration":
                scan["Metadata"]["ImageConfig"]["rootfs"]["diff_ids"].reverse()
            elif change == "metadata":
                scan["Metadata"]["DiffIDs"] = []
            else:
                scan["Metadata"]["ImageConfig"].pop("rootfs")
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.assess(scan, sbom, identity)

    def test_native_annotations_never_override_architecture_or_conflicting_oci_reference(self):
        for change in ("architecture", "oci-reference"):
            scan, sbom, identity = self.fixture()
            if change == "architecture":
                scan["Metadata"]["ImageConfig"]["architecture"] = "amd64"
            else:
                sbom["packages"][0]["externalRefs"] = [{"referenceType": "purl",
                    "referenceLocator": "pkg:oci/threatlens-backend@" + identity + "?arch=amd64"}]
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.assess(scan, sbom, identity)

    def test_registry_subject_still_requires_its_oci_repository_platform_binding(self):
        scan, sbom, identity = self.fixture()
        image = "ghcr.io/patriksi/threatlens-backend@" + digest("manifest")
        scan["ArtifactName"] = sbom["name"] = sbom["packages"][0]["name"] = image
        scan["Metadata"]["RepoDigests"] = [image]
        with self.assertRaisesRegex(ValueError, "SPDX root package"):
            inventory(scan, sbom, {"schema_version": 1, "exceptions": []}, image=image,
                      platform="linux/arm64", today=date(2026, 12, 21))


if __name__ == "__main__":
    unittest.main()
