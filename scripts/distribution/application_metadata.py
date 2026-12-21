"""Read exact Alpine source metadata without evaluating imported shell recipes."""
from __future__ import annotations

import hashlib
import re
import shlex
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

PLATFORMS = {"linux/amd64": "x86_64", "linux/arm64": "aarch64"}
COPYLEFT = re.compile(r"(?:^|[^A-Za-z])(?:AGPL|GPL|LGPL|MPL)-")
HEX40 = re.compile(r"[0-9a-f]{40}")
HEX64 = re.compile(r"[0-9a-f]{64}")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9+_.-]*")
SOURCE_HOSTS = frozenset({
    "distfiles.alpinelinux.org", "gitlab.alpinelinux.org", "busybox.net",
    "download.savannah.gnu.org", "gcc.gnu.org", "ftp.gnu.org", "github.com",
    "codeload.github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
    "dev.gentoo.org", "musl.libc.org", "salsa.debian.org",
})


def sha256(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError("A regular application source material is required")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def relative_path(value: str) -> str:
    if (not isinstance(value, str) or not value or len(value) > 4096 or "\\" in value or "\x00" in value
            or value.startswith("/") or any(part in ("", ".", "..") for part in value.split("/"))
            or any(not re.fullmatch(r"[A-Za-z0-9_.+@-]+", part) for part in value.split("/"))
            or str(PurePosixPath(value)) != value):
        raise ValueError("Unsafe application source path")
    return value


def source_url(value: str) -> str:
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname not in SOURCE_HOSTS
            or parsed.username or parsed.password or parsed.port not in (None, 443)
            or parsed.fragment or not parsed.path or any(ord(char) < 33 for char in value)):
        raise ValueError("Application source URL is outside the approved HTTPS origins")
    return value


def apk_inventory(data: bytes, platform: str) -> list[dict]:
    """Keep package identity/license fields; file-list metadata legitimately repeats."""
    if platform not in PLATFORMS:
        raise ValueError("Both supported application platforms require explicit identities")
    selected = {"P": "package", "V": "version", "A": "architecture", "L": "license",
                "o": "origin", "c": "commit", "U": "homepage"}
    result, names = [], set()
    for block in data.decode("utf-8").split("\n\n"):
        row = {}
        for line in block.splitlines():
            key, separator, value = line.partition(":")
            if separator and key in selected:
                if selected[key] in row:
                    raise ValueError("Duplicate APK package identity field")
                if any(ord(char) < 32 for char in value):
                    raise ValueError("APK identity fields must not contain control characters")
                row[selected[key]] = value
        if not row:
            continue
        if (not {"package", "version", "architecture", "license", "origin"} <= row.keys()
                or not NAME.fullmatch(row["package"]) or not NAME.fullmatch(row["origin"])
                or row["package"] in names or not row["version"] or not row["license"]
                or row["architecture"] not in (PLATFORMS[platform], "noarch")):
            raise ValueError("APK package identity or platform is incomplete")
        row["requires_source"] = bool(COPYLEFT.search(row["license"]))
        if row["requires_source"] and not HEX40.fullmatch(row.get("commit", "")):
            raise ValueError("Copyleft APK package has no exact aports commit")
        names.add(row["package"])
        result.append(row)
    if not result:
        raise ValueError("An actual nonempty APK inventory is required")
    return sorted(result, key=lambda row: row["package"])


def source_groups(inventories: dict[str, list[dict]]) -> dict[tuple[str, str], list[dict]]:
    if set(inventories) != set(PLATFORMS):
        raise ValueError("Actual inventories from both application platforms are required")
    groups = {}
    for platform, rows in inventories.items():
        for row in rows:
            if row["requires_source"]:
                key = row["origin"], row["commit"]
                groups.setdefault(key, []).append({"platform": platform, **row})
    if not groups:
        raise ValueError("Copyleft source scope must not be empty")
    return groups


