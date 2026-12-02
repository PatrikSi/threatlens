import { describe, expect, it } from 'vitest'
import type { ResearchConnection } from '../types/researchConnectors'
import { researchConnectionDraft, validateResearchConnection } from './ResearchConnectionModel'

const labelId = '70000000-0000-4000-8000-000000000001'
const saved = {
  id: 'connection',
  name: 'Approved evidence',
  endpoint: 'https://evidence.example/mcp',
  revision: 3,
  enabled: true,
  allowed_label_ids: [labelId],
  result_handling_label_id: labelId,
  credential_configured: true,
} as ResearchConnection

describe('research connection authority drafts', () => {
  it('retains the saved credential without receiving or returning its value', () => {
    const draft = researchConnectionDraft(saved)
    expect(draft.credential).toBe('')
    expect(validateResearchConnection(draft, saved).payload).toEqual({
      name: saved.name,
      endpoint: saved.endpoint,
      protocol_version: '2026-07-28',
      revision: 3,
      enabled: true,
      allowed_label_ids: [labelId],
      result_handling_label_id: labelId,
    })
  })
  it('requires explicit replace or clear when an endpoint changes', () => {
    const changed = { ...researchConnectionDraft(saved), endpoint: 'https://different.example/mcp' }
    expect(validateResearchConnection(changed, saved).payload).toBeNull()
    expect(
      validateResearchConnection({ ...changed, credentialMode: 'clear' }, saved).payload,
    ).toMatchObject({ clear_credential: true })
    expect(
      validateResearchConnection(
        { ...changed, credentialMode: 'replace', credential: 'new-token' },
        saved,
      ).payload,
    ).toMatchObject({ credential: 'new-token' })
  })
  it('uses the administrator-selected protocol exactly while retaining the same endpoint credential', () => {
    expect(
      validateResearchConnection(
        { ...researchConnectionDraft(saved), protocolVersion: '2025-11-25' },
        saved,
      ).payload,
    ).toMatchObject({ protocol_version: '2025-11-25', endpoint: saved.endpoint, revision: 3 })
  })
  it('creates a disabled connection with an explicit empty outbound handling allowlist', () => {
    const draft = {
      ...researchConnectionDraft(),
      name: 'New',
      endpoint: saved.endpoint,
      enabled: true,
      resultHandlingLabelId: labelId,
    }
    expect(validateResearchConnection(draft).payload).toEqual({
      name: 'New',
      endpoint: saved.endpoint,
      protocol_version: '2026-07-28',
      enabled: false,
      allowed_label_ids: [],
      result_handling_label_id: labelId,
    })
  })
  it('requires an explicit returned evidence classification for a new connection', () => {
    const draft = { ...researchConnectionDraft(), name: 'New', endpoint: saved.endpoint }
    expect(draft.resultHandlingLabelId).toBe('')
    expect(validateResearchConnection(draft).payload).toBeNull()
  })
  it.each([
    'http://evidence.example/mcp',
    'https://user:secret@evidence.example/mcp',
    'https://evidence.example/mcp?token=secret',
    'https://evidence.example/mcp#fragment',
    'https://evidence.example/\nmcp',
    'https://evidence.example/\\mcp',
  ])('rejects an invalid MCP destination %s', (endpoint) => {
    expect(
      validateResearchConnection({ ...researchConnectionDraft(saved), endpoint }, saved).payload,
    ).toBeNull()
  })
  it.each(['', 'Bearer token', 'token\nvalue', 'ü', 'x'.repeat(4097)])(
    'rejects an invalid bearer credential',
    (credential) => {
      expect(
        validateResearchConnection(
          { ...researchConnectionDraft(saved), credentialMode: 'replace', credential },
          saved,
        ).payload,
      ).toBeNull()
    },
  )
})
