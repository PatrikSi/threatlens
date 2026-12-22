# Reproducible review environments

Use the tracked `backend/requirements-lock.txt` for runtime dependencies,
`requirements-dev.txt` for backend development, and `requirements-mcp-test.txt`
for the separate official MCP SDK environment. An untracked `uv.lock` is not a
release input. Preserve an existing environment until its replacement passes.

Psycopg 3.3.10 uses its source-built C extension linked to maintained system
`libpq`. Native installs require a C compiler, C library/Python headers matching
the interpreter, PostgreSQL client development headers and `pg_config`. Typical
Debian/Ubuntu package names are `gcc`, `libc6-dev`, `python3-dev` and `libpq-dev`.
The Docker build supplies its own isolated tools; it does not require installing
them on the Docker host. Prefer a fresh virtual environment when moving from
`psycopg-binary`, so the obsolete native bundle is not left installed alongside
the source-built driver.

From the repository root, create a separate environment and inspect its pins:

```bash
THREATLENS_REVIEW_ENV=/absolute/path/to/a/new/review-environment
python3 -m venv "$THREATLENS_REVIEW_ENV"
"$THREATLENS_REVIEW_ENV/bin/python" -m pip install --upgrade "$(sed -n '/^pip==/p' backend/requirements-dev.txt)"
"$THREATLENS_REVIEW_ENV/bin/python" -m pip install \
  --build-constraint backend/requirements-build.txt -r backend/requirements-dev.txt
"$THREATLENS_REVIEW_ENV/bin/python" backend/scripts/check_dependency_environment.py \
  --profile development --output /tmp/threatlens-environment.json
"$THREATLENS_REVIEW_ENV/bin/python" -m pip check
```

The diagnostic exits 0 when all required versions match, 1 for missing/mismatched
packages, and 2 for invalid requirement inputs. It follows local exact-pin
includes, evaluates environment markers, and rejects conflicting or nonexact
pins. `--profile runtime` checks only the runtime lock; `--profile sdk` checks
the isolated SDK manifest. It never installs or removes packages. Pin agreement
does not check extra packages, advisory status or interpreter security support;
retain separate environment/runtime audits and interpreter metadata.

Run the normal backend tests from `backend/` with this interpreter. Tests create
owned disposable PostgreSQL/Redis fixtures unless explicit test URLs are supplied;
do not point them at an existing application database. Keep SDK interoperability
tests separate so installing an SDK cannot silently supply an undeclared runtime
dependency. Record requirement hashes, interpreter/tool versions and audit/test
outcomes with review evidence.

Dependabot groups compatible minor/patch changes. Major upgrades remain separate
proposals so resolver conflicts are reviewed individually. Install with normal
dependency/peer resolution; reconcile incompatible requirements before testing.


## Boundary typing and SDK qualification

Run `python -m mypy` from `backend/` with the pinned development environment.
The strict file list in `pyproject.toml` covers 27 modules including identity,
passkeys, OIDC provenance, secret storage, AI authorization, provider responses,
retry identity, worker scheduling, connector origins, redaction, classification,
MCP read contracts, the audit verifier and runtime diagnostics.
Mypy follows imports for type information with `follow_imports = "silent"`.
Errors in modules outside the explicit scope are still outside this gate.
Runtime schema, authorization and cursor-integrity tests remain required.

The SDK tests read their expected version from `requirements-mcp-test.txt`.
A missing SDK remains optional in the ordinary backend environment; the dedicated
interoperability job explicitly imports it first and an installed wrong version
fails qualification. Retain the protocol and authenticated HTTP results separately.


## Complete test selection and CI feedback

Ordinary `python -m pytest` still executes the complete suite in its existing
order. CI uses three isolated jobs: unit tests, then two service lanes assigned
by a stable hash of each test module path. Every case in a module stays together;
non-unit tests outside the current integration/capacity directories are included
automatically. Each job owns its PostgreSQL/Redis fixtures. Do not supply shared
application test URLs to concurrent jobs.

To reproduce a lane from `backend/`:

```bash
python -m pytest -p scripts.test_partition --partition=services-a \
  --partition-manifest=/private/evidence/services-a.json \
  --junitxml=/private/evidence/services-a.xml --durations=25 \
  --cov=app --cov-branch --cov-fail-under=0
```

Retain separate coverage data for every job. The aggregate job first requires
every lane to pass, then proves identical full collections, matching workflow
revision, no overlap and an exact selection union using
`scripts/check_test_partitions.py`. It combines exactly the three coverage data
files and enforces the unchanged 79% overall floor and all critical-module
floors. Per-lane zero coverage thresholds cannot satisfy the aggregate gate.
Use stable explicit pytest IDs when parameters contain random fixture values;
collection differences must fail rather than be normalized away. Module-level
collection skips may appear in multiple lane XML reports; do not sum them into a
unique-suite skip count. The legacy `services` union remains available locally
for comparing older two-lane evidence.

The December 20 clean local category run recorded 3,496 unit passes in 670.22s
and 1,773 service passes in 1,900.98s, with all combined coverage floors passing
(87.24% overall). That 31m40s service run motivated splitting its CI work, whose
existing per-step limit remains 25 minutes. These are local category timings,
not hosted three-lane speed measurements. The final collection includes seven
subsequent comparator cases: 5,280 selected nodes, split 3,505/907/868, proven
by fresh identical collection manifests. A complete unpartitioned run remains
required for release qualification and cross-module order regressions.
