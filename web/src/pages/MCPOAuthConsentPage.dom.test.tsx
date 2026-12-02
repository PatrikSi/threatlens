// @vitest-environment jsdom
import { act } from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import MCPOAuthConsentPage from './MCPOAuthConsentPage'
import { ApiError, apiFetch } from '../api/client'
import { deferred, intelButton, mountIntel, settle } from './articleIntelligenceTestSupport'
vi.mock('../api/client', async (original) => ({ ...await original<typeof import('../api/client')>(), apiFetch: vi.fn() }))
;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
let view: Awaited<ReturnType<typeof mountIntel>> | undefined
afterEach(() => { view?.close(); view = undefined; vi.resetAllMocks() })
const query = '?client_id=client-a&redirect_uri=https%3A%2F%2Fclient.example%2Fcallback&state=state-1234567890123'
const preview = { client_name: 'Client A', scopes: ['read:mcp', 'read:items'], resource: 'https://threatlens.example/api/v1/mcp', redirect_uri: 'https://client.example/callback', expires_in: 900 }

it('retains the read-only promise for an existing read consent', async () => {
  vi.mocked(apiFetch).mockResolvedValue(preview)
  view = await mountIntel(<MCPOAuthConsentPage />, '/' + query)
  await vi.waitFor(() => expect(view!.host.textContent).toContain('Allow read access'))
  expect(view.host.textContent).toContain('The client cannot change records or launch hunts.')
  expect(view.host.textContent).not.toContain('Allow report draft commands')
  expect(view.host.textContent).not.toContain('Generation consumes model usage')
})

it('requires explicit report-command consent and explains model usage and editorial limits', async () => {
  const accepted = deferred<unknown>()
  vi.mocked(apiFetch).mockImplementation((path) => path.endsWith('/authorize') ? accepted.promise
    : Promise.resolve({ ...preview, scopes: ['read:mcp', 'write:mcp', 'read:items', 'write:reports'] }))
  const writeQuery = query + '&scope=read%3Amcp%20write%3Amcp%20read%3Aitems%20write%3Areports'
  view = await mountIntel(<MCPOAuthConsentPage />, '/' + writeQuery)
  await vi.waitFor(() => expect(view!.host.textContent).toContain('Allow report draft commands'))
  expect(view.host.textContent).toContain('Generation consumes model usage')
  expect(view.host.textContent).toContain('Generated reports require editorial review')
  expect(view.host.textContent).toContain('cannot approve, publish, or deliver reports')
  expect(view.host.textContent).not.toContain('The client cannot change records')
  expect(vi.mocked(apiFetch).mock.calls.filter(([path]) => path.endsWith('/authorize'))).toHaveLength(0)
  act(() => intelButton(view!.host, 'Allow report draft commands').click())
  await settle()
  const authorization = vi.mocked(apiFetch).mock.calls.find(([path]) => path.endsWith('/authorize'))!
  expect(JSON.parse(authorization[1]?.body as string)).toMatchObject({ approve: true, scope: 'read:mcp write:mcp read:items write:reports' })
})

it('does not process an old authorization completion after the current preview is denied', async () => {
  const accepted = deferred<unknown>()
  let denied = false
  vi.mocked(apiFetch).mockImplementation((path) => path.endsWith('/authorize') ? accepted.promise
    : denied ? Promise.reject(new ApiError('Current consent denied', 403, path)) : Promise.resolve(preview))
  view = await mountIntel(<MCPOAuthConsentPage />, '/' + query)
  await vi.waitFor(() => expect(view!.host.textContent).toContain('Allow read access'))
  act(() => intelButton(view!.host, 'Allow read access').click()); await settle()
  denied = true
  await act(async () => { await view!.client.invalidateQueries({ queryKey: ['mcp-consent'] }) }); await settle()
  await vi.waitFor(() => expect(view!.host.textContent).toContain('Current consent denied'))
  await act(async () => accepted.resolve({ redirect_uri: 'not-a-url' })); await settle()
  await vi.waitFor(() => expect(view!.client.getMutationCache().getAll().some((mutation) => mutation.state.status === 'success')).toBe(true))
  expect(view.host.textContent).not.toContain('approved callback could not be verified')
  expect(view.host.textContent).toContain('Current consent denied')
})

