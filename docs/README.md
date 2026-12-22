# ThreatLens Documentation

This folder is a code-level reference for the current ThreatLens implementation.

Unless a page says otherwise, narrative docs use the published web-facing paths under `/api/v1`. The internal backend service also serves the same routers at `/v1`. The generated API reference is rendered from the backend schema and therefore lists `/v1/*` operation paths while also calling out the published `/api/v1` proxy base. The OpenAPI schema is intentionally published separately at `/api/openapi.json`.

## Coverage

This documentation covers:

- The published versioned API base path and deployment/runtime behavior.
- Runtime configuration values and defaults.
- Roles, token scopes, and authorization behavior.
- Access governance, handling-label policy, route attestation, and activation
  preflight behavior.
- Backend API endpoints, request/response contracts, and query parameters.
- Generated OpenAPI and release-contract artifacts.
- Database and schema field-level contracts.
- Frontend pages, UI elements, local state values, constants, storage keys, and API calls.
- AI configuration, daily briefing, enrichment, and admin operations surfaces.
- Background worker pipeline, tasks, classification/IOC extraction value sets, integration delivery, and custom tagging behavior.

## Index

- [ThreatLens 2.4.0 upgrade and accepted dependency risk](./releases/2.4.0.md)
- [Published 2.3.1 and post-release follow-up](./reviews/2026-12-22-maintenance.md)
- [Version 2.3 upgrade instructions](./releases/2.3.0.md#upgrade-and-rollback)
- [Version 2.2.0 — Research assistant and MCP expansion](./releases/2.2.0.md)

- [Configuration and Deployment](./reference/configuration.md)
- [Passkeys, recovery and OIDC role overrides](./pages/authentication.md)
- [Regular expression redaction for AI requests](./pages/ai-redaction.md)
- [Audit integrity and independent checkpoints](./reference/audit-integrity.md)
- [Credential review, worker metrics and alerts](./pages/runtime-metrics.md)
- [Development Image Builds](../docker/README.md)
- [Browser Workflow Tests](./development/browser-testing.md)
- [Concurrent Capacity Baseline](./reference/capacity-baseline.md)
- [Qualify runtime images at 100k and 200k articles](./reference/image-capacity.md)
- [Scheduled isolated restore verification](./pages/operations.md#schedule-isolated-restore-verification)
- [Code Review and Release Readiness — 2026-10-08](./reviews/2026-10-08-code-review.md)
- [Code Review Remediation — 2026-10-08](./reviews/2026-10-08-remediation.md)
- [Final Local Review — 2026-10-08](./reviews/2026-10-08-final-local-review.md)
- [Independent Monitoring and Deployment Qualification](./reference/operational-qualification.md)
- [Intelligence Expansion and Qualification — 2026-09-26](./reviews/2026-09-26-intelligence-expansion.md)
- [Team AI, Automation and MCP Expansion — 2026-09-27](./reviews/2026-09-27-team-ai-automation-expansion.md)
- [Outbound Request Budgets](./reference/outbound-request-budgets.md)
- [Custom Regex Execution](./reference/custom-regex-execution.md)
- [Background Article Exports](./reference/background-exports.md)
- [Comprehensive Code Review — 2026-09-08](./reviews/2026-09-08-code-review.md)
- [R01–R21 Remediation and Remaining Assessment — 2026-09-08](./reviews/2026-09-08-remediation.md)
- [Follow-up Implementation and Current Assessment — 2026-09-08](./reviews/2026-09-08-follow-up.md)
- [Renewed Code and Maintainability Review — 2026-09-08](./reviews/2026-09-08-maintainability-review.md)
- [CR01–CR14 Implementation and Assessment — 2026-09-08](./reviews/2026-09-08-maintainability-remediation.md)
- [Runtime, Processing and Retention Hardening — 2026-09-11](./reviews/2026-09-11-hardening-implementation.md)
- [Named AI Providers and MCP Groundwork — 2026-09-11](./reviews/2026-09-11-ai-provider-expansion.md)
- [AI Implementation Review — 2026-09-12](./reviews/2026-09-12-ai-implementation-review.md)
- [AI Hardening Implementation Assessment — 2026-09-12](./reviews/2026-09-12-ai-hardening-assessment.md)
- [AI Resilience and Code Review — 2026-09-12](./reviews/2026-09-12-ai-resilience-review.md)
- [Team Workflows and Article Chatbot Proposal — 2026-09-12](./reviews/2026-09-12-team-and-chatbot-proposal.md)
- [Enterprise Workflows and Comprehensive Quality Review — 2026-09-12](./reviews/2026-09-12-enterprise-quality-review.md)
- [Auth, RBAC, and Token Scopes](./reference/auth-rbac.md)
- [Access Governance and Data Policy](./reference/access-governance.md)
- [Backend API Reference](./reference/api.md)
- [OpenAPI Schema](./reference/openapi.json)
- [Release Process](./reference/release-process.md)
- [2.1.0 Source Candidate and Upgrade Notes](./releases/2.1.0.md)
- [Backend Runtime Inventory](./reference/backend-runtime-dependencies.txt)
- [Frontend Runtime Inventory](./reference/frontend-runtime-dependencies.txt)
- [Backend Runtime Package Metadata](./reference/backend-runtime-package-metadata.json)
- [Frontend Runtime Package Metadata](./reference/frontend-runtime-package-metadata.json)
- [Data Models and Contracts](./reference/data-models.md)
- [Frontend Reference](./reference/frontend.md)
- [Ingestion and Processing Pipeline](./reference/pipeline.md)
- [Typed Feed Worker Boundaries](./reference/worker-pipeline-boundaries.md)
- [Intelligence Automation and SIEM Webhooks](./pages/intelligence-automation.md)
- [External Execution Tracking and Policy Acknowledgements](./pages/automation-execution.md)
- [Team-owned Integrations and Receiver Credentials](./pages/team-integrations.md)
- [OpenSearch Hunt Connector and Recovery](./pages/opensearch-connector.md)
- [Same-indicator Webhook Conditions](./pages/indicator-conditions.md)
- [Reviewed Intelligence Publications](./pages/reviewed-publications.md)
- [AI Quality Evaluation and Long-article Coverage](./pages/ai-quality-and-coverage.md)
- [Integration Event and Delivery Platform ADR](./architecture/0001-integration-event-delivery-platform.md)
- [Bounded AI Report Generation ADR](./architecture/0002-bounded-ai-report-generation.md)
- [Operations, Investigations, Alerting V2, and IAM Hardening ADR](./architecture/0003-operations-investigations-alerting-iam.md)
- [Access Governance and Workspace Policy ADR](./architecture/0004-access-governance-and-workspace-policy.md)
- [Policy-Driven Data Lifecycle Management ADR](./architecture/0005-data-lifecycle-management.md)
- [AI Provider Profiles and Read-only MCP Boundary ADR](./architecture/0006-ai-provider-profiles-and-mcp-boundary.md)
- [Delegated MCP Authorization ADR](./architecture/0007-delegated-mcp-authorization.md)
- [Bounded Research and Explicit MCP Report Commands ADR](./architecture/0009-ai-research-and-mcp-commands.md)
- [Bundled OFL Text](./licenses/OFL-1.1.txt)
- [Bundled MIT Text](./licenses/MIT.txt)
- [Bundled BSD-2-Clause Text](./licenses/BSD-2-Clause.txt)
- [Bundled BSD-3-Clause Text](./licenses/BSD-3-Clause.txt)
- [Bundled ISC Text](./licenses/ISC.txt)
- [Bundled MPL-2.0 Text](./licenses/MPL-2.0.txt)
- [Bundled Unlicense Text](./licenses/Unlicense.txt)
- [Bundled LGPL Text](./licenses/LGPL-3.0.txt)
- [Bundled GPL Text](./licenses/GPL-3.0.txt)

## Page Guides

- [Dashboard](./pages/dashboard.md)
- [Alerts](./pages/alerts.md)
- [Investigations](./pages/investigations.md)
- [Named team workspaces](./pages/teams.md)
- [Feeds](./pages/feeds.md)
- [Export](./pages/export.md)
- [Reporting](./pages/reporting.md)
- [Stats](./pages/stats.md)
- [Settings](./pages/settings.md) including access governance, integrations,
  tagging, tokens, users, and audit logs
- [AI](./pages/ai.md)
- [Research assistant](./pages/research.md)
- [MCP research access and report drafts](./pages/mcp.md)
- [AI workflow and provider recovery](./pages/ai-workflow-recovery.md)
- [Database privileges and upgrades](./pages/database-privileges.md)
- [Runtime resource and database budgets](./pages/runtime-budgets.md)
- [Processing operator workflow](./pages/processing.md)
- [Processing recovery contracts and budgets](./pages/processing-recovery.md)
- [Processing freshness and pressure history](./pages/processing-freshness.md)
- [Incremental history cleanup](./pages/incremental-retention.md)
- [Architecture and lifecycle test contracts](./development/lifecycle-contracts.md)
- [PostgreSQL Backup and Recovery](./pages/operations.md)