def _unconditional_position(text: str, position: int) -> bool:
    depth = 0
    for line in text[:position].splitlines():
        value = line.strip()
        if re.match(r"[A-Za-z_][A-Za-z0-9_]*\(\)\s*\{", value):
            return False  # Source declarations after function bodies need a real shell AST, not guesses.
        if re.match(r"(?:if|case|for|while|until)\s", value):
            depth += 1
        if value in ("fi", "esac", "done", "}"):
            depth -= 1
        if depth < 0:
            return False
    return depth == 0


def _assignment(text: str, name: str) -> str:
    """Accept one literal top-level assignment and reject ambiguous mutation."""
    pattern = re.compile(r"^" + re.escape(name) + r"=(.*)$", re.MULTILINE)
    matches = list(pattern.finditer(text))
    mutations = re.findall(r"(?m)^[^#\n]*?(?<![A-Za-z0-9_$])" + re.escape(name) + r"\+?=", text)
    if (len(matches) != 1 or len(mutations) != 1
            or (name != "sha512sums" and not _unconditional_position(text, matches[0].start()))):
        raise ValueError("Source metadata has an ambiguous or dynamic variable assignment")
    lines = text[matches[0].start():].splitlines()
    expression = lines[0].split("=", 1)[1]
    for index, following in enumerate([None, *lines[1:]]):
        if following is not None:
            expression += "\n" + following
        if len(expression) > 64_000 or index > 4096:
            raise ValueError("Source metadata assignment exceeds its bounded size")
        if "'" in expression and "$" in expression:
            raise ValueError("Mixed or single-quoted variable expansion is unsupported")
        try:
            values = shlex.split(expression, comments=True, posix=True)
        except ValueError:
            continue
        if len(values) > 1:
            raise ValueError("Only literal shell assignment values are supported")
        if name == "sha512sums" and any(line.strip() and not line.lstrip().startswith("#") for line in lines[index + 1:]):
            raise ValueError("Checksum metadata must be a final unconditional literal declaration")
        return values[0] if values else ""
    raise ValueError("Unterminated source metadata assignment")


def _bounded_sub(pattern: str, replace, value: str) -> str:
    parts, position, size = [], 0, 0
    for match in re.finditer(pattern, value):
        literal, replacement = value[position:match.start()], replace(match)
        size += len(literal) + len(replacement)
        if size > 64_000:
            raise ValueError("Expanded source metadata exceeds its bounded size")
        parts.extend((literal, replacement))
        position = match.end()
    parts.append(value[position:])
    if size + len(parts[-1]) > 64_000:
        raise ValueError("Expanded source metadata exceeds its bounded size")
    return "".join(parts)


def _expand(text: str, name: str, stack: tuple[str, ...] = (), budget: list[int] | None = None) -> str:
    budget = [0] if budget is None else budget
    budget[0] += 1
    if budget[0] > 256:
        raise ValueError("Source metadata variable expansion exceeds its bounded work")
    if name in stack or len(stack) > 16:
        raise ValueError("Cyclic source metadata expansion")
    value = _assignment(text, name)
    if "`" in value or "$(" in value or "\\" in value:
        raise ValueError("Executable or escaped recipe expansion is unsupported")

    def replace(match):
        variable, pattern = match.group(1), match.group(2)
        expanded = _expand(text, variable, (*stack, name), budget)
        if pattern is not None:
            # The installed GCC recipe uses this one pure string operation.
            if pattern != "_git*":
                raise ValueError("Unsupported source metadata parameter operation")
            return expanded.split("_git", 1)[0]
        return expanded

    value = _bounded_sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?:%%([^}]+))?\}", replace, value)
    value = _bounded_sub(r"\$([A-Za-z_][A-Za-z0-9_]*)", lambda match: _expand(text, match.group(1), (*stack, name), budget), value)
    if "$" in value or any(char in value for char in (";", "|", "&", "<", ">")):
        raise ValueError("Unsupported dynamic source metadata expression")
    return value


