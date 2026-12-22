import { useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'

import { apiFetch } from '../api/client'
import { resolveApiErrorMessage } from '../api/errors'
import { captureSessionLease } from '../api/sessionLifecycle'
import { useAuth } from '../components/AuthContext'
import { formatDateTime } from '../utils/datetime'
import { managePasskey, PASSKEY_PATH, supportsPasskeys } from './passkeyBrowser'

type KeySummary = {
  id: string
  label: string
  rp_id: string
  created_at: string
  last_used_at: string | null
}
type Inventory = { keys: KeySummary[]; limit: number; mfa_required: boolean }
const fieldClass = 'mt-1 block w-full rounded border border-slate/30 bg-white px-3 py-2 dark:border-cyan-900/40 dark:bg-[#072019]'
const buttonClass = 'rounded border border-slate/30 px-3 py-1.5 text-sm font-semibold disabled:opacity-50'

export function AccountPasskeys({ userId }: { userId: string }) {
  const { markLoggedOut } = useAuth()
  const navigate = useNavigate()
  const [action, setAction] = useState<KeySummary | 'add' | null>(null)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')
  const [notice, setNotice] = useState('')
  const inventory = useQuery({
    queryKey: ['auth', 'security', 'passkeys', userId],
    queryFn: ({ signal }) => apiFetch<Inventory>(PASSKEY_PATH, { signal }),
    gcTime: 0,
    retry: false,
  })

  function select(next: typeof action) {
    setNotice('')
    setFailure('')
    setAction(next)
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || !action || !inventory.isSuccess) return
    const lease = captureSessionLease()
    setBusy(true)
    setFailure('')
    try {
      await managePasskey(event.currentTarget, action === 'add' ? null : action.id)
      lease.assertCurrent()
      if (action !== 'add') {
        markLoggedOut()
        navigate('/login', {
          replace: true, state: { authMessage: 'Passkey removed. Sign in again to continue.' },
        })
        return
      }
      setAction(null)
      setNotice('Passkey added.')
      void inventory.refetch()
    } catch (error) {
      if (lease.signal.aborted) return
      setFailure(error instanceof DOMException
        ? 'Passkey setup was cancelled or the device could not create a new passkey.'
        : resolveApiErrorMessage(error, 'Passkey change failed. Refresh the list before trying again.'))
    } finally {
      if (!lease.signal.aborted) setBusy(false)
    }
  }

  return (
    <section className="tl-surface space-y-3 rounded-xl p-3.5 text-sm">
      <h2 className="font-display text-lg">Passkeys</h2>
      <p>Use a device PIN, fingerprint or face unlock instead of typing a password at sign-in. Keep your local password for recovery. Authenticator codes still apply if enabled.</p>
      {inventory.isLoading && <p role="status">Loading passkeys…</p>}
      {inventory.isError && <p role="alert">Passkeys unavailable. <button type="button" className={buttonClass} onClick={() => void inventory.refetch()}>Retry</button></p>}
      {notice && <p role="status">{notice}</p>}
      {inventory.isSuccess && (
        <>
          <ul className="space-y-2">
            {inventory.data.keys.map((key) => (
              <li key={key.id} className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0 break-words">
                  <strong>{key.label}</strong> · {key.rp_id}
                  <p className="text-xs">Added {formatDateTime(key.created_at)} · {key.last_used_at ? 'Last used ' + formatDateTime(key.last_used_at) : 'Never used'}</p>
                </div>
                <button type="button" className={buttonClass} disabled={!!action} aria-label={'Remove passkey ' + key.label} onClick={() => select(key)}>Remove</button>
              </li>
            ))}
          </ul>
          {!action && (
            <RegisterButton atLimit={inventory.data.keys.length >= inventory.data.limit} start={() => select('add')} />
          )}
          {action && (
            <form className="space-y-2" onSubmit={(event) => void submit(event)}>
              <fieldset disabled={busy} className="space-y-2">
                <legend className="font-semibold">{action === 'add' ? 'Register this device' : 'Remove ' + action.label + '?'}</legend>
                {action === 'add' ? (
                  <label className="block">Passkey name
                    <input className={fieldClass} name="label" required maxLength={80} pattern=".*\S.*" autoComplete="off" placeholder="Personal laptop" />
                  </label>
                ) : <p>This signs you out on all browsers and revokes your API tokens. Remove the saved copy from your device separately.</p>}
                <label className="block">Current password for passkey changes
                  <input className={fieldClass} name="password" type="password" autoComplete="current-password" required maxLength={256} />
                </label>
                {inventory.data.mfa_required && (
                  <label className="block">Current authenticator code
                    <input className={fieldClass} name="code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" required />
                  </label>
                )}
                {failure && <p role="alert">{failure}</p>}
                <div className="flex flex-wrap gap-2">
                  <button type="submit" className={buttonClass}>{action === 'add' ? 'Continue with device' : 'Remove and sign out'}</button>
                  <button type="button" className={buttonClass} onClick={() => select(null)}>Cancel</button>
                </div>
              </fieldset>
              {busy && <p role="status">Verifying passkey change…</p>}
            </form>
          )}
        </>
      )}
    </section>
  )
}

function RegisterButton({ atLimit, start }: { atLimit: boolean; start: () => void }) {
  if (!supportsPasskeys()) return <p>Use a browser supporting WebAuthn JSON over HTTPS to register a passkey.</p>
  if (atLimit) return <p>Remove a passkey before adding another.</p>
  return <button type="button" className={buttonClass} onClick={start}>Add passkey</button>
}
