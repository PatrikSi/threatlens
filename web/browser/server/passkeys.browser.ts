import { test, expect, signIn } from './fixtures'

test('real WebAuthn enrollment, sign-in and recovery use the correct owner', async ({ context, page, identity }) => {
  const session = await context.newCDPSession(page)
  await session.send('WebAuthn.enable')
  await session.send('WebAuthn.addVirtualAuthenticator', {
    options: {
      protocol: 'ctap2', transport: 'internal', hasResidentKey: true,
      hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true,
    },
  })
  await signIn(page, identity)
  await page.goto('/settings/account')
  await page.getByRole('button', { name: 'Add passkey' }).click()
  await page.getByLabel('Passkey name').fill('Virtual phone')
  await page.getByLabel('Current password for passkey changes').fill(identity.password)
  await page.getByRole('button', { name: 'Continue with device' }).click()
  const remove = page.getByRole('button', { name: 'Remove passkey Virtual phone' })
  await expect(remove).toBeVisible()

  await context.clearCookies()
  await page.goto('/login')
  const signInWithPasskey = page.getByRole('button', { name: 'Sign in with a passkey' })
  await signInWithPasskey.click()
  await expect(page).not.toHaveURL(/\/login(?:\?|$)/)
  const me = await page.request.get('/api/v1/auth/me')
  expect(me.status()).toBe(200)
  expect((await me.json()).id).toBe(identity.id)
  const sessionCookie = (await context.cookies()).find(cookie => cookie.name === 'threatlens_session')
  expect(sessionCookie?.secure).toBe(true)
  expect(sessionCookie?.httpOnly).toBe(true)
  await page.goto('/settings/account')
  await remove.click()
  await page.getByLabel('Current password for passkey changes').fill(identity.password)
  await page.getByRole('button', { name: 'Remove and sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
  expect((await page.request.get('/api/v1/auth/me')).status()).toBe(401)

  // Credential managers can retain a copy after server-side revocation.
  const assertion = page.waitForResponse(response => response.url().endsWith('/api/v1/auth/passkeys/login'))
  await signInWithPasskey.click()
  expect((await assertion).status()).toBe(401)
  expect((await page.request.get('/api/v1/auth/me')).status()).toBe(401)
})
