import type { ResearchConnection, ResearchConnectionWrite } from '../types/researchConnectors'

export interface ResearchConnectionDraft {
  name: string
  endpoint: string
  protocolVersion: ResearchConnection['protocol_version']
  enabled: boolean
  allowedLabelIds: string[]
  resultHandlingLabelId: string
  credentialMode: 'retain' | 'replace' | 'clear' | 'none'
  credential: string
}

export function researchConnectionDraft(saved?: ResearchConnection): ResearchConnectionDraft {
  return {
    name: saved?.name ?? '',
    endpoint: saved?.endpoint ?? '',
    protocolVersion: saved?.protocol_version ?? '2026-07-28',
    enabled: saved?.enabled ?? false,
    allowedLabelIds: [...(saved?.allowed_label_ids ?? [])],
    resultHandlingLabelId: saved?.result_handling_label_id ?? '',
    credentialMode: saved ? 'retain' : 'none',
    credential: '',
  }
}

export function validateResearchConnection(
  draft: ResearchConnectionDraft,
  saved?: ResearchConnection,
) {
  const errors: string[] = []
  if (
    !draft.name.trim() ||
    draft.name.trim().length > 120 ||
    [...draft.name.trim()].some((character) => character.charCodeAt(0) < 32)
  )
    errors.push('Enter a printable connection name containing at most 120 characters.')
  try {
    const url = new URL(draft.endpoint)
    if (
      url.protocol !== 'https:' ||
      url.username ||
      url.password ||
      url.search ||
      url.hash ||
      draft.endpoint.length > 2000 ||
      [...draft.endpoint].some(
        (character) =>
          character.charCodeAt(0) <= 32 || character.charCodeAt(0) > 126 || character === '\\',
      )
    )
      throw new Error('Invalid endpoint')
  } catch {
    errors.push('Use a public HTTPS endpoint without credentials, query parameters, or a fragment.')
  }
  if (
    draft.credentialMode === 'replace' &&
    (!draft.credential || draft.credential.length > 4096 || /[^\x21-\x7e]/.test(draft.credential))
  )
    errors.push('Enter a raw bearer token of 1–4,096 printable characters without whitespace.')
  if (
    saved &&
    draft.endpoint !== saved.endpoint &&
    draft.credentialMode !== 'replace' &&
    draft.credentialMode !== 'clear'
  )
    errors.push(
      'The endpoint changed. Replace the credential or explicitly clear it before saving.',
    )
  if (draft.allowedLabelIds.length > 100) errors.push('Allow at most 100 handling labels.')
  if (
    !/^[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}$/i.test(draft.resultHandlingLabelId)
  )
    errors.push('Choose a returned evidence handling label before saving.')
  const payload: ResearchConnectionWrite = {
    name: draft.name.trim(),
    endpoint: draft.endpoint,
    protocol_version: draft.protocolVersion,
    enabled: saved ? draft.enabled : false,
    allowed_label_ids: [...draft.allowedLabelIds],
    result_handling_label_id: draft.resultHandlingLabelId,
    ...(saved ? { revision: saved.revision } : {}),
    ...(draft.credentialMode === 'replace' ? { credential: draft.credential } : {}),
    ...(saved && draft.credentialMode === 'clear' ? { clear_credential: true } : {}),
  }
  return { errors, payload: errors.length ? null : payload }
}
