# Reproducible review environments

Use the tracked `backend/requirements-lock.txt` for runtime dependencies,
`requirements-dev.txt` for backend development, and `requirements-mcp-test.txt`
for the separate official MCP SDK environment. An untracked `uv.lock` is not a
release input. Preserve an existing environment until its replacement passes.

From the repository root, create a separate environment and inspect its pins:

```bash
THREATLENS_REVIEW_ENV=/absolute/path/to/a/new/review-environment
python3 -m venv "$THREATLENS_REVIEW_ENV"
"$THREATLENS_REVIEW_ENV/bin/python" -m pip install -r backend/requirements-dev.txt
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
