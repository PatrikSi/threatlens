#!/usr/bin/env python3
"""Collect complete commit-bound Alpine recipe directories and checksum-bound sources."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import quote

if __package__:
    from .application_metadata import (HEX40, HEX64, NAME, PLATFORMS, apk_inventory, git_blob,
                                       recipe_sources, relative_path, sha256, source_groups,
                                       source_url, tree_entries, verify_git_tree)
else:
    from application_metadata import (HEX40, HEX64, NAME, PLATFORMS, apk_inventory, git_blob,
                                      recipe_sources, relative_path, sha256, source_groups,
                                      source_url, tree_entries, verify_git_tree)

KIND = "web-alpine-corresponding-source"
API = "https://api.github.com/repos/alpinelinux/aports/git/trees/"
RAW = "https://raw.githubusercontent.com/alpinelinux/aports/"
MIRROR = "https://distfiles.alpinelinux.org/distfiles/v3.24/"
MAX_SOURCE_BYTES = 1_000_000_000
MAX_BUNDLE_BYTES = 4_000_000_000
LICENSES = {
    "GPL-2.0.txt": "df0f0b30b87a86746921a95164387878646d6aa0683a7b211fa8a40e114d6111",
    "GPL-3.0.txt": "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986",
    "LGPL-2.1.txt": "96131738ed6ddc1cde3e1482a125a227b5a5b4988131b0b4bc275cfe373664d8",
    "LGPL-3.0.txt": "e3a994d82e644b03a792a930f574002658412f62407f5fee083f2555c5f23118",
    "MPL-2.0.txt": "66c10535a495f4cd8115607e890f8116d657064b98557f660c51e123b3f3fee6",
}
README = (
    "Exact Alpine GPL/LGPL/MPL-labelled package source materials for the recorded ThreatLens web images.\n"
    "inventories/ retains actual installed APK databases and stopped-image inspections for both platforms.\n"
    "recipes/ retains complete official commit-bound APKBUILD directories, including patches/configuration.\n"
    "Git mode120000 entries are stored as ordinary link-target text files, never active links; the lock\n"
    "records their original modes. Restore recorded executable modes and recreate only those validated\n"
    "in-directory links before rebuilding.\n"
    "metadata/ retains the official Git tree directory chain; sources/ retains all remote SHA512 members.\n"
    "Imported APKBUILD instructions are not executed, evaluated or sourced by this collector.\n"
    "Other APK packages, including the separately noticed nginx packages, are not claimed as aports source coverage.\n"
    "Verify the archive SHA256 and repeat application_sources.py --verify-only offline before use.\n"
    "The image retains its APK metadata, full GPL/LGPL/MPL texts and source-access directions separately.\n"
    "Engineering source-byte/coverage evidence is not legal clearance or a runtime qualification.\n"
)


class SourceRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        source_url(new_url)
        return super().redirect_request(request, response, code, message, headers, new_url)


class NoMetadataRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        raise ValueError("Official recipe metadata redirects are not accepted")


def safe_tree(root: Path) -> None:
    if any(path.is_symlink() for path in (root, *root.parents)):
        raise ValueError("Application source paths must not traverse symlinks")
    if root.exists() and not root.is_dir():
        if not stat.S_ISREG(root.stat().st_mode):
            raise ValueError("Application source inputs require ordinary files")
        return
    if root.exists():
        for parent, directories, files in os.walk(root, followlinks=False, onerror=lambda error: (_ for _ in ()).throw(error)):
            for name in (*directories, *files):
                path = Path(parent) / name
                if path.is_symlink() or (not path.is_dir() and not stat.S_ISREG(path.stat().st_mode)):
                    raise ValueError("Application source materials require ordinary files and directories")


def atomic_json(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(document, indent=2, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _official_bytes(url: str, limit: int = 8_000_000) -> bytes:
    if not (url.startswith(API) or url.startswith(RAW)):
        raise ValueError("Recipe metadata requires the exact official aports repository")
    request = urllib.request.Request(url, headers={"User-Agent": "ThreatLens-application-source/1"})
    opener = urllib.request.build_opener(NoMetadataRedirects())
    with opener.open(request, timeout=30) as response:
        if response.url != url:
            raise ValueError("Official recipe metadata redirects are not accepted")
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Official recipe metadata exceeds the bounded size")
    return data


def _tree(identifier: str, destination: Path, *, commit_projection: bool = False) -> dict:
    if not HEX40.fullmatch(identifier):
        raise ValueError("A full official Git identity is required")
    data = _official_bytes(API + identifier)
    document = json.loads(data)
    if document.get("sha") != identifier:
        raise ValueError("Official Git lookup returned a different requested identity")
    verify_git_tree(document, commit_projection=commit_projection)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    return document


def _directory(tree: dict, name: str) -> str:
    matches = [row for row in tree["tree"] if row.get("path") == name]
    if (len(matches) != 1 or matches[0].get("type") != "tree" or matches[0].get("mode") != "040000"
            or not HEX40.fullmatch(matches[0].get("sha", ""))):
        raise ValueError("The exact source recipe directory is absent from the official tree")
    return matches[0]["sha"]


def _recipe(origin: str, commit: str, root: Path) -> dict:
    if not NAME.fullmatch(origin) or not HEX40.fullmatch(commit):
        raise ValueError("Exact aports origin and commit are required")
    key = origin + "-" + commit
    directory = root / "recipes" / key
    metadata = root / "metadata" / key
    top = _tree(commit, metadata / "root.json", commit_projection=True)
    main_sha = _directory(top, "main")
    main = _tree(main_sha, metadata / "main.json")
    recipe_sha = _directory(main, origin)
    tree = _tree(recipe_sha, metadata / "recipe.json")
    # Fetch all subdirectories explicitly: a nonrecursive tree cannot prove their contents.
    entries = _recursive_tree(tree, metadata, "", [])
    files = tree_entries({"truncated": False, "tree": entries})
    for row in files:
        url = RAW + commit + "/main/" + origin + "/" + quote(row["path"], safe="/")
        data = _official_bytes(url, 2_000_000)
        if len(data) != row["size"] or git_blob(data) != row["git_blob_sha1"]:
            raise ValueError("Recipe bytes differ from the official Git tree")
        path = directory / row["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        row["sha256"] = hashlib.sha256(data).hexdigest()
    _validate_link_blobs(directory, files)
    parsed = recipe_sources((directory / "APKBUILD").read_bytes())
    local = {row["path"]: row for row in files}
    for member in parsed["sources"]:
        if member["kind"] == "recipe" and member["name"] not in local:
            raise ValueError("A checksum-listed local source is missing from the complete recipe directory")
    proofs = [{"path": str(path.relative_to(root)), "sha256": sha256(path)} for path in sorted(metadata.glob("*.json"))]
    return {"origin": origin, "commit": commit, "repository": "main", "recipe_tree": recipe_sha,
            "root_lookup_kind": "github-commit-tree-projection",
            "root_tree_content_sha1": verify_git_tree(top, commit_projection=True),
            "files": files, "proofs": proofs, **parsed}


def _validate_link_blobs(directory: Path, files: list[dict]) -> None:
    """Retain Git link text as inert ordinary files, with exact original modes in the lock."""
    entries = {row["path"]: row for row in files}
    for row in files:
        if row["mode"] != "120000":
            continue
        data = (directory / row["path"]).read_bytes()
        target = relative_path(data.decode("utf-8"))
        resolved = str(Path(row["path"]).parent / target)
        if resolved not in entries or entries[resolved]["mode"] not in ("100644", "100755"):
            raise ValueError("Recipe link text must bind a retained ordinary file within its directory")


def _recursive_tree(document: dict, metadata: Path, prefix: str, visited: list[str]) -> list[dict]:
    if len(visited) > 40 or document.get("sha") in visited:
        raise ValueError("Recipe tree recursion is cyclic or exceeds its bound")
    visited = [*visited, document.get("sha")]
    result = []
    for row in document["tree"]:
        name = relative_path(row.get("path"))
        if "/" in name:
            raise ValueError("Nonrecursive official tree has an unexpected nested path")
        entry = {**row, "path": prefix + name}
        result.append(entry)
        if row.get("type") == "tree":
            nested = _tree(row["sha"], metadata / ("subtree-" + row["sha"] + ".json"))
            result.extend(_recursive_tree(nested, metadata, prefix + name + "/", visited))
    return result


def _platform_inputs(inputs: dict, root: Path) -> tuple[dict, dict]:
    if inputs.get("schema_version") != 1 or set(inputs.get("platforms", {})) != set(PLATFORMS):
        raise ValueError("Actual web filesystem inputs from both platforms are required")
    identities, inventories = {}, {}
    for platform, row in inputs["platforms"].items():
        inventory, inspection = Path(row["inventory"]), Path(row["inspection"])
        safe_tree(inventory)
        safe_tree(inspection)
        raw = json.loads(inspection.read_text())
        if isinstance(raw, list) and len(raw) == 1:
            raw = raw[0]
        identity = _image_identity(raw, platform)
        capture = _capture_identity(Path(row["capture"]), inventory, inspection, platform, identity)
        key = platform.replace("/", "-")
        target = root / "inventories" / key
        target.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(inventory, target / "installed")
        # Docker inspection can contain private environment values. Publish only identity fields.
        minimal = {"Id": identity["image_id"], "Os": "linux", "Architecture": platform.split("/")[1],
                   "Config": {"Labels": {"org.opencontainers.image.title": "ThreatLens Web",
                                         "org.opencontainers.image.version": identity["version"],
                                         "org.opencontainers.image.revision": identity["source_revision"]}}}
        atomic_json(target / "image.json", minimal)
        atomic_json(target / "capture.json", capture)
        inventories[platform] = apk_inventory(inventory.read_bytes(), platform)
        identities[platform] = {"inventory_sha256": sha256(inventory), "inspection_sha256": sha256(target / "image.json"),
                                "input_inspection_sha256": sha256(inspection), "capture_sha256": sha256(target / "capture.json"),
                                "input_capture_sha256": sha256(Path(row["capture"])), **identity}
    if len({(row["version"], row["source_revision"]) for row in identities.values()}) != 1:
        raise ValueError("Both observed web images must belong to the same project release revision")
    return identities, inventories


def _capture_identity(path: Path, inventory: Path, inspection: Path, platform: str, identity: dict) -> dict:
    safe_tree(path)
    report = json.loads(path.read_text())
    web = report.get("components", {}).get("web", {})
    if (report.get("schema_version") != 1 or report.get("passed") is not True or report.get("cleanup_verified") is not True
            or report.get("platform") != platform or report.get("expected_version") != identity["version"]
            or report.get("expected_revision") != identity["source_revision"] or web.get("passed") is not True
            or web.get("image_id") != identity["image_id"] or web.get("copied_without_execution") is not True):
        raise ValueError("An actual successful stopped web capture with verified cleanup is required")
    for kind, file, expected_path in (("inventory", inventory, "web/installed"), ("inspection", inspection, "web/image.json")):
        row = web[kind]
        if (row.get("path") != expected_path or row.get("bytes") != file.stat().st_size
                or row.get("sha256") != sha256(file)):
            raise ValueError("Application inventory and image must belong to the same actual stopped capture")
    return {"schema_version": 1, "platform": platform, "passed": True, "cleanup_verified": True,
            "input_capture_sha256": sha256(path), "image_id": identity["image_id"],
            "input_inventory_sha256": sha256(inventory), "input_inspection_sha256": sha256(inspection),
            "version": identity["version"], "source_revision": identity["source_revision"], "copied_without_execution": True}


def _image_identity(raw: dict, platform: str) -> dict:
    if isinstance(raw, list) and len(raw) == 1:
        raw = raw[0]
    if not isinstance(raw, dict) or not isinstance(raw.get("Config"), dict):
        raise ValueError("An observed minimal Docker image inspection is required")
    labels = raw["Config"].get("Labels")
    image_id = raw.get("Id", "")
    if (raw.get("Os") != "linux" or raw.get("Architecture") != platform.split("/")[1]
            or not isinstance(image_id, str) or not image_id.startswith("sha256:") or not HEX64.fullmatch(image_id[7:])
            or not isinstance(labels, dict)
            or labels.get("org.opencontainers.image.title") != "ThreatLens Web"
            or not labels.get("org.opencontainers.image.version")
            or not HEX40.fullmatch(labels.get("org.opencontainers.image.revision", ""))):
        raise ValueError("Observed web image identity, platform and project source revision are required")
    return {"image_id": image_id, "version": labels["org.opencontainers.image.version"],
            "source_revision": labels["org.opencontainers.image.revision"]}


def prepare(inputs: dict, output: Path) -> dict:
    """Retain actual inventories and full official recipe directories; never execute them."""
    safe_tree(output)
    if output.exists() and any(output.iterdir()):
        raise ValueError("Prepare requires a new empty application source directory")
    output.mkdir(parents=True, exist_ok=True)
    identities, inventories = _platform_inputs(inputs, output)
    groups = source_groups(inventories)
    recipes = []
    for (origin, commit), packages in sorted(groups.items()):
        recipe = _recipe(origin, commit, output)
        if {row["version"] for row in packages} != {recipe["version"]}:
            raise ValueError("Installed APK versions differ from their exact recipe revision")
        recipes.append(recipe)
    lock = {"schema_version": 1, "kind": KIND, "platforms": identities, "packages": inventories,
            "recipes": recipes, "source_mirror": MIRROR,
            "scope": "All GPL/LGPL/MPL-labelled APK package origins; other packages retain separate notices and provenance.",
            "legal_clearance": False}
    atomic_json(output / "application-source-lock.json", lock)
    return lock


def _source_path(recipe: dict, member: dict) -> str:
    if (not NAME.fullmatch(recipe["origin"]) or not HEX40.fullmatch(recipe["commit"])
            or member.get("kind") not in ("remote", "recipe")):
        raise ValueError("Unsafe application source subject")
    key = recipe["origin"] + "-" + recipe["commit"]
    directory = "recipes" if member["kind"] == "recipe" else "sources"
    return directory + "/" + key + "/" + relative_path(member["name"])


def retrieve(member: dict, path: Path, *, max_bytes: int = MAX_SOURCE_BYTES) -> None:
    if path.exists():
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha512").hexdigest() == member["sha512"]:
                return
        raise ValueError("Existing application source checksum differs")
    path.parent.mkdir(parents=True, exist_ok=True)
    candidates = [MIRROR + quote(member["name"], safe=""), source_url(member["url"])]
    for url in dict.fromkeys(candidates):
        temporary = None
        try:
            request = urllib.request.Request(source_url(url), headers={"User-Agent": "ThreatLens-application-source/1"})
            with urllib.request.build_opener(SourceRedirects()).open(request, timeout=60) as response:
                with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                    temporary = Path(stream.name)
                    observed, size = hashlib.sha512(), 0
                    while chunk := response.read(1024 * 1024):
                        size += len(chunk)
                        if size > min(MAX_SOURCE_BYTES, max_bytes):
                            raise ValueError("Source archive exceeds the bounded size")
                        stream.write(chunk)
                        observed.update(chunk)
                    if not size or observed.hexdigest() != member["sha512"]:
                        raise ValueError("Source archive differs from the official recipe checksum")
                    stream.flush()
                    os.fsync(stream.fileno())
            os.replace(temporary, path)
            return
        except (OSError, ValueError):
            if url == candidates[-1]:
                raise
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    raise ValueError("No checksum-matching application source is available")


def _verify_recipe(recipe: dict, root: Path) -> set[str]:
    origin, commit = recipe["origin"], recipe["commit"]
    if (recipe.get("repository") != "main" or not NAME.fullmatch(origin) or not HEX40.fullmatch(commit)):
        raise ValueError("Application source recipe is outside the exact official main origin")
    key = origin + "-" + commit
    proofs = {}
    for proof in recipe["proofs"]:
        path = relative_path(proof["path"])
        filename = Path(path).name
        if (not path.startswith("metadata/" + key + "/") or path in proofs or sha256(root / path) != proof["sha256"]
                or filename not in ("root.json", "main.json", "recipe.json")
                and not (filename.startswith("subtree-") and filename.endswith(".json")
                         and HEX40.fullmatch(filename[8:-5]))):
            raise ValueError("Official recipe tree proof differs")
        proofs[path] = json.loads((root / path).read_text())
        verify_git_tree(proofs[path], commit_projection=path.endswith("/root.json"))
    base = "metadata/" + key + "/"
    top, main, tree = (proofs[base + name] for name in ("root.json", "main.json", "recipe.json"))
    if (top.get("sha") != commit or recipe.get("root_lookup_kind") != "github-commit-tree-projection"
            or verify_git_tree(top, commit_projection=True) != recipe.get("root_tree_content_sha1")
            or _directory(top, "main") != main.get("sha") or _directory(main, origin) != tree.get("sha")
            or tree.get("sha") != recipe.get("recipe_tree")):
        raise ValueError("Official recipe directory chain differs")
    entries = _retained_tree(tree, proofs, base, "", [])
    expected_proofs = {base + name for name in ("root.json", "main.json", "recipe.json")}
    expected_proofs.update(base + "subtree-" + row["sha"] + ".json" for row in entries if row["type"] == "tree")
    if set(proofs) != expected_proofs:
        raise ValueError("The complete recipe proof set must not include unrelated metadata")
    expected = tree_entries({"truncated": False, "tree": entries})
    actual = [{key: row[key] for key in ("path", "git_blob_sha1", "size", "mode")} for row in recipe["files"]]
    if actual != expected:
        raise ValueError("The complete official recipe directory is required")
    paths = set(proofs)
    for row in recipe["files"]:
        path = "recipes/" + key + "/" + relative_path(row["path"])
        data = (root / path).read_bytes()
        if (len(data) != row["size"] or git_blob(data) != row["git_blob_sha1"]
                or hashlib.sha256(data).hexdigest() != row["sha256"]):
            raise ValueError("Retained recipe file differs")
        paths.add(path)
    _validate_link_blobs(root / "recipes" / key, recipe["files"])
    parsed = recipe_sources((root / "recipes" / key / "APKBUILD").read_bytes())
    if parsed != {"version": recipe["version"], "sources": recipe["sources"]}:
        raise ValueError("Source lock differs from the retained executable-free recipe metadata")
    return paths


def _retained_tree(document: dict, proofs: dict, base: str, prefix: str, visited: list[str]) -> list[dict]:
    if document.get("truncated") is not False or len(visited) > 40 or document.get("sha") in visited:
        raise ValueError("Retained recipe tree is incomplete or cyclic")
    result = []
    for row in document["tree"]:
        name = relative_path(row.get("path"))
        if "/" in name:
            raise ValueError("Retained nonrecursive tree has unexpected nested paths")
        result.append({**row, "path": prefix + name})
        if row.get("type") == "tree":
            child = proofs[base + "subtree-" + row["sha"] + ".json"]
            if child.get("sha") != row["sha"]:
                raise ValueError("Retained recipe subtree differs")
            result.extend(_retained_tree(child, proofs, base, prefix + name + "/", [*visited, document.get("sha")]))
    return result


def _verify_inputs(lock: dict, root: Path) -> tuple[set[str], dict, dict]:
    safe_tree(root)
    if json.loads((root / "application-source-lock.json").read_text()) != lock:
        raise ValueError("Application source controls differ from the retained lock")
    if (lock.get("schema_version") != 1 or lock.get("kind") != KIND or lock.get("source_mirror") != MIRROR
            or set(lock.get("platforms", {})) != set(PLATFORMS)):
        raise ValueError("A distinct two-platform application source lock is required")
    allowed = {"application-source-lock.json", "application-source-verification.json", "README.txt"}
    inventories = {}
    for platform, identity in lock["platforms"].items():
        base = "inventories/" + platform.replace("/", "-") + "/"
        if (sha256(root / (base + "installed")) != identity["inventory_sha256"]
                or sha256(root / (base + "image.json")) != identity["inspection_sha256"]
                or sha256(root / (base + "capture.json")) != identity["capture_sha256"]):
            raise ValueError("Actual application image inventory binding differs")
        observed = _image_identity(json.loads((root / (base + "image.json")).read_text()), platform)
        if observed != {key: identity[key] for key in observed}:
            raise ValueError("Source coverage image identity differs from the observed inspection")
        capture = json.loads((root / (base + "capture.json")).read_text())
        expected_capture = {"schema_version": 1, "platform": platform, "passed": True, "cleanup_verified": True,
                            "input_capture_sha256": identity["input_capture_sha256"], "image_id": identity["image_id"],
                            "input_inventory_sha256": identity["inventory_sha256"],
                            "input_inspection_sha256": identity["input_inspection_sha256"],
                            "version": identity["version"], "source_revision": identity["source_revision"], "copied_without_execution": True}
        if capture != expected_capture:
            raise ValueError("Retained stopped-capture provenance differs")
        inventories[platform] = apk_inventory((root / (base + "installed")).read_bytes(), platform)
        allowed.update({base + "installed", base + "image.json", base + "capture.json"})
    if inventories != lock["packages"]:
        raise ValueError("Application package coverage differs from actual inventories")
    groups = source_groups(inventories)
    recipes = {(row["origin"], row["commit"]): row for row in lock["recipes"]}
    if len(recipes) != len(lock["recipes"]) or set(recipes) != set(groups):
        raise ValueError("Every and only installed copyleft source group must be covered")
    if len({(row["version"], row["source_revision"]) for row in lock["platforms"].values()}) != 1:
        raise ValueError("Both observed web images must belong to the same project release revision")
    for key, recipe in recipes.items():
        if {row["version"] for row in groups[key]} != {recipe["version"]}:
            raise ValueError("Installed APK source versions differ")
        allowed.update(_verify_recipe(recipe, root))
    return allowed, inventories, recipes


def verify(lock: dict, root: Path) -> dict:
    allowed, inventories, recipes = _verify_inputs(lock, root)
    source_count, source_bytes = 0, 0
    for recipe in recipes.values():
        for member in recipe["sources"]:
            path = _source_path(recipe, member)
            with (root / path).open("rb") as stream:
                observed = hashlib.file_digest(stream, "sha512").hexdigest()
            size = (root / path).stat().st_size
            if observed != member["sha512"] or not 0 < size <= MAX_SOURCE_BYTES:
                raise ValueError("Complete checksum-bound application source bytes are required")
            allowed.add(path)
            source_count += 1
            source_bytes += size
    actual = {str(path.relative_to(root)) for path in root.rglob("*") if path.is_file()}
    if actual != allowed or source_bytes > MAX_BUNDLE_BYTES or (root / "README.txt").read_text() != README:
        raise ValueError("Application source directory has unrelated or excessive payload")
    return {"schema_version": 1, "kind": KIND, "passed": True, "legal_clearance": False,
            "source_lock_sha256": sha256(root / "application-source-lock.json"),
            "platforms": lock["platforms"], "recipe_directories": len(recipes),
            "source_members": source_count, "source_bytes": source_bytes,
            "copyleft_binary_records": {platform: sum(row["requires_source"] for row in rows)
                                        for platform, rows in inventories.items()}}


def collect(source_lock: Path, output: Path, *, verify_only: bool = False) -> dict:
    safe_tree(output)
    output.mkdir(parents=True, exist_ok=True)
    receipt = output / "application-source-verification.json"
    atomic_json(receipt, {"schema_version": 1, "kind": KIND, "passed": False, "legal_clearance": False})
    if sha256(source_lock) != sha256(output / "application-source-lock.json"):
        raise ValueError("Application source lock differs from the retained control")
    lock = json.loads(source_lock.read_text())
    _verify_inputs(lock, output)
    if not verify_only:
        work = [(member, output / _source_path(recipe, member)) for recipe in lock["recipes"]
                for member in recipe["sources"] if member["kind"] == "remote"]
        total = 0
        for member, path in work:
            retrieve(member, path, max_bytes=MAX_BUNDLE_BYTES - total)
            total += path.stat().st_size
            if total > MAX_BUNDLE_BYTES:
                raise ValueError("Application source bundle exceeds the bounded size")
    (output / "README.txt").write_text(README)
    report = verify(lock, output)
    atomic_json(receipt, report)
    return report


def package(directory: Path, target: Path) -> None:
    if target.exists() or target.is_symlink():
        raise ValueError("Application source archive must not overwrite an existing artifact")
    lock = json.loads((directory / "application-source-lock.json").read_text())
    expected = verify(lock, directory)
    report = json.loads((directory / "application-source-verification.json").read_text())
    if report != expected:
        raise ValueError("A current complete application source verification receipt is required")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_STORED) as archive:
            for path in sorted(path for path in directory.rglob("*") if path.is_file()):
                info = zipfile.ZipInfo(str(path.relative_to(directory)), date_time=(1980, 1, 1, 0, 0, 0))
                info.external_attr = 0o100644 << 16
                with path.open("rb") as source, archive.open(info, "w") as destination:
                    shutil.copyfileobj(source, destination, 1024 * 1024)
        os.link(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def artifact_url(lock_sha256: str) -> str:
    if not isinstance(lock_sha256, str) or not HEX64.fullmatch(lock_sha256):
        raise ValueError("An exact application source lock digest is required")
    return ("https://github.com/PatrikSi/threatlens/releases/download/sources-web-alpine-"
            + lock_sha256[:12] + "/web-alpine-sources.zip")


def _unpack(archive: Path, output: Path) -> None:
    with zipfile.ZipFile(archive) as source:
        rows = source.infolist()
        if (not rows or len(rows) > 10_000 or len({row.filename for row in rows}) != len(rows)
                or sum(row.file_size for row in rows) > MAX_BUNDLE_BYTES + 128_000_000):
            raise ValueError("Application source archive members exceed their bounds or repeat")
        for row in rows:
            name = relative_path(row.filename)
            if (row.orig_filename != row.filename or row.is_dir() or row.compress_type != zipfile.ZIP_STORED or row.flag_bits & 1
                    or not stat.S_ISREG(row.external_attr >> 16) or row.file_size > MAX_SOURCE_BYTES):
                raise ValueError("Application archive members must be bounded ordinary stored files")
            destination = output / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            with source.open(row) as incoming, destination.open("xb") as outgoing:
                shutil.copyfileobj(incoming, outgoing, 1024 * 1024)
            if destination.stat().st_size != row.file_size:
                raise ValueError("Application source archive member size differs")


def verify_archive(archive: Path, *, lock: Path, artifact: dict) -> dict:
    """Verify anonymously downloaded source bytes after the caller's public-access check."""
    safe_tree(archive)
    safe_tree(lock)
    expected = sha256(lock)
    if (artifact.get("url") != artifact_url(expected) or artifact.get("source_manifest_sha256") != expected
            or not isinstance(artifact.get("sha256"), str) or not HEX64.fullmatch(artifact["sha256"])
            or type(artifact.get("bytes")) is not int or artifact["bytes"] != archive.stat().st_size
            or not 0 < artifact["bytes"] <= MAX_BUNDLE_BYTES + 128_000_000 or sha256(archive) != artifact["sha256"]):
        raise ValueError("Application source artifact identity differs from the frozen public record")
    with tempfile.TemporaryDirectory(prefix="threatlens-web-source-verification-") as temporary:
        output = Path(temporary)
        try:
            _unpack(archive, output)
        except (zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError) as error:
            raise ValueError("Application source ZIP structure or member integrity differs") from error
        if (output / "application-source-lock.json").read_bytes() != lock.read_bytes():
            raise ValueError("Published application source archive contains a different lock")
        result = verify(json.loads(lock.read_text()), output)
        if json.loads((output / "application-source-verification.json").read_text()) != result:
            raise ValueError("Published application source receipt is incomplete or stale")
    return {"schema_version": 1, "kind": KIND, "passed": True, "coverage_complete": True, "legal_clearance": False,
            "artifact": artifact, "coverage": result}


