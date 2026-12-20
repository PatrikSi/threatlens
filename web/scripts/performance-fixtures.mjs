import { markdownReport } from '../browser/report-markdown-fixture.ts'

const timestamp = '2026-12-20T00:00:00Z'
export const performanceIdentity = {
  id: 'performance-analyst', email: 'performance@example.test', role: 'analyst',
  is_active: true, is_approved: true, approved_at: null, created_at: timestamp,
  access: { permissions: ['*:*'], account_eligible: true },
  features: { ai_enabled: true, ai_configured: true, research_enabled: true,
    ai_summary_enabled: false, ai_relevance_enabled: false, ai_daily_brief_enabled: false },
}
const feed = {
  id: 'performance-feed', name: 'Synthetic performance source', url: 'https://source.example.test/rss',
  description: '', site_url: '', language: 'en', enabled: true, has_unreadable_url: false,
  fetch_interval_minutes: 30, fetch_interval_seconds: 1800, fetch_mode: 'interval', schedule_cron: null,
  created_at: timestamp, last_fetch_at: null, last_success_at: null,
}
const report = { ...markdownReport(), owner_user_id: performanceIdentity.id }
const limits = { max_steps: 12, max_sources: 30, max_tokens: 32000, max_elapsed_seconds: 600 }
const run = {
  id: 'performance-run', session_id: 'performance-session', revision: 1, status: 'ready',
  question: 'What evidence supports this synthetic assessment?', scope: {}, external_tool_ids: [],
  baseline_report_id: null, answer_markdown: 'A retained synthetic source supports the assessment. [S1]',
  evidence: [{ key: 'S1', title: 'Synthetic source', url: 'https://source.example.test/advisory',
    item_id: 'performance-item-0', quote: 'A retained synthetic source passage.',
    source_revision: 'source-revision-1', published_at: timestamp, source_kind: 'article' }],
  steps: [], budget: limits, usage: { tool_calls: 1, tokens_reserved: 1200, elapsed_ms: 100 },
  cancel_requested: false, created_at: timestamp, updated_at: timestamp, warnings: [],
}
const session = { id: run.session_id, title: 'Synthetic research session', revision: 1,
  created_at: timestamp, updated_at: timestamp, latest_run_status: 'ready', runs: [run], next_run_cursor: null }
const items = Array.from({ length: 25 }, (_, index) => ({
  id: `performance-item-${index}`, feed_id: feed.id, feed_name: feed.name,
  title: `Synthetic intelligence article ${index + 1}`, url: `https://source.example.test/${index}`,
  canonical_url: null, summary: 'Retained synthetic performance evidence. '.repeat(8),
  published_at: timestamp, first_seen_at: timestamp, status: 'ready', classification: 'vulnerability',
  is_read: true, is_starred: false, tags: [], ai_relevance_score: null, ai_relevance_label: null, ai_status: null,
}))
const window = { generated_at: timestamp, window_days: 30,
  window_start_at: '2026-11-20T00:00:00Z', window_end_at: timestamp }
const statistics = {
  ...window,
  totals: { feeds_total: 1, feeds_enabled: 1, feeds_disabled: 0, items_total: 25,
    items_new: 0, items_content_fetched: 25, items_error: 0, articles_total: 25 },
  activity: { items_last_24h: 25, items_last_7d: 25, items_last_30d: 25 },
  derived: { extraction_success_rate_pct: 100, error_rate_pct: 0, avg_items_per_day_window: 0.83 },
  status_breakdown: [{ status: 'content_fetched', count: 25 }], daily_volume: [{ date: '2026-12-20', count: 25 }],
  feed_breakdown: [{ feed_id: feed.id, feed_name: feed.name, total_items: 25, items_in_window: 25,
    error_items: 0, content_fetched_items: 25, last_published_at: timestamp, last_seen_at: timestamp }],
  top_domains: [{ domain: 'source.example.test', count: 25 }],
}

/** Fixed, local-only reads. Missing endpoints and every mutation deliberately fail. */
export function performanceResponse(path, params = new URLSearchParams()) {
  if (path === '/auth/me') return performanceIdentity
  if (path === '/auth/registration-settings') return { allow_self_registration: false, ai_enabled: true }
  if (path === '/auth/oidc/settings') return { enabled: false }
  if (path === '/feeds') return [feed]
  if (path === '/items') return { items, total: items.length, page: 1, page_size: 100 }
  if (path === '/items/library') {
    const pageSize = Number(params.get('page_size') ?? 25)
    return { items: items.slice(0, pageSize), current_cursor: 'performance-first', next_cursor: null,
      as_of: timestamp, page_size: pageSize }
  }
  if (['/views', '/tags', '/alerts', '/ai/daily-briefs', '/reports/templates', '/reports/schedules'].includes(path)) return []
  if (path === '/alerts/matches') return { matches: [], total: 0, has_more: false }
  if (path === '/reports/capabilities') return {
    reporting_enabled: false, ai_configured: true, feeds: [], tags: [], classifications: [], max_sources: 100,
    preview_limit: 25, context_window_tokens: 8192, reserved_output_tokens: 1200, source_token_cap: 700,
    max_model_calls: 20, safety_percent: 15,
  }
  if (path === '/reports/library') return { items: [report], current_cursor: 'first', next_cursor: null, as_of: timestamp }
  if (path === '/reports/markdown-report') return report
  if (path === '/research/capabilities') return { enabled: true, ai_configured: true, can_write: true, limits, feeds: [feed], tools: [] }
  if (path === '/research/sessions') return { items: [session], next_cursor: null }
  if (path === '/research/sessions/performance-session') return session
  if (path === '/research/runs/performance-run') return run
  if (path === '/stats/overview') return statistics
  if (path === '/stats/feed-timeseries') return { ...window,
    series: [{ feed_id: feed.id, feed_name: feed.name, points: statistics.daily_volume }] }
  if (path === '/stats/activity-heatmap') return { ...window, bucket_unit: 'hour',
    bucket_labels: Array.from({ length: 24 }, (_, i) => `${i}:00`),
    rows: [{ day: '2026-12-20', counts: Array.from({ length: 24 }, (_, i) => i === 0 ? 25 : 0) }], max_count: 25 }
  if (path === '/stats/signal-radar') return { ...window, total: 25, max_count: 25,
    axes: [{ category: 'vulnerability', count: 25, pct: 100 }] }
  return undefined
}
