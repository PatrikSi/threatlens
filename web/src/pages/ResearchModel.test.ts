import { describe, expect, it } from 'vitest'

import type { ResearchCapabilities, ResearchRun } from '../types/research'
import { newResearchDraft, researchDraftFromRun, validateResearchDraft } from './ResearchModel'

const externalId = '11111111-1111-4111-8111-111111111111'
const capabilities: ResearchCapabilities = {
  enabled: true,
  ai_configured: true,
  can_write: true,
  limits: { max_steps: 12, max_sources: 30, max_tokens: 32000, max_elapsed_seconds: 600 },
  tools: [
    {
      id: externalId,
      name: 'Approved lookup',
      description: 'Read public evidence',
      external: true,
    },
  ],
}
const validDraft = () => ({
  ...newResearchDraft(capabilities.limits),
  question: 'What evidence supports this campaign assessment?',
})

describe('research admission draft boundaries', () => {
  it('starts without external consent and carries the current session revision', () => {
    const checked = validateResearchDraft(validDraft(), capabilities, 7)
    expect(checked.errors).toEqual([])
    expect(checked.request).toMatchObject({
      expected_revision: 7,
      scope: {},
      external_tool_ids: [],
    })
  })

  it.each(['0', '-1', '1.5', 'Infinity', '', '13'])(
    'rejects invalid tool-step budget %s',
    (value) => {
      expect(
        validateResearchDraft({ ...validDraft(), maxSteps: value }, capabilities, 1).request,
      ).toBeNull()
    },
  )

  it('honors lower server limits and rejects unavailable or excessive external tools', () => {
    expect(
      validateResearchDraft(
        { ...validDraft(), maxSteps: '8' },
        { ...capabilities, limits: { ...capabilities.limits, max_steps: 4 } },
        1,
      ).request,
    ).toBeNull()
    expect(
      validateResearchDraft(
        { ...validDraft(), externalToolIds: ['unapproved'] },
        capabilities,
        1,
      ).errors.join(' '),
    ).toContain('no longer approved')
    const many = Array.from({ length: 9 }, (_, index) => ({
      id: `${index}`,
      name: 'Tool',
      description: '',
      external: true,
    }))
    expect(
      validateResearchDraft(
        { ...validDraft(), externalToolIds: many.map((tool) => tool.id) },
        { ...capabilities, tools: many },
        1,
      ).errors.join(' '),
    ).toContain('at most eight')
  })

  it('normalizes and deduplicates exact scope IDs while retaining explicit UTC boundaries', () => {
    const checked = validateResearchDraft(
      {
        ...validDraft(),
        query: ' campaign ',
        feedIds: `${externalId}, ${externalId}`,
        since: '2026-12-01',
        until: '2026-12-02T23:59:59+00:00',
      },
      capabilities,
      1,
    )
    expect(checked.errors).toEqual([])
    expect(checked.request?.scope).toEqual({
      q: 'campaign',
      feed_ids: [externalId],
      since: '2026-12-01T00:00:00.000Z',
      until: '2026-12-02T23:59:59.000Z',
    })
  })
  it('rejects explicit article selection above the chosen source budget before submission', () => {
    const checked = validateResearchDraft(
      {
        ...validDraft(),
        maxSources: '1',
        itemIds: `${externalId}, 22222222-2222-4222-8222-222222222222`,
      },
      capabilities,
      1,
    )
    expect(checked.request).toBeNull()
    expect(checked.errors.join(' ')).toContain('source budget')
  })

  it.each([
    { since: '2026-12-02', until: '2026-12-02' },
    { since: '2026-12-03', until: '2026-12-02' },
    { since: '2026-12-02T12:00:00' },
    { since: '2026-02-31' },
    { feedIds: 'wrong-feed' },
    { baselineReportId: 'wrong-report' },
    { question: 'x'.repeat(6001) },
    { question: 'bad\0question' },
    { query: 'x'.repeat(201) },
  ])('rejects an invalid research scope or question: %j', (change) => {
    expect(
      validateResearchDraft({ ...validDraft(), ...change }, capabilities, 1).request,
    ).toBeNull()
  })

  it('resumes saved scope and budget with fresh external consent required', () => {
    const run = {
      question: 'Saved question',
      scope: { q: 'saved query', feed_ids: [externalId] },
      budget: capabilities.limits,
      external_tool_ids: [externalId],
      baseline_report_id: externalId,
    } as ResearchRun
    expect(researchDraftFromRun(run)).toMatchObject({
      question: 'Saved question',
      query: 'saved query',
      feedIds: externalId,
      maxSteps: '12',
      baselineReportId: externalId,
      externalToolIds: [],
    })
  })
})
