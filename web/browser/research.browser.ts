import AxeBuilder from '@axe-core/playwright'
import type {
  ResearchCapabilities,
  ResearchRun,
  ResearchSessionDetail,
} from '../src/types/research'
import type { ResearchConnection } from '../src/types/researchConnectors'
import { test, expect } from './fixtures'

const sessionId = '10000000-0000-4000-8000-000000000001'
const runId = '20000000-0000-4000-8000-000000000001'
const toolId = '30000000-0000-4000-8000-000000000001'
const articleId = '40000000-0000-4000-8000-000000000001'
const labelId = '50000000-0000-4000-8000-000000000001'
const limits = { max_steps: 12, max_sources: 30, max_tokens: 32000, max_elapsed_seconds: 600 }
const capabilities: ResearchCapabilities = {
  enabled: true,
  ai_configured: true,
  can_write: true,
  limits,
  feeds: [{ id: articleId, name: 'Public research feed' }],
  feeds_truncated: false,
  tools: [
    {
      id: 'articles.search',
      name: 'Search collected articles',
      description: 'Read authorized articles',
      external: false,
    },
    {
      id: toolId,
      name: 'Approved external evidence',
      description: 'Query the approved evidence destination',
      external: true,
      result_handling_label_id: labelId,
      result_handling_label_name: 'Unrestricted',
    },
  ],
}
const ready: ResearchRun = {
  id: runId,
  session_id: sessionId,
  revision: 1,
  status: 'ready',
  question: 'What evidence supports this campaign assessment?',
  scope: {},
  budget: limits,
  external_tool_ids: [],
  baseline_report_id: null,
  answer_markdown:
    'The collected evidence describes a campaign [S1]. Further attribution remains uncertain.',
  evidence: [
    {
      key: 'S1',
      title: 'Retained public source',
      url: 'https://source.example.test/article',
      item_id: articleId,
      quote: 'A retained synthetic source passage.',
      source_revision: 'source-revision-1',
      published_at: '2026-12-01T00:00:00Z',
      source_kind: 'article',
    },
  ],
  steps: [
    {
      id: 'step-1',
      position: 1,
      tool: 'articles.search',
      status: 'ready',
      input_summary: 'Campaign query',
      output_summary: 'One public source retained',
      elapsed_ms: 10,
    },
  ],
  usage: { tool_calls: 1, tokens_reserved: 1200, elapsed_ms: 100 },
  cancel_requested: false,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:01:00Z',
  warnings: ['This bounded run does not establish complete attribution.'],
}
const session = (run: ResearchRun): ResearchSessionDetail => ({
  id: sessionId,
  title: 'Campaign research',
  revision: 2,
  created_at: ready.created_at,
  updated_at: ready.updated_at,
  latest_run_status: run.status,
  runs: [run],
  next_run_cursor: null,
})

for (const viewport of [
  { width: 1440, height: 1000 },
  { width: 390, height: 844 },
]) {
  test(`research preserves explicit consent, citations, and usable layout at ${viewport.width}px`, async ({
    page,
  }, testInfo) => {
    await page.setViewportSize(viewport)
    await page.routeWebSocket('**/*', (socket) => socket.close())
    let run = structuredClone(ready)
    const writes: Array<{ path: string; body: Record<string, unknown> }> = []
    await page.route('**/api/v1/research/**', (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname.replace('/api/v1', '')
      if (request.method() === 'POST') {
        writes.push({ path, body: request.postDataJSON() })
        if (path.endsWith('/runs')) {
          run = { ...run, status: 'queued' }
          return route.fulfill({ json: run })
        }
        throw new Error(`Unexpected research mutation ${path}`)
      }
      if (path.endsWith('/capabilities')) return route.fulfill({ json: capabilities })
      if (path === `/research/sessions/${sessionId}`) return route.fulfill({ json: session(run) })
      if (path === `/research/runs/${runId}`) return route.fulfill({ json: run })
      throw new Error(`Unexpected research read ${path}`)
    })
    await page.goto(`/research/${sessionId}`)
    await expect(
      page.getByRole('heading', { name: 'Research findings', exact: true }),
    ).toBeVisible()
    await expect(page.getByText('A retained synthetic source passage.')).toBeVisible()
    expect(writes).toEqual([])
    await page.getByRole('link', { name: 'Source S1', exact: true }).click()
    await expect(page.locator(`#research-source-${runId}-0`)).toBeFocused()
    await expect(
      page.getByRole('checkbox', { name: /Approved external evidence/ }),
    ).not.toBeChecked()
    await page
      .getByRole('textbox', { name: 'Research question', exact: true })
      .fill('What evidence should we collect next?')
    await expect(
      page.getByRole('button', { name: 'Start research run', exact: true }),
    ).toBeEnabled()
    expect(writes).toEqual([])
    await page.screenshot({
      path: testInfo.outputPath(`research-${viewport.width}.png`),
      fullPage: true,
    })
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1,
      ),
    ).toBe(true)
    const accessibility = await new AxeBuilder({ page }).include('main').analyze()
    expect(accessibility.violations).toEqual([])
    await page.getByRole('checkbox', { name: /Approved external evidence/ }).check()
    await page.getByRole('button', { name: 'Start research run', exact: true }).click()
    await expect.poll(() => writes.length).toBe(1)
    expect(writes[0].body).toMatchObject({
      question: 'What evidence should we collect next?',
      external_tool_ids: [toolId],
      expected_revision: 2,
    })
  })
}