def recipe_sources(data: bytes) -> dict:
    """Expand only checksum-bound source declarations, never recipe instructions."""
    if not 0 < len(data) <= 256_000:
        raise ValueError("APKBUILD source declarations exceed the bounded recipe size")
    text = data.decode("utf-8")
    sources = _expand(text, "source").split()
    sums = _expand(text, "sha512sums").splitlines()
    checksums = {}
    for line in sums:
        if not line.strip():
            continue
        fields = line.split()
        if (len(fields) != 2 or not re.fullmatch(r"[a-f0-9]{128}", fields[0])
                or relative_path(fields[1]) in checksums):
            raise ValueError("Every recipe source requires a unique SHA512 checksum")
        checksums[fields[1]] = fields[0]
    members = {}
    for source in sources:
        alias, separator, target = source.partition("::")
        target = target if separator else alias
        remote = "://" in target
        name = alias if separator else PurePosixPath(urlsplit(target).path).name if remote else target
        relative_path(name)
        if name in members or name not in checksums:
            raise ValueError("Recipe source names and checksum members differ")
        if remote:
            source_url(target)
        elif separator:
            raise ValueError("Local source aliases are unsupported")
        members[name] = {"name": name, "sha512": checksums[name], "kind": "remote" if remote else "recipe",
                         "url": target if remote else None}
    if not members or set(members) != set(checksums):
        raise ValueError("Every checksum member and source declaration must be retained")
    return {"version": _expand(text, "pkgver") + "-r" + _expand(text, "pkgrel"),
            "sources": [members[name] for name in sorted(members)]}


def git_blob(data: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\x00" + data).hexdigest()


def verify_git_tree(document: dict, *, commit_projection: bool = False) -> str:
    """Verify ordinary Git object serialization for retained directory-chain interoperability."""
    if (document.get("truncated") is not False or not isinstance(document.get("tree"), list)
            or not HEX40.fullmatch(document.get("sha", ""))):
        raise ValueError("A complete typed Git tree is required")
    entries, seen = [], set()
    for row in document["tree"]:
        name = relative_path(row.get("path"))
        mode = row.get("mode")
        if ("/" in name or name in seen or not HEX40.fullmatch(row.get("sha", ""))
                or mode not in ("040000", "100644", "100755", "120000")
                or row.get("type") != ("tree" if mode == "040000" else "blob")):
            raise ValueError("Git tree entries must be complete, ordinary and unambiguous")
        seen.add(name)
        entries.append((name.encode() + (b"/" if mode == "040000" else b""),
                        mode.lstrip("0").encode() + b" " + name.encode() + b"\x00" + bytes.fromhex(row["sha"])))
    payload = b"".join(row[1] for row in sorted(entries))
    observed = hashlib.sha1(b"tree " + str(len(payload)).encode() + b"\x00" + payload).hexdigest()
    # GitHub's tree endpoint echoes a requested commit identity for a commit projection.
    # It is a distinct typed lookup, never a claim that the commit is itself a tree object.
    if not commit_projection and observed != document["sha"]:
        raise ValueError("Retained Git directory content differs from its object identity")
    return observed


def tree_entries(document: dict) -> list[dict]:
    if document.get("truncated") is not False or not isinstance(document.get("tree"), list):
        raise ValueError("A complete official Git tree is required")
    paths, result = set(), []
    for entry in document["tree"]:
        path = relative_path(entry.get("path"))
        if path in paths or not HEX40.fullmatch(entry.get("sha", "")):
            raise ValueError("Duplicate or malformed recipe tree entry")
        paths.add(path)
        if entry.get("type") == "tree" and entry.get("mode") == "040000":
            continue
        if entry.get("type") != "blob" or entry.get("mode") not in ("100644", "100755", "120000"):
            raise ValueError("Recipe directory contains an unsupported Git object")
        if path == "APKBUILD" and entry["mode"] == "120000":
            raise ValueError("APKBUILD must be an ordinary retained recipe")
        if not isinstance(entry.get("size"), int) or not 0 <= entry["size"] <= 2_000_000:
            raise ValueError("Recipe file exceeds the bounded size")
        result.append({"path": path, "git_blob_sha1": entry["sha"], "size": entry["size"], "mode": entry["mode"]})
    if not result or len(result) > 1000 or "APKBUILD" not in {row["path"] for row in result}:
        raise ValueError("A complete bounded recipe directory with APKBUILD is required")
    return sorted(result, key=lambda row: row["path"])
