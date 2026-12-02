// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  user: {
    role: 'admin',
    access: { permissions: ['read:integrations', 'write:integrations', 'read:iam'] },
  },
}))
vi.mock('../api/client', async (original) => ({
  ...(await original<typeof import('../api/client')>()),
  apiFetch: mocks.apiFetch,
}))
vi.mock('../hooks/useCurrentUser', () => ({
  useCurrentUser: () => ({ data: mocks.user, isError: false }),
}))

import { ApiError } from '../api/client'
import type { ResearchConnection } from '../types/researchConnectors'
import { ResearchConnectionsPage } from './ResearchConnectionsPage'

const id = '10000000-0000-4000-8000-000000000001'
const toolId = '20000000-0000-4000-8000-000000000001'
const labelId = '30000000-0000-4000-8000-000000000001'
const baseConnection: ResearchConnection = {
  id,
  name: 'Approved evidence destination',
  endpoint: 'https://evidence.example/mcp',
  protocol_version: '2026-07-28',
  enabled: false,
  revision: 3,
  allowed_label_ids: [],
  result_handling_label_id: labelId,
  credential_configured: true,
  credential_error: null,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  tools: [
    {
      id: toolId,
      name: 'Read evidence',
      description: 'Read-only public evidence search',
      input_schema: {
        type: 'object',
        properties: { query: { type: 'string' } },
        required: ['query'],
        additionalProperties: false,
      },
      schema_digest: 'a'.repeat(64),
      connector_revision: 3,
      approval_revision: 1,
      approved: false,
      approved_by_user_id: null,
      approved_at: null,
      approval_block_reason: null,
      read_only_hint: true,
    },
  ],
}
let saved: ResearchConnection
let client: QueryClient
let root: Root | null = null
let host: HTMLDivElement
beforeEach(() => {
  saved = structuredClone(baseConnection)
  mocks.user.role = 'admin'
  mocks.user.access.permissions = ['read:integrations', 'write:integrations', 'read:iam']
  mocks.apiFetch.mockReset()
  mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) => {
    if (options?.method) return Promise.reject(new Error(`Unexpected write ${path}`))
    if (path.startsWith('/research/connectors?'))
      return Promise.resolve({ items: [saved], total: 1, limit: 25, offset: 0 })
    if (path === '/iam/data-policies')
      return Promise.resolve({
        labels: [
          {
            id: labelId,
            name: 'Public intelligence',
            description: 'Publicly shareable evidence',
            is_active: true,
          },
        ],
      })
    return Promise.reject(new Error(`Unexpected read ${path}`))
  })
})
afterEach(() => {
  act(() => root?.unmount())
  root = null
  host?.remove()
  client?.clear()
  document.body.innerHTML = ''
})

