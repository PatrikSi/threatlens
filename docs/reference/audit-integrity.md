# Audit integrity and independent verification

Migration 0131 fingerprints the existing audit log as a baseline. Each subsequent
insert, update or delete records the audit ID, database observation time,
operation and SHA-256 digests of the before and after rows in a separate schema.
Descriptions, identities, IP addresses, metadata and secrets are never copied
into the ledger. Runtime roles retain their existing rights on public tables
and cannot edit the ledger. The migration owner owns the trigger and ledger.
Keep the application and migration roles separate.

The trigger rejects changes to event identity, outcome, attribution snapshots,
time, resource and ordinary metadata. Live account references can become null.
Only AI egress warning events allow provider I/O receipt updates. A sent
receipt cannot return to pending. Retention progress can evolve. Changes and
deletions remain visible as digest transitions. Verify deletion counts against
the maintenance schedule and audit retention runs. The ledger records deletion
but cannot recover deleted data or decide whether a deletion was authorized.

## Protect the evidence

Run the verifier from an independent administrator host with the backend
runtime installed, a trusted TLS connection in `DATABASE_URL` using the
migration owner, and an independent 32-byte random key stored in a private file.
Use the same database and stable deployment name for each chain. Restrict
owner access to maintenance and verification, keep the key outside the database
and application, and retain every successful output in immutable off-host
storage. Pin the latest accepted checkpoint there to detect rollback.

```bash
umask 077
python backend/scripts/verify_audit_history.py --deployment site-a \
  --key /etc/threatlens-auditor/key --initialize --output first.json
python backend/scripts/verify_audit_history.py --deployment site-a \
  --key /etc/threatlens-auditor/key --previous first.json --output next.json
```

Initialize once after migration and comparison with independently retained
records. Schedule the second command with the last trusted receipt and a new
filename. Only advance the trusted pointer after a zero exit and durable upload.
Exit 1 signals an integrity or key failure. Exit 2 means verification could not
finish. Preserve the receipts and database, investigate before any reset and
alert on missing checks. After an intentional rollback, reconcile the restored
prefix with archived receipts and document any lost interval before opening
a separate chain. Never erase the previous history to clear an alert.

The verifier uses a short share lock with a two-second lock timeout to establish
a committed high-water mark, then reads a repeatable snapshot. It compares all
event transitions, current rows and trigger state and streams the ordered ledger
in batches. Each HMAC-SHA-256 seal covers the deployment, position, digest,
verification time, change counts and previous authenticator. The scan is linear
in retained history. Schedule outside write peaks and monitor ledger disk use.
History grows with mutations even after payload expiration. Reserve room for
the initial backfill and index. Before downgrading, archive and verify the
ledger separately. Downgrade drops the additional ledger and trigger.

This implements tamper evidence in line with [OWASP logging protection
guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html#protection)
and the audit protection objective in [NIST SP 800-53 Rev. 5](https://csrc.nist.gov/pubs/sp/800/53/r5/upd1/final).
A privileged operator can rewrite unsealed history. An attacker controlling
the database, external key and evidence store can also forge history.
No certification, tamper-proof storage or automatic off-host retention is implied.