def write_web_controls(archive: Path, *, lock: Path, artifact: dict, output: Path) -> dict:
    """Prepare tiny shipped controls after local artifact verification; no public-access claim."""
    verify_archive(archive, lock=lock, artifact=artifact)
    safe_tree(output)
    for name, checksum in LICENSES.items():
        if sha256(output / "licenses" / name) != checksum:
            raise ValueError("The shipped full copyleft license mirror differs from its reviewed bytes")
    document = json.loads(lock.read_text())
    coverage = {"schema_version": 1, "kind": KIND, "source_manifest_sha256": sha256(lock),
                "legal_clearance": False, "platforms": {}, "separate_nginx_notices": []}
    rows, inventories, notice_paths = [], [], set()
    for platform, packages in document["packages"].items():
        covered = [row for row in packages if row["requires_source"]]
        coverage["platforms"][platform] = {"precursor_image": document["platforms"][platform], "packages": covered}
        inventories.append(platform + "\t" + document["platforms"][platform]["inventory_sha256"])
        for row in covered:
            rows.append("\t".join([platform, *(row[field] for field in ("package", "version", "origin", "commit", "license"))]))
        for row in packages:
            if (row["package"] == "nginx" or row["package"].startswith("nginx-module-")) and not row["requires_source"]:
                path = "frontend-os-package-legal/" + row["package"] + "/licenses/COPYRIGHT"
                notice_paths.add(path)
                coverage["separate_nginx_notices"].append({"platform": platform, **row, "retained_notice_path": path,
                                                          "aports_source_coverage_claimed": False})
    if not notice_paths:
        raise ValueError("Separate vendor nginx notice paths must be represented")
    atomic_json(output / "source-coverage.json", coverage)
    access = {"schema_version": 1, "kind": KIND, "artifact": artifact, "legal_clearance": False,
              "directions": "SOURCE-ACCESS.md", "coverage": "source-coverage.json",
              "full_license_texts": ["licenses/" + name for name in LICENSES]}
    atomic_json(output / "source-access.json", access)
    for filename, values in (("source-coverage.tsv", rows), ("source-inventories.tsv", inventories),
                             ("source-notice-paths.txt", notice_paths)):
        (output / filename).write_text("\n".join(sorted(values)) + "\n")
    controls = ["source-access.json", "source-coverage.json", "source-coverage.tsv", "source-inventories.tsv",
                "source-notice-paths.txt", "SOURCE-ACCESS.md", *access["full_license_texts"]]
    (output / "source-materials.sha256").write_text("".join(sha256(output / name) + "  " + name + "\n" for name in sorted(controls)))
    return access


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-inputs", type=Path)
    parser.add_argument("--source-lock", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--package", type=Path)
    options = parser.parse_args()
    try:
        if options.prepare_inputs:
            if options.verify_only or options.source_lock:
                raise ValueError("Preparation cannot be combined with verification or an existing lock")
            prepare(json.loads(options.prepare_inputs.read_text()), options.output)
        source_lock = options.source_lock or options.output / "application-source-lock.json"
        report = collect(source_lock, options.output, verify_only=options.verify_only)
        if options.package:
            package(options.output, options.package)
        print(json.dumps(report))
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        parser.exit(1, f"Application source collection failed: {type(error).__name__}; responses withheld\n")


if __name__ == "__main__":
    raise SystemExit(main())
