# Engineering work log

## 2026-12-02 — AI research and expanded MCP

Base: `845f37b2`; working branch: `expand-ai-research`.

The user authorized the complete staged implementation: expanded research reads,
permissioned report-draft commands, native research assistant and approved
outbound MCP integrations, with tested commits and independent final reviews.
ADR 0009 records scope, ownership, trust and recovery contracts. The broader
source-ingestion roadmap is separate from this MCP/research implementation.

Source inspection identified reusable report evidence/library services, durable
AI dispatch/attempt receipts, source-policy fences and provider accounting.
Current MCP grants and dispatch are read-only; mutations need explicit new
authority and a separate transaction path. Existing provider binding, lineage,
recovery and restore quarantine must recognize research explicitly.

Parallel ownership: one agent implements MCP research reads; another extracts
shared report commands and credential-bound draft authority; a frontend agent
implements the native research workspace. The main agent owns research models,
runtime, outbound integrations and shared wiring. Final reviews must be done
by agents who did not author the reviewed unit.

No new runtime checks have passed at this checkpoint. Existing untracked
`backend/uv.lock`, `backups/`, deployment environment, running product containers,
remotes and global Git configuration are preserved. No push or deployment has
been performed for this feature branch.

Next: land and verify the additive read catalogue, implement the durable native
research contract and draft authority, then qualify all four stages together.
