import { apiFetch } from '../api/client'
import { captureSessionLease } from '../api/sessionLifecycle'
import type { TokenResponse } from '../types/api'

export const PASSKEY_PATH = '/auth/security/passkeys'

export function supportsPasskeys() {
  return window.isSecureContext &&
    typeof PublicKeyCredential !== 'undefined' &&
    typeof PublicKeyCredential.parseCreationOptionsFromJSON === 'function' &&
    typeof PublicKeyCredential.parseRequestOptionsFromJSON === 'function' &&
    typeof PublicKeyCredential.prototype.toJSON === 'function' &&
    !!navigator.credentials
}

export async function signInWithPasskey() {
  const lease = captureSessionLease()
  const path = '/auth/passkeys/login'
  const options = await apiFetch<PublicKeyCredentialRequestOptionsJSON>(
    path + '/options', { method: 'POST' }, false,
  )
  lease.assertCurrent()
  const credential = await navigator.credentials.get({
    publicKey: PublicKeyCredential.parseRequestOptionsFromJSON(options),
    signal: lease.signal,
  })
  lease.assertCurrent()
  if (!(credential instanceof PublicKeyCredential)) throw new Error('No passkey selected.')
  return apiFetch<TokenResponse>(path, {
    method: 'POST', body: JSON.stringify(credential.toJSON()),
  }, false)
}

export async function managePasskey(form: HTMLFormElement, removeId: string | null) {
  const lease = captureSessionLease()
  const inputs = new FormData(form)
  const proof = JSON.stringify({
    current_password: inputs.get('password'),
    code: inputs.get('code') || undefined,
  })
  // Remove passwords and one-time codes from the form before waiting for a device.
  form.reset()
  if (removeId) {
    await apiFetch(PASSKEY_PATH + '/' + encodeURIComponent(removeId), { method: 'DELETE', body: proof })
    lease.assertCurrent()
    return
  }
  const options = await apiFetch<PublicKeyCredentialCreationOptionsJSON>(
    PASSKEY_PATH + '/enroll/options', { method: 'POST', body: proof },
  )
  lease.assertCurrent()
  const credential = await navigator.credentials.create({
    publicKey: PublicKeyCredential.parseCreationOptionsFromJSON(options),
    signal: lease.signal,
  })
  lease.assertCurrent()
  if (!(credential instanceof PublicKeyCredential)) throw new Error('No passkey created.')
  await apiFetch(PASSKEY_PATH + '/enroll', {
    method: 'POST', body: JSON.stringify({ label: inputs.get('label'), credential: credential.toJSON() }),
  })
  lease.assertCurrent()
}
