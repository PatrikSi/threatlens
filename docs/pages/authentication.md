# Personal authentication and base roles

## OIDC-provisioned accounts

A new SSO account starts with the provider's mapped or default base role.
With role synchronization off, administrators can already edit the base role
from the user directory. With synchronization on, the mapping normally applies
again at every sign-in.

After migration `0130_passkeys`, open **Settings → Users → Manage → Override
SSO base role**. Choose Viewer, Analyst or Administrator and confirm. Only
another administrator can change the source for an automatically provisioned
account with a linked identity. Existing sessions and API tokens are revoked.
The choice overrides provider **base role** changes, including later removal of
administrator claims. Review overrides regularly. Additional custom roles,
group synchronization, account approval and provider-managed credentials
remain independent. Local accounts linked to SSO cannot use the override.

**Release base role override** immediately changes the account to Viewer and
revokes its sessions and tokens. The next SSO sign-in applies the provider
mapping if synchronization is enabled. Otherwise the account stays Viewer.
Investigation ownership and final administrator checks still apply.

API clients send `PATCH /api/v1/users/{user_id}` with the latest
`expected_security_version`, an explicit `role` and `oidc_role_override` set
to true. To release, send false and `role` set to `viewer`. Refresh the
account after a conflict. The audit event records the administrator, target,
resulting role, override decision and revocation counts. Downgrade refuses
to discard manual overrides or passkey registrations.

## Passkey sign-in for local accounts

Passkeys are off by default. Local accounts with password sign-in enabled can
register up to ten discoverable passkeys. A passkey replaces the password
during sign-in. If the account uses an authenticator app, ThreatLens still
requests its code or a recovery code before issuing a session. SSO-provisioned
accounts continue to authenticate with the identity provider.

### Enable on a deployment

1. Apply the database migrations. Keep a working local password and recovery
   method available when testing or changing the deployment URL.
2. Set `PUBLIC_APP_URL` to the stable, externally visible HTTPS origin, for
   example `https://threatlens.example.org`. Use a DNS hostname with an
   optional port and no path. Set `AUTH_COOKIE_SECURE=true`,
   `AUTH_REQUIRE_CSRF=true` and `AUTH_PASSKEYS_ENABLED=true`. Restart the API
   with the same configuration on every replica. Invalid combinations prevent
   startup.
3. Serve the UI and API under that origin. Preserve the browser's Origin header
   and cookies at the reverse proxy. Restrict trusted proxy settings so the
   API can rate-limit by client IP. The configured hostname is the WebAuthn
   relying party ID. Credentials registered for a different hostname will
   need to be registered again.
4. Use the same Redis service on all API replicas. Registration and sign-in
   use a Secure, HttpOnly, SameSite=Strict, host-only challenge cookie and a
   two-minute, single-use Redis entry. Enrollment also binds the challenge to
   the current browser session. Redis errors stop verification. The API limits
   challenge starts and login submissions separately per IP per minute using
   `AUTH_LOGIN_IP_MAX_ATTEMPTS`. The usual account login throttle still applies.
5. Check the full enrollment, sign-in, MFA and removal flow in your target
   browsers. Enrollment and sign-in require a secure context, the WebAuthn
   JSON APIs and a device or credential manager supporting discoverable
   credentials with user verification. Browsers without these APIs keep the
   existing sign-in options.

### Register and recover

Open **Settings → Account → Passkeys → Add passkey**. Enter a recognizable
name, your current password and, if enabled, a fresh authenticator code.
Recovery codes cannot approve changes to passkeys. Follow the device prompt.
Sign out and select **Sign in with a passkey** to test it. If the operation
times out, start again in one tab. A second attempt in the same browser
replaces the first challenge cookie.

ThreatLens stores a public key, credential identifier, account association,
hostname, chosen label, signature counter, backup eligibility and timestamps.
The private key and biometric data remain with your authenticator or passkey
provider. The account page shows registration and last-use times. Audit logs
identify key additions and removals and record the first factor on local
sign-in or the MFA challenge.

Directory readers can search for `passkey` and see **Passkey registered** under
sign-in methods. The directory's `authentication_methods` includes `passkey`
when any registration is stored, even if the feature is disabled or the hostname
changed. The directory omits device labels and credential identifiers. The
authenticator app status remains separate.

For a lost device, sign in with your password or another passkey, then choose
**Remove** on the account page. Confirm with your password and any required
authenticator code. Removal revokes existing browser sessions and API tokens
and signs you out. Also remove the copy in the device or credential manager.
Changing the password, an administrator changing the email, disabling or
unapproving the account, or an administrative MFA reset removes all registered
passkeys. Disabling the feature hides it and blocks verification while keeping
existing registrations.

After database recovery, run the post-restore quarantine before reopening
sign-in. Quarantine removes restored passkey registrations. Use fresh Redis
state, review any restored SSO base-role overrides and register devices again.

### API flow

The public registration settings advertise `passkeys_enabled` when enabled.
The current user's `authentication.passkeys_enabled` indicates that their
browser session can manage keys. Use the following routes under `/api/v1/auth`
with same-origin cookies. Account changes also require the CSRF header.

| Operation | Method and path | Request |
| --- | --- | --- |
| List your passkeys | `GET /security/passkeys` | None |
| Begin enrollment | `POST /security/passkeys/enroll/options` | `current_password` and required `code` |
| Complete enrollment | `POST /security/passkeys/enroll` | `label` and `credential` from the browser |
| Start sign-in | `POST /passkeys/login/options` | None |
| Complete first factor | `POST /passkeys/login` | Browser assertion JSON |
| Remove a key | `DELETE /security/passkeys/{key_id}` | `current_password` and required `code` |

### Exercise the browser flow in isolation

With the backend test dependencies, Docker and `web/node_modules` installed,
run `python web/browser/server/run.py --passkeys --docker-browser` from the
repository root. Omit `--docker-browser` to use an installed Playwright
Chromium. The launcher creates disposable PostgreSQL, Redis and API instances,
a local HTTPS frontend and a one-hour localhost certificate. Playwright
accepts the test certificate only in this isolated suite.

The test enrolls a virtual authenticator, starts a new session, checks the
account ID and secure cookie, removes the passkey and verifies rejection of
the saved device copy. Physical devices, synced passkeys and the deployed
reverse proxy still need an operator check.