test('external research tool approval requires a reviewed schema and deliberate confirmation', async ({
  page,
  api,
}, testInfo) => {
  api.identity = { ...api.identity, role: 'admin' }
  await page.routeWebSocket('**/*', (socket) => socket.close())
  const connection: ResearchConnection = {
    id: sessionId,
    name: 'Approved public evidence',
    endpoint: 'https://evidence.example.test/mcp',
    protocol_version: '2026-07-28',
    enabled: false,
    revision: 1,
    allowed_label_ids: [],
    result_handling_label_id: labelId,
    credential_configured: true,
    credential_error: null,
    created_at: ready.created_at,
    updated_at: ready.updated_at,
    tools: [
      {
        id: toolId,
        name: 'Read public evidence',
        description: 'Read evidence from the configured destination.',
        input_schema: {
          type: 'object',
          properties: { query: { type: 'string' } },
          required: ['query'],
          additionalProperties: false,
        },
        schema_digest: 'a'.repeat(64),
        connector_revision: 1,
        approval_revision: 1,
        approved: false,
        approved_by_user_id: null,
        approved_at: null,
        approval_block_reason: null,
        read_only_hint: true,
      },
    ],
  }
  connection.tools[0].definition = {
    name: connection.tools[0].name,
    description: connection.tools[0].description,
    inputSchema: connection.tools[0].input_schema,
    outputSchema: {
      type: 'object',
      properties: { evidence: { type: 'array', items: { type: 'string' } } },
      additionalProperties: false,
    },
    annotations: { readOnlyHint: true, idempotentHint: true },
  }
  let approvals = 0
  await page.route('**/api/v1/iam/data-policies', (route) =>
    route.fulfill({
      json: {
        labels: [
          {
            id: labelId,
            name: 'Unrestricted',
            description: 'Publicly shareable evidence',
            is_active: true,
          },
        ],
      },
    }),
  )
  await page.route('**/api/v1/research/connectors**', (route) => {
    if (route.request().method() === 'POST') {
      expect(route.request().postDataJSON()).toEqual({
        connector_revision: 1,
        expected_approval_revision: 1,
        schema_digest: 'a'.repeat(64),
        approved: true,
        read_only_confirmed: true,
      })
      approvals += 1
      connection.tools[0].approved = true
      connection.tools[0].approval_revision = 2
      return route.fulfill({ json: connection })
    }
    return route.fulfill({ json: { items: [connection], total: 1, limit: 25, offset: 0 } })
  })
  await page.goto('/settings/integrations/mcp')
  await page.getByRole('button', { name: /Approved public evidence/ }).click()
  await expect(page.getByText('Encrypted bearer credential saved')).toBeVisible()
  expect(approvals).toBe(0)
  await page.getByRole('button', { name: 'Review and approve tool', exact: true }).click()
  const dialog = page.getByRole('alertdialog', { name: 'Approve a read-only research tool?' })
  await expect(dialog.getByRole('button', { name: 'Approve reviewed tool' })).toBeDisabled()
  await dialog.getByRole('checkbox', { name: /I reviewed this tool/ }).check()
  await page.screenshot({ path: testInfo.outputPath('research-tool-approval.png'), fullPage: true })
  await dialog.getByRole('button', { name: 'Approve reviewed tool' }).click()
  await expect.poll(() => approvals).toBe(1)
  await expect(page.getByText('Schema approved', { exact: true })).toBeVisible()
})

test('owner can stop a source-withdrawn run from a fresh direct link without showing protected content', async ({
  page,
  api,
}) => {
  api.identity = {
    ...api.identity,
    access: { ...api.identity.access, permissions: ['read:research', 'write:research'] },
  }
  await page.routeWebSocket('**/*', (socket) => socket.close())
  let cancelRequested = false
  let cancelCalls = 0
  await page.route('**/api/v1/research/**', (route) => {
    const path = new URL(route.request().url()).pathname.replace('/api/v1', '')
    const status = {
      id: runId,
      session_id: sessionId,
      revision: 2,
      status: 'running',
      cancel_requested: cancelRequested,
    }
    if (path.endsWith('/capabilities'))
      return route.fulfill({ json: { ...capabilities, can_write: false, feeds: null, tools: [] } })
    if (path.endsWith('/status')) return route.fulfill({ json: status })
    if (path.endsWith('/cancel')) {
      cancelRequested = true
      cancelCalls += 1
      return route.fulfill({ json: { ...status, cancel_requested: true } })
    }
    return route.fulfill({ status: 403, json: { detail: 'Source access withdrawn' } })
  })
  await page.goto(`/research/${sessionId}?run=${runId}`)
  await expect(page.getByRole('heading', { name: 'Saved run status', exact: true })).toBeVisible()
  await expect(page.getByText('A retained synthetic source passage.')).toHaveCount(0)
  await expect(page.getByRole('textbox', { name: 'Research question', exact: true })).toHaveCount(0)
  expect(cancelCalls).toBe(0)
  await page.getByRole('button', { name: 'Stop saved research run', exact: true }).click()
  await expect.poll(() => cancelCalls).toBe(1)
  await expect(
    page.getByRole('paragraph').filter({ hasText: /^Cancellation requested$/ }),
  ).toBeVisible()
  await expect(
    page.getByRole('button', { name: 'Cancellation requested', exact: true }),
  ).toBeDisabled()
})
