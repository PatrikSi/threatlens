import { test, expect } from './fixtures'

const rpId = 'login.example.test'
const appOrigin = 'https://' + rpId
test.use({ appOrigin, baseURL: appOrigin })

test('registers, signs in with and removes a discoverable device credential', async ({ browserName, page, api }) => {
  test.skip(browserName !== 'chromium', 'Virtual WebAuthn authenticator requires Chromium CDP.')
  await page.routeWebSocket('**/*', (socket) => socket.close())
  const session = await page.context().newCDPSession(page)
  await session.send('WebAuthn.enable')
  await session.send('WebAuthn.addVirtualAuthenticator', {
    options: {
      protocol: 'ctap2', transport: 'internal', hasResidentKey: true,
      hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true,
    },
  })
  const challenge = Buffer.alloc(32, 7).toString('base64url')
  const userHandle = Buffer.alloc(16, 8).toString('base64url')
  const proof = { current_password: 'synthetic account secret' }
  const key = { id: 'key-1', label: 'Work phone', rp_id: rpId, created_at: '2026-10-10T00:00:00Z', last_used_at: null }
  let registeredId = ''
  let verified = false
  let removed = false
  Object.assign(api.identity, {
    authentication: { credential_kind: 'opaque_session', session_auth_method: 'local', passkeys_enabled: true },
  })
  await page.route('**/api/v1/auth/registration-settings', (route) => route.fulfill({ json: { passkeys_enabled: true } }))
  await page.route('**/api/v1/auth/oidc/account', (route) => route.fulfill({ json: { available: false, linked: false, password_login_enabled: true } }))
  await page.route('**/api/v1/auth/security/mfa', (route) => route.fulfill({ json: { enabled: false, local_mfa_available: true } }))
  await page.route('**/api/v1/auth/security/sessions', (route) => route.fulfill({ json: { sessions: [], active_count: 0 } }))
  const keys = '**/api/v1/auth/security/passkeys'
  await page.route(keys, (route) => route.fulfill({ json: { keys: registeredId ? [key] : [], limit: 10, mfa_required: false } }))
  await page.route(keys + '/enroll/options', (route) => {
    expect(route.request().postDataJSON()).toEqual(proof)
    return route.fulfill({ json: {
      rp: { id: rpId, name: 'Test' }, challenge, user: { id: userHandle, name: 'test', displayName: 'Test' },
      pubKeyCredParams: [{ alg: -7, type: 'public-key' }],
      authenticatorSelection: { residentKey: 'required', userVerification: 'required' },
    } })
  })
  await page.route(keys + '/enroll', (route) => {
    const payload = route.request().postDataJSON()
    expect(payload.label).toBe(key.label)
    expect(payload.credential.response.attestationObject).toBeTruthy()
    expect(payload.current_password).toBeUndefined()
    registeredId = payload.credential.id
    return route.fulfill({ json: key })
  })
  await page.route('**/api/v1/auth/passkeys/login/options', (route) =>
    route.fulfill({ json: { rpId, challenge: Buffer.alloc(32, 10).toString('base64url'), userVerification: 'required' } }),
  )
  await page.route('**/api/v1/auth/passkeys/login', (route) => {
    const payload = route.request().postDataJSON()
    expect(payload.id).toBe(registeredId)
    expect(payload.response.userHandle).toBe(userHandle)
    expect(payload.response.signature).toBeTruthy()
    verified = true
    api.sessionStatus = 200
    return route.fulfill({ json: { token_type: 'session_cookie' } })
  })
  await page.route(keys + '/' + key.id, (route) => {
    expect(route.request().method()).toBe('DELETE')
    expect(route.request().postDataJSON()).toEqual(proof)
    removed = true
    api.sessionStatus = 401
    return route.fulfill({ status: 204 })
  })

  await page.goto('/settings/account')
  await page.getByRole('button', { name: 'Add passkey' }).click()
  await page.getByLabel('Passkey name').fill(key.label)
  await page.getByLabel('Current password for passkey changes').fill(proof.current_password)
  await page.getByRole('button', { name: 'Continue with device' }).click()
  await expect(page.getByRole('button', { name: 'Remove passkey Work phone' })).toBeVisible()
  expect(registeredId).toBeTruthy()

  api.sessionStatus = 401
  await page.goto('/login')
  await page.getByRole('button', { name: 'Sign in with a passkey' }).click()
  await expect.poll(() => verified).toBeTruthy()
  await expect(page).toHaveURL(appOrigin + '/')
  await page.goto('/settings/account')
  await page.getByRole('button', { name: 'Remove passkey Work phone' }).click()
  await page.getByLabel('Current password for passkey changes').fill(proof.current_password)
  await page.getByRole('button', { name: 'Remove and sign out' }).click()
  await expect(page).toHaveURL(appOrigin + '/login')
  expect(removed).toBeTruthy()
})

test.describe('insecure origin', () => {
  const insecure = 'http://' + rpId
  test.use({ appOrigin: insecure, baseURL: insecure })
  test('keeps password sign-in available and hides the device action', async ({ page, api }) => {
    api.sessionStatus = 401
    await page.routeWebSocket('**/*', (socket) => socket.close())
    await page.route('**/api/v1/auth/registration-settings', (route) =>
      route.fulfill({ json: { passkeys_enabled: true, allow_self_registration: false } }),
    )
    await page.goto('/login')
    await expect(page.getByText('Self-registration is disabled by configuration.')).toBeVisible()
    await expect(page.getByLabel('Password')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Sign in with a passkey' })).toHaveCount(0)
  })
})