it('keeps a denied consent preview hidden through a later outage and same-client route remount', async () => {
  vi.mocked(apiFetch).mockResolvedValue(preview)
  view = await mountIntel(<MCPOAuthConsentPage />, '/' + query)
  await vi.waitFor(() => expect(view!.host.textContent).toContain('Client A'))
  vi.mocked(apiFetch).mockRejectedValue(new ApiError('Consent forbidden', 403, '/mcp/oauth/consent-preview'))
  await act(async () => { await view!.client.invalidateQueries({ queryKey: ['mcp-consent'] }) }); await settle()
  await vi.waitFor(() => expect(view!.host.textContent).toContain('Consent forbidden'))
  expect(view.host.textContent).not.toContain('Client A')
  vi.mocked(apiFetch).mockRejectedValue(new ApiError('Consent unavailable', 503, '/mcp/oauth/consent-preview'))
  await act(async () => { await view!.client.invalidateQueries({ queryKey: ['mcp-consent'] }) }); await settle()
  await vi.waitFor(() => expect(view!.host.textContent).toContain('Consent unavailable'))
  expect(view.host.textContent).not.toContain('Client A')
  await act(async () => { await view!.router.navigate('/other') }); await settle()
  await act(async () => { await view!.router.navigate('/' + query) }); await settle()
  expect(view.host.textContent).not.toContain('Client A')
  const reordered = new URLSearchParams([...new URLSearchParams(query)].reverse()).toString()
  await act(async () => { await view!.router.navigate('/?' + reordered) }); await settle()
  expect(view.host.textContent).not.toContain('Client A')
  vi.mocked(apiFetch).mockResolvedValue({ ...preview, client_name: 'Fresh client' })
  await act(async () => { await view!.client.invalidateQueries({ queryKey: ['mcp-consent'] }) }); await settle()
  await vi.waitFor(() => expect(view!.host.textContent).toContain('Fresh client'))
})

it('does not reuse a cached preview when a duplicate-parameter URL is visited', async () => {
  vi.mocked(apiFetch).mockResolvedValue(preview)
  view = await mountIntel(<MCPOAuthConsentPage />, '/' + query)
  await act(async () => { await vi.waitFor(() => expect(view!.host.textContent).toContain('Allow read access')) })
  await act(async () => { await view!.router.navigate('/' + query + '&client_id=client-a') })
  await settle()
  expect(view.host.textContent).toContain('duplicate parameters')
  expect(view.host.querySelector('form')).toBeNull()
})

it('a changed consent request clears password and cannot inherit a late completion', async () => {
  const accepted = deferred<unknown>()
  vi.mocked(apiFetch).mockImplementation((path) => path.endsWith('/authorize') ? accepted.promise : Promise.resolve(preview))
  view = await mountIntel(<MCPOAuthConsentPage />, '/' + query)
  await act(async () => { await vi.waitFor(() => expect(view!.host.querySelector('input[type=password]')).not.toBeNull()) })
  const password = view.host.querySelector('input[type=password]') as HTMLInputElement
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(password, 'temporary-password')
    password.dispatchEvent(new Event('input', { bubbles: true }))
  })
  act(() => intelButton(view!.host, 'Allow read access').click())
  await settle()
  await act(async () => { await view!.router.navigate('/' + query.replace('state-1234567890123', 'state-NEW123456789')) })
  await settle()
  expect((view.host.querySelector('input[type=password]') as HTMLInputElement).value).toBe('')
  // A malformed late callback would display the verification error if the old
  // workspace were allowed to settle into the replacement request.
  await act(async () => accepted.resolve({ redirect_uri: 'not-a-url' }))
  await settle()
  expect(view.host.textContent).not.toContain('callback could not be verified')
  expect(intelButton(view.host, 'Allow read access').disabled).toBe(false)
})