describe('approved outbound MCP administration', () => {
  it('only reads configuration until discovery is explicitly requested and exposes no stored secret', async () => {
    await render()
    act(() => buttonStarting('Approved evidence destination')!.click())
    expect(writes()).toHaveLength(0)
    expect(text()).toContain('Encrypted bearer credential saved')
    expect(document.querySelector('input[type="password"]')).toBeNull()
    expect(text()).toContain('All runtime calls are blocked')
  })
  it('retains the encrypted credential by omission on a normal revision-checked save', async () => {
    installWrite((path, options) => {
      if (options.method !== 'PUT') throw new Error(path)
      const body = JSON.parse(options.body as string)
      saved = {
        ...saved,
        name: body.name,
        revision: 4,
        tools: saved.tools.map((tool) => ({ ...tool, approved: false })),
      }
      return saved
    })
    await renderAndChoose()
    act(() => setInput('Connection name', 'Updated evidence destination'))
    act(() => button('Save and invalidate tool approvals')!.click())
    await flush(5)
    const body = JSON.parse(writes()[0][1].body as string)
    expect(body).toMatchObject({ name: 'Updated evidence destination', revision: 3 })
    expect(body).not.toHaveProperty('credential')
    expect(body).not.toHaveProperty('clear_credential')
    expect(text()).toContain('Tool approvals were invalidated')
  })
  it('requires explicit credential replacement or clearing after an endpoint change', async () => {
    installWrite((_path, options) => {
      const body = JSON.parse(options.body as string)
      saved = { ...saved, endpoint: body.endpoint, revision: 4, credential_configured: false }
      return saved
    })
    await renderAndChoose()
    act(() => setInput('Public HTTPS MCP endpoint', 'https://replacement.example/mcp'))
    expect(button('Save and invalidate tool approvals')?.disabled).toBe(true)
    expect(text()).toContain('Replace the credential or explicitly clear it')
    act(() => setSelect('Bearer credential handling', 'clear'))
    act(() => button('Save and invalidate tool approvals')!.click())
    await flush(5)
    expect(JSON.parse(writes()[0][1].body as string)).toMatchObject({
      endpoint: 'https://replacement.example/mcp',
      clear_credential: true,
    })
  })
  it('sends a replacement token only in the save request and clears it after confirmation', async () => {
    installWrite(() => {
      saved = { ...saved, revision: 4 }
      return saved
    })
    await renderAndChoose()
    act(() => setSelect('Bearer credential handling', 'replace'))
    act(() => setInput('Replacement bearer token', 'synthetic-replacement-token'))
    act(() => button('Save and invalidate tool approvals')!.click())
    await flush(5)
    expect(JSON.parse(writes()[0][1].body as string).credential).toBe('synthetic-replacement-token')
    expect(text()).not.toContain('synthetic-replacement-token')
    expect(document.querySelector('input[type="password"]')).toBeNull()
    expect(
      client
        .getMutationCache()
        .getAll()
        .every((mutation) => mutation.state.variables === undefined),
    ).toBe(true)
  })
  it('preserves an explicitly chosen legacy protocol in a revision-checked configuration update', async () => {
    installWrite((_path, options) => {
      saved = {
        ...saved,
        protocol_version: JSON.parse(options.body as string).protocol_version,
        revision: 4,
      }
      return saved
    })
    await renderAndChoose()
    act(() => setSelect('MCP protocol', '2025-11-25'))
    act(() => button('Save and invalidate tool approvals')!.click())
    await flush(4)
    expect(JSON.parse(writes()[0][1].body as string)).toMatchObject({
      protocol_version: '2025-11-25',
      revision: 3,
    })
  })
  it('discovers metadata with the saved revision without approving or executing a tool', async () => {
    installWrite(() => {
      saved = {
        ...saved,
        revision: 4,
        tools: saved.tools.map((tool) => ({ ...tool, connector_revision: 4 })),
      }
      return saved
    })
    await renderAndChoose()
    act(() => button('Discover current tools')!.click())
    await flush(5)
    expect(writes()).toHaveLength(1)
    expect(writes()[0][0]).toBe(`/research/connectors/${id}/discover`)
    expect(JSON.parse(writes()[0][1].body as string)).toEqual({ revision: 3 })
    expect(text()).toContain('Approval required')
  })
  it('requires reviewed schema and explicit read-only confirmation for each approved tool', async () => {
    saved.tools[0].definition = {
      name: 'Read evidence',
      inputSchema: saved.tools[0].input_schema,
      outputSchema: { type: 'object', additionalProperties: false },
      annotations: { readOnlyHint: true, idempotentHint: true },
    }
    installWrite(() => {
      saved = {
        ...saved,
        tools: saved.tools.map((tool) => ({ ...tool, approved: true, approval_revision: 2 })),
      }
      return saved
    })
    await renderAndChoose()
    act(() => button('Review and approve tool')!.click())
    expect(button('Approve reviewed tool')?.disabled).toBe(true)
    expect(
      document.querySelector('[aria-label="Full discovered tool definition awaiting approval"]')
        ?.textContent,
    ).toContain('outputSchema')
    expect(
      document.querySelector('[aria-label="Full discovered tool definition awaiting approval"]')
        ?.textContent,
    ).toContain('idempotentHint')
    expect(writes()).toHaveLength(0)
    const checkbox = document.querySelector<HTMLInputElement>(
      '[role="alertdialog"] input[type="checkbox"]',
    )!
    act(() => checkbox.click())
    act(() => button('Approve reviewed tool')!.click())
    await flush(5)
    expect(writes()[0][0]).toBe(`/research/connectors/${id}/tools/${toolId}/approval`)
    expect(JSON.parse(writes()[0][1].body as string)).toEqual({
      connector_revision: 3,
      expected_approval_revision: 1,
      schema_digest: 'a'.repeat(64),
      approved: true,
      read_only_confirmed: true,
    })
    expect(text()).toContain('Schema approved')
  })
  it('invalidates an open approval when the canonical endpoint revision changes', async () => {
    await renderAndChoose()
    act(() => button('Review and approve tool')!.click())
    act(() =>
      document
        .querySelector<HTMLInputElement>('[role="alertdialog"] input[type="checkbox"]')!
        .click(),
    )
    saved = { ...saved, revision: 4 }
    await act(async () => {
      await client.invalidateQueries({ queryKey: ['research', 'connectors'] })
    })
    await flush(3)
    expect(button('Approve reviewed tool')?.disabled).toBe(true)
    expect(text()).toContain('Connection or approval access changed')
    expect(writes()).toHaveLength(0)
  })
  it.each([401, 403, 404])(
    'hides loaded endpoint/schema configuration after HTTP %s',
    async (status) => {
      await renderAndChoose()
      const original = mocks.apiFetch.getMockImplementation()!
      mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) =>
        path.startsWith('/research/connectors?')
          ? Promise.reject(new ApiError('Connection access withdrawn', status, path))
          : original(path, options),
      )
      await act(async () => {
        await client.invalidateQueries({ queryKey: ['research', 'connectors'] })
      })
      await flush(3)
      expect(text()).not.toContain('Approved evidence destination')
      expect(text()).not.toContain('https://evidence.example/mcp')
      expect(text()).not.toContain('Read-only public evidence search')
      expect(document.querySelector('input[type="password"]')).toBeNull()
    },
  )
  it('keeps outage context visible while pausing configuration and discovery actions', async () => {
    await renderAndChoose()
    const original = mocks.apiFetch.getMockImplementation()!
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) =>
      path.startsWith('/research/connectors?')
        ? Promise.reject(new ApiError('Connections temporarily unavailable', 503, path))
        : original(path, options),
    )
    await act(async () => {
      await client.invalidateQueries({ queryKey: ['research', 'connectors'] })
    })
    await flush(3)
    expect(text()).toContain('last loaded configuration remains visible')
    expect(button('Discover current tools')?.disabled).toBe(true)
    expect(writes()).toHaveLength(0)
  })
  it('freezes an uncertain create instead of silently retrying a duplicate configuration', async () => {
    installWrite((path) => {
      throw new ApiError('Response unavailable', 503, path)
    })
    await render()
    act(() => button('New connection')!.click())
    act(() => {
      setInput('Connection name', 'New destination')
      setInput('Public HTTPS MCP endpoint', 'https://new.example/mcp')
    })
    expect(button('Save disabled connection')?.disabled).toBe(true)
    act(() => setSelect('Returned evidence handling label', labelId))
    act(() => button('Save disabled connection')!.click())
    await flush(5)
    expect(text()).toContain('Creation is unconfirmed')
    expect(button('Save disabled connection')?.disabled).toBe(true)
    expect(writes()).toHaveLength(1)
  })
  it('retains the returned evidence classification separately from an empty outbound allowlist', async () => {
    installWrite(() => {
      saved = { ...saved, revision: 4 }
      return saved
    })
    await renderAndChoose()
    act(() => setInput('Connection name', 'Classified public evidence'))
    act(() => button('Save and invalidate tool approvals')!.click())
    await flush(4)
    expect(JSON.parse(writes()[0][1].body as string)).toMatchObject({
      allowed_label_ids: [],
      result_handling_label_id: labelId,
    })
    expect(text()).toContain('shared credential')
  })
  it('blocks saving when the selected returned evidence label is inactive', async () => {
    const original = mocks.apiFetch.getMockImplementation()!
    mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) =>
      path === '/iam/data-policies'
        ? Promise.resolve({
            labels: [{ id: labelId, name: 'Inactive handling', is_active: false }],
          })
        : original(path, options),
    )
    await renderAndChoose()
    act(() => setInput('Connection name', 'Attempted classification change'))
    expect(button('Save and invalidate tool approvals')?.disabled).toBe(true)
    expect(text()).toContain('Choose a currently verified, active returned evidence label')
    expect(writes()).toHaveLength(0)
  })
})

