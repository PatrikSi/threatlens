"""Verify locked Debian/PGDG source metadata without executing downloaded content."""
from __future__ import annotations

import gzip
import hashlib
import lzma
import re
import subprocess
import tempfile
from pathlib import Path, PurePosixPath

ORIGINS = {
    "debian-trixie": ("https://deb.debian.org/debian/", "trixie", "Sources.xz"),
    "debian-updates": ("https://deb.debian.org/debian/", "trixie-updates", "Sources.xz"),
    "debian-security": ("https://security.debian.org/debian-security/", "trixie-security", "Sources.xz"),
    "pgdg": ("https://apt.postgresql.org/pub/repos/apt/", "trixie-pgdg", "Sources.gz"),
}


def digest(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError("A regular source material file is required")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def records(lines):
    row, field = {}, None
    for raw in lines:
        line = raw.rstrip("\r\n")
        if not line:
            if row:
                yield row
            row, field = {}, None
        elif line.startswith((" ", "\t")):
            if field is None:
                raise ValueError("Orphan metadata continuation")
            row[field] += "\n" + line[1:]
        else:
            field, separator, value = line.partition(":")
            if not separator or field in row:
                raise ValueError("Invalid or duplicated metadata field")
            row[field] = value.strip()
    if row:
        yield row


def cleartext(data: str) -> str:
    if data.startswith("-----BEGIN PGP SIGNED MESSAGE-----\n"):
        body = data.split("\n\n", 1)[1].split("\n-----BEGIN PGP SIGNATURE-----", 1)[0]
        return "\n".join(line[2:] if line.startswith("- ") else line for line in body.splitlines())
    return data


def checksums(value: str) -> dict:
    result = {}
    for line in value.splitlines():
        if not line.strip():
            continue
        sha, size, name = line.split()
        if (not re.fullmatch(r"[a-f0-9]{64}", sha) or not size.isdecimal()
                or int(size) > 2_000_000_000 or name in result):
            raise ValueError("Invalid or duplicated source checksum")
        result[name] = {"sha256": sha, "size": int(size), "file": name}
    if not result:
        raise ValueError("Source checksums are required")
    return result


def source_files(source: dict) -> dict:
    directory = source["directory"]
    if (not isinstance(directory, str) or not re.fullmatch(r"pool/[a-zA-Z0-9/+._-]+", directory)
            or ".." in PurePosixPath(directory).parts):
        raise ValueError("Unsafe source directory")
    result = {}
    for row in source["files"]:
        name = row["file"]
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9+._~:-]*", name):
            raise ValueError("Unsafe source basename")
        parsed = checksums(f"{row['sha256']} {row['size']} {name}")
        if name in result or parsed[name]["size"] == 0:
            raise ValueError("Duplicated or empty source archive")
        result.update(parsed)
    if sum(name.endswith(".dsc") for name in result) != 1:
        raise ValueError("Exactly one source descriptor is required")
    return result


def verify_metadata(lock: dict, directory: Path) -> None:
    if lock.get("schema_version") != 1 or lock.get("kind") != "postgresql-apt-corresponding-source":
        raise ValueError("Unsupported source lock")
    if set(lock["indexes"]) != set(ORIGINS):
        raise ValueError("All locked source origins are required")
    for origin, expected in ORIGINS.items():
        index = lock["indexes"][origin]
        if (index["base_url"], index["suite"], index["index"]) != expected:
            raise ValueError("Source origin differs from the approved official repository")
        key = "postgres.gpg" if origin == "pgdg" else "debian-archive-keyring.gpg"
        if index["keyring"] != key or digest(directory / key) != index["keyring_sha256"]:
            raise ValueError("Source signing keyring differs from the pinned base export")
        release = directory / origin / "InRelease"
        compressed = directory / origin / index["index"]
        if digest(release) != index["inrelease_sha256"] or digest(compressed) != index["index_sha256"]:
            raise ValueError("Source repository snapshot changed")
        with tempfile.TemporaryDirectory(prefix="threatlens-source-gpg-") as temporary:
            result = subprocess.run(["gpgv", "--homedir", temporary, "--keyring", str((directory / key).resolve()),
                                     str(release.resolve())], capture_output=True, timeout=30, check=False)
        if result.returncode:
            raise ValueError("Source repository signature verification failed")
        signed = list(records(cleartext(release.read_text()).splitlines()))
        if len(signed) != 1 or signed[0].get("Codename") != index["suite"]:
            raise ValueError("Signed repository suite differs")
        hashes = checksums(signed[0]["SHA256"])
        target = hashes["main/source/" + index["index"]]
        if target["sha256"] != index["index_sha256"] or target["size"] != compressed.stat().st_size:
            raise ValueError("Source index is not bound to the signed release")
        selected = {(row["source"], row["version"]): row for row in lock["sources"] if row["origin"] == origin}
        found = set()
        opener = gzip.open if index["index"].endswith(".gz") else lzma.open
        with opener(compressed, "rt") as stream:
            for row in records(stream):
                pair = row.get("Package"), row.get("Version")
                if pair in selected:
                    entry = selected[pair]
                    if (pair in found or row["Directory"] != entry["directory"]
                            or checksums(row["Checksums-Sha256"]) != source_files(entry)):
                        raise ValueError("Locked source does not match the authenticated index")
                    found.add(pair)
        if found != set(selected):
            raise ValueError("Exact source version is absent from the authenticated index")
