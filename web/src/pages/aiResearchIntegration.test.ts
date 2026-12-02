import { describe, expect, it } from 'vitest'
import type { AITaskRunResponse, AIUsageFeatureSummary } from '../types/ai'
import { canInspectProviderExchange, describeRunScope, formatTaskTypeLabel } from './aiSettingsUtils'

describe('shared AI research presentation', () => {
  it('labels research tasks and accepts their usage feature type', () => {
    const usage = { feature_type: 'research' } satisfies Partial<AIUsageFeatureSummary>
    const run = { task_type: 'research' } as AITaskRunResponse
    expect(usage.feature_type).toBe('research')
    expect(formatTaskTypeLabel(run.task_type)).toBe('Research')
    expect(describeRunScope(run)).toContain('research workspace')
    expect(canInspectProviderExchange(run)).toBe(true)
  })
})
