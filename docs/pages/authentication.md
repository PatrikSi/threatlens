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