function installWrite(handler: (path: string, options: RequestInit) => unknown) {
  const original = mocks.apiFetch.getMockImplementation()!
  mocks.apiFetch.mockImplementation((path: string, options?: RequestInit) =>
    options?.method
      ? Promise.resolve().then(() => handler(path, options))
      : original(path, options),
  )
}
async function render() {
  client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  const router = createMemoryRouter([{ path: '*', element: <ResearchConnectionsPage /> }], {
    initialEntries: ['/settings/integrations/mcp'],
  })
  await act(async () => {
    root!.render(
      <QueryClientProvider client={client}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    )
  })
  await flush(4)
}
async function renderAndChoose() {
  await render()
  act(() => buttonStarting('Approved evidence destination')!.click())
  await flush()
}
async function flush(rounds = 1) {
  for (let index = 0; index < rounds; index++)
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
}
function text() {
  return document.body.textContent ?? ''
}
function button(label: string) {
  return [...document.querySelectorAll<HTMLButtonElement>('button')].find(
    (item) => item.textContent?.trim() === label,
  )
}
function buttonStarting(label: string) {
  return [...document.querySelectorAll<HTMLButtonElement>('button')].find((item) =>
    item.textContent?.trim().startsWith(label),
  )
}
function labelElement(label: string) {
  return [...document.querySelectorAll('label')].find((item) =>
    item.textContent?.trim().startsWith(label),
  )!
}
function setInput(label: string, value: string) {
  const input = labelElement(label).querySelector('input')!
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set?.call(input, value)
  input.dispatchEvent(new Event('input', { bubbles: true }))
}
function setSelect(label: string, value: string) {
  const input = labelElement(label).querySelector('select')!
  input.value = value
  input.dispatchEvent(new Event('change', { bubbles: true }))
}
function writes() {
  return mocks.apiFetch.mock.calls.filter(([, options]) => options?.method) as Array<
    [string, RequestInit]
  >
}
