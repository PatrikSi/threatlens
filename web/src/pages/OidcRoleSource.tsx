import { useState } from 'react'

import { ConfirmDialog } from '../components/ConfirmDialog'
import type { AdminUser, UserUpdateRequest } from '../types/api'
import { formatSettingsRoleLabel } from '../workspace/modulePresentation'

export function OidcRoleSource({
  user, canManage, actingUser, disabled, onSave,
}: {
  user: AdminUser
  canManage: boolean
  actingUser: { id: string } | null
  disabled: boolean
  onSave: (body: UserUpdateRequest) => void
}) {
  const [open, setOpen] = useState(false)
  const [role, setRole] = useState<AdminUser['role']>('viewer')
  const releasing = user.oidc_role_override === true
  if (user.provisioning_source !== 'oidc' || !user.identity_linked) return null
  const allowed = canManage && !!actingUser && actingUser.id !== user.id && user.security_version !== undefined
  const synchronized = user.role_managed_by === 'oidc'
  return (
    <div className="mt-3 space-y-2 rounded border border-slate/20 p-3 text-sm dark:border-cyan-900/40">
      <p className="font-semibold">
        {releasing ? 'Local base role override' : synchronized ? 'Provider base role policy' : 'Locally managed base role'}
      </p>
      <p className="text-xs">
        {releasing
          ? 'The base role above is kept at each SSO sign-in. Release the override to restore provider policy.'
          : synchronized
            ? 'Override the base role for this account to keep your choice across SSO sign-ins.'
            : 'Your edits already persist while synchronization is off. Set an override to keep your choice if synchronization starts later.'}
        {' '}SSO credentials, mapped custom roles and group memberships stay under provider control.
      </p>
      {allowed && (
        <button type="button" className="rounded border border-slate/30 px-3 py-1.5 font-semibold"
          disabled={disabled}
          onClick={() => { setRole('viewer'); setOpen(true) }}
        >
          {releasing ? 'Release base role override' : 'Override SSO base role'}
        </button>
      )}
      <ConfirmDialog
        open={open && allowed}
        title={releasing ? 'Release local base role?' : 'Assign a local base role?'}
        description={user.email}
        confirmLabel={releasing ? 'Release override' : 'Assign base role'}
        confirmTone={role === 'admin' || user.role === 'admin' ? 'danger' : 'primary'}
        onCancel={() => setOpen(false)}
        confirmDisabled={disabled || !allowed}
        onConfirm={() => {
          if (!allowed || disabled) return
          setOpen(false)
          onSave({
            expected_security_version: user.security_version,
            oidc_role_override: !releasing,
            role: releasing ? 'viewer' : role,
          })
        }}
      >
        <div className="space-y-3 text-sm">
          {releasing ? (
            <p>The base role becomes Viewer immediately. At the next sign-in, the provider determines the base role if role synchronization is enabled. Otherwise Viewer stays in effect.</p>
          ) : (
            <label className="block">
              Local base role
              <select aria-label="Local base role" className="mt-1 block w-full rounded border border-slate/30 p-2 dark:bg-[#072019]"
                value={role} onChange={(event) => setRole(event.target.value as AdminUser['role'])}>
                {(['viewer', 'analyst', 'admin'] as const).map((value) => (
                  <option key={value} value={value}>{formatSettingsRoleLabel(value)}</option>
                ))}
              </select>
            </label>
          )}
          {role === 'admin' && <p role="alert">This grants administrator access even if the provider later removes its administrator mapping.</p>}
          <p>Current browser sessions and API tokens will be revoked. SSO sign-in and additional group and role mappings remain unchanged.</p>
        </div>
      </ConfirmDialog>
    </div>
  )
}
