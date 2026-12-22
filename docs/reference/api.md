# Backend API Reference

This file is generated from the live FastAPI OpenAPI schema. Do not edit it by hand.

## Published Contract

- Schema version: `2.3.1`
- OpenAPI contract anchor: `openapi-sha256:c65a03c05508313f2270f873a9d1a9f9274651aa8532f14644460a57dca90b66`
- API service base path: `/v1`
- Web proxy base path: `/api/v1`
- Bundled web proxy publishes only `/api/v1/*` plus `/api/openapi.json`.
- Any unversioned backend-service compatibility aliases are excluded from the published schema and shipped browser/runtime contract.
- Machine-readable OpenAPI schema on the API service: `/openapi.json`
- Machine-readable OpenAPI schema through the web proxy: `/api/openapi.json`

## Security Schemes

- `ApiTokenBearer`: `http` - Use a scoped personal API token or a `tlsa_` service-account token in the `Authorization: Bearer <token>` header. Service-account tokens are accepted only from this header and only on explicitly supported data-plane routes. Browser sign-in at `/v1/auth/login` creates a cookie session and returns only session-cookie metadata; bearer auth requires a dedicated API token.
- `SessionCookieAuth`: `apiKey` - HttpOnly browser session cookie established by `/v1/auth/login`, mirrored through the web proxy at `/api/v1/auth/login`. Cookie-authenticated mutating requests must also send the CSRF header.

## Error Diagnostics

Error responses retain FastAPI's top-level `detail` field for compatibility and also include an `error` object with a stable category in `code`, a display-safe `message`, the HTTP `status`, a `retryable` hint, and a correlation `request_id`. The same correlation value is returned in the `X-Request-ID` response header and can be used to locate the server-side log entry. Validation responses do not echo submitted input values.

## Mcp

### `POST /v1/mcp`
- Summary: MCP endpoint using explicit read and optional report-command consent
- Auth: ApiTokenBearer
- Token scopes: `read:mcp`
- Request body: `application/json` -> object
- Responses: `200` `application/json` -> object, `202`, `400` `application/json` -> object, `401` `application/json` -> object, `403` `application/json` -> object, `404` `application/json` -> object, `405` `application/json` -> object, `406` `application/json` -> object, `413` `application/json` -> object, `415` `application/json` -> object, `429` `application/json` -> object, `500` `application/json` -> object, `503` `application/json` -> object, `504` `application/json` -> object

## Mcp Authorization

### `POST /v1/mcp/oauth/authorize`
- Summary: Authorize Mcp Client
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:tokens`, `read:mcp`, `read:items`
- Request body: `application/json` -> OAuthConsent
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/mcp/oauth/clients`
- Summary: List Mcp Oauth Clients
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:tokens`
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/mcp/oauth/clients`
- Summary: Register Mcp Oauth Client
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:tokens`
- Request body: `application/json` -> OAuthClientCreate
- Responses: `201` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/mcp/oauth/clients/{client_id}`
- Summary: Revoke Mcp Oauth Client
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:tokens`
- Parameters:
  - `client_id` (path, required): string
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/mcp/oauth/consent-preview`
- Summary: Preview Mcp Consent
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:mcp`, `read:items`
- Request body: `application/json` -> OAuthAuthorization
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/mcp/oauth/token`
- Summary: Exchange Mcp Authorization Code
- Auth: none
- Responses: `200` `application/json` -> unspecified

## Mcp Authorization Discovery

### `GET /.well-known/oauth-authorization-server`
- Summary: Mcp Authorization Metadata
- Auth: none
- Responses: `200` `application/json` -> unspecified
### `GET /.well-known/oauth-protected-resource/api/v1/mcp`
- Summary: Mcp Protected Resource Metadata
- Auth: none
- Responses: `200` `application/json` -> unspecified

## Access Reviews

### `GET /v1/iam/access-reviews`
- Summary: Get Access Review Campaigns
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:access_reviews`
- Parameters:
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
  - `status` (query, optional): Status
- Responses: `200` `application/json` -> AccessReviewCampaignListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/access-reviews`
- Summary: Post Access Review Campaign
- Auth: SessionCookieAuth
- Parameters:
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> AccessReviewCampaignCreate
- Responses: `201` `application/json` -> AccessReviewCampaignResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/access-reviews/{campaign_id}`
- Summary: Get Access Review Campaign
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:access_reviews`
- Parameters:
  - `campaign_id` (path, required): string
- Responses: `200` `application/json` -> AccessReviewCampaignResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/access-reviews/{campaign_id}/apply/complete`
- Summary: Post Access Review Apply Complete
- Auth: SessionCookieAuth
- Parameters:
  - `campaign_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> AccessReviewBeginApplyRequest
- Responses: `200` `application/json` -> AccessReviewCampaignResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/access-reviews/{campaign_id}/apply/items/{item_id}`
- Summary: Post Access Review Apply Item
- Auth: SessionCookieAuth
- Parameters:
  - `campaign_id` (path, required): string
  - `item_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> AccessReviewApplyItemRequest
- Responses: `200` `application/json` -> AccessReviewApplyReceiptResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/access-reviews/{campaign_id}/apply/items/{item_id}/resolve`
- Summary: Post Access Review Resolve Item
- Auth: SessionCookieAuth
- Parameters:
  - `campaign_id` (path, required): string
  - `item_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> AccessReviewResolveItemRequest
- Responses: `200` `application/json` -> AccessReviewApplyReceiptResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/access-reviews/{campaign_id}/apply/start`
- Summary: Post Access Review Apply Start
- Auth: SessionCookieAuth
- Parameters:
  - `campaign_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> AccessReviewBeginApplyRequest
- Responses: `200` `application/json` -> AccessReviewCampaignResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/access-reviews/{campaign_id}/cancel`
- Summary: Post Access Review Cancel
- Auth: SessionCookieAuth
- Parameters:
  - `campaign_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> AccessReviewTransitionRequest
- Responses: `200` `application/json` -> AccessReviewCampaignResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/access-reviews/{campaign_id}/close`
- Summary: Post Access Review Close
- Auth: SessionCookieAuth
- Parameters:
  - `campaign_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> AccessReviewTransitionRequest
- Responses: `200` `application/json` -> AccessReviewCampaignResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/access-reviews/{campaign_id}/decisions`
- Summary: Post Access Review Decisions
- Auth: SessionCookieAuth
- Parameters:
  - `campaign_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> AccessReviewDecisionBatchRequest
- Responses: `200` `application/json` -> AccessReviewCampaignResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/access-reviews/{campaign_id}/items`
- Summary: Get Access Review Items
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:access_reviews`
- Parameters:
  - `campaign_id` (path, required): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
  - `item_type` (query, optional): Item Type
  - `principal_type` (query, optional): Principal Type
  - `decision` (query, optional): Decision
  - `apply_outcome` (query, optional): Apply Outcome
- Responses: `200` `application/json` -> AccessReviewItemListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Action Approvals

### `GET /v1/iam/action-approvals`
- Summary: Get Action Approvals
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:approvals`
- Parameters:
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
  - `action_type` (query, optional): Action Type
  - `stored_status` (query, optional): Stored Status
  - `requester_user_id` (query, optional): Requester User Id
- Responses: `200` `application/json` -> ActionApprovalListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/action-approvals`
- Summary: Post Action Approval
- Auth: SessionCookieAuth
- Parameters:
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> ActionApprovalCreateRequest
- Responses: `201` `application/json` -> ActionApprovalResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/action-approvals/actions`
- Summary: Get Action Catalog
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:approvals`
- Responses: `200` `application/json` -> array[ActionDefinitionResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/action-approvals/{approval_id}`
- Summary: Get Action Approval
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:approvals`
- Parameters:
  - `approval_id` (path, required): string
- Responses: `200` `application/json` -> ActionApprovalResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/action-approvals/{approval_id}/cancel`
- Summary: Post Action Approval Cancel
- Auth: SessionCookieAuth
- Parameters:
  - `approval_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> ActionApprovalCancelRequest
- Responses: `200` `application/json` -> ActionApprovalResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/action-approvals/{approval_id}/decision`
- Summary: Post Action Approval Decision
- Auth: SessionCookieAuth
- Parameters:
  - `approval_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> ActionApprovalDecisionRequest
- Responses: `200` `application/json` -> ActionApprovalResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/action-approvals/{approval_id}/execute`
- Summary: Post Action Approval Execute
- Auth: SessionCookieAuth
- Parameters:
  - `approval_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> ActionApprovalExecuteRequest
- Responses: `200` `application/json` -> ActionApprovalExecutionResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/action-approvals/{approval_id}/receipt`
- Summary: Get Action Receipt
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:approvals`
- Parameters:
  - `approval_id` (path, required): string
- Responses: `200` `application/json` -> ActionExecutionReceiptResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Ai

### `POST /v1/ai/articles/{item_id}/continue`
- Summary: Continue Article Extraction
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`, `read:items`
- Parameters:
  - `item_id` (path, required): string
- Request body: `application/json` -> ContinuationRequest
- Responses: `202` `application/json` -> ContinuationResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/ai/daily-brief/backfill`
- Summary: Queue Daily Brief Backfill
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Request body: `application/json` -> AIDailyBriefBackfillRequest
- Responses: `200` `application/json` -> AIDailyBriefBackfillResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/ai/daily-brief/generate`
- Summary: Generate Daily Brief
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Responses: `200` `application/json` -> AIDailyBriefResponse, `202` `application/json` -> AIWorkflowDeferredResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/daily-brief/latest`
- Summary: Get Latest Daily Brief
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Responses: `200` `application/json` -> AIDailyBriefResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/ai/daily-brief/queue`
- Summary: Queue Daily Brief
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Responses: `200` `application/json` -> AIQueuedTaskResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/daily-briefs`
- Summary: List Daily Briefs
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Parameters:
  - `limit` (query, optional): Limit
- Responses: `200` `application/json` -> array[AIDailyBriefResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/daily-briefs/{brief_id}/sources`
- Summary: List Daily Brief Sources
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Parameters:
  - `brief_id` (path, required): string
  - `included` (query, optional): Included
  - `limit` (query, optional): integer
- Responses: `200` `application/json` -> array[AIDailyBriefSourceItemResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/ops/live`
- Summary: Get Ai Ops Live
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Responses: `200` `application/json` -> AILiveStatusResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/ops/manual-actions`
- Summary: List Ai Ops Manual Actions
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Parameters:
  - `limit` (query, optional): integer
- Responses: `200` `application/json` -> array[AIAuditEntryResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/ops/overview`
- Summary: Get Ai Ops Overview
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Parameters:
  - `days` (query, optional): integer
- Responses: `200` `application/json` -> AIOpsOverviewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/ops/prompt-history`
- Summary: List Ai Ops Prompt History
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Parameters:
  - `limit` (query, optional): integer
- Responses: `200` `application/json` -> array[AIAuditEntryResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/ops/providers`
- Summary: Get Ai Provider Usage
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Parameters:
  - `days` (query, optional): integer
  - `limit` (query, optional): integer
  - `offset` (query, optional): integer
- Responses: `200` `application/json` -> AIProviderUsageResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/ops/runs`
- Summary: List Ai Ops Runs
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Parameters:
  - `limit` (query, optional): integer
  - `offset` (query, optional): integer
  - `days` (query, optional): Days
  - `task_type` (query, optional): Task Type
  - `status` (query, optional): Status
  - `trigger_source` (query, optional): Trigger Source
  - `model` (query, optional): Model
  - `parent_run_id` (query, optional): Parent Run Id
  - `only_failures` (query, optional): boolean
- Responses: `200` `application/json` -> AITaskRunListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/ops/runs/{run_id}`
- Summary: Get Ai Ops Run Detail
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Parameters:
  - `run_id` (path, required): string
- Responses: `200` `application/json` -> AITaskRunDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/ai/ops/runs/{run_id}/cancel`
- Summary: Cancel Ai Ops Run
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Parameters:
  - `run_id` (path, required): string
- Responses: `200` `application/json` -> AITaskRunResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/ops/statistics`
- Summary: Get Ai Statistics
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Parameters:
  - `days` (query, optional): integer
- Responses: `200` `application/json` -> AIStatisticsResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/provider-routing`
- Summary: Get Ai Provider Routing
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Responses: `200` `application/json` -> AIProviderRoutingResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/ai/provider-routing`
- Summary: Update Ai Provider Routing
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Request body: `application/json` -> AIProviderRoutingUpdate
- Responses: `200` `application/json` -> AIProviderRoutingResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/providers`
- Summary: List Ai Providers
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Parameters:
  - `limit` (query, optional): integer
  - `offset` (query, optional): integer
  - `search` (query, optional): string
- Responses: `200` `application/json` -> AIProviderListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/ai/providers`
- Summary: Create Ai Provider
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Request body: `application/json` -> AIProviderCreate
- Responses: `201` `application/json` -> AIProviderResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/ai/providers/{provider_id}`
- Summary: Delete Ai Provider
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Parameters:
  - `provider_id` (path, required): string
  - `version` (query, required): integer
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/providers/{provider_id}`
- Summary: Get Ai Provider
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Parameters:
  - `provider_id` (path, required): string
- Responses: `200` `application/json` -> AIProviderResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/ai/providers/{provider_id}`
- Summary: Update Ai Provider
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Parameters:
  - `provider_id` (path, required): string
- Request body: `application/json` -> AIProviderUpdate
- Responses: `200` `application/json` -> AIProviderResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/providers/{provider_id}/qualifications`
- Summary: List Provider Qualifications
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Parameters:
  - `provider_id` (path, required): string
- Responses: `200` `application/json` -> array[QualificationResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/ai/providers/{provider_id}/qualifications`
- Summary: Queue Provider Qualification
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Parameters:
  - `provider_id` (path, required): string
- Request body: `application/json` -> QualificationRequest
- Responses: `202` `application/json` -> QualificationResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/ai/providers/{provider_id}/test-connection`
- Summary: Test Ai Provider Connection
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Parameters:
  - `provider_id` (path, required): string
- Request body: `application/json` -> AIProviderTestConnectionRequest
- Responses: `200` `application/json` -> AITestConnectionResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/quota-groups`
- Summary: List Ai Quota Groups
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Parameters:
  - `limit` (query, optional): integer
  - `offset` (query, optional): integer
- Responses: `200` `application/json` -> AIQuotaGroupPage, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/ai/quota-groups`
- Summary: Create Ai Quota Group
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Request body: `application/json` -> AIQuotaGroupCreate
- Responses: `201` `application/json` -> AIQuotaGroupResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/ai/quota-groups/{group_id}`
- Summary: Update Ai Quota Group
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Parameters:
  - `group_id` (path, required): string
- Request body: `application/json` -> AIQuotaGroupUpdate
- Responses: `200` `application/json` -> AIQuotaGroupResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/quota-groups/{group_id}/utilization`
- Summary: Get Ai Quota Utilization
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Parameters:
  - `group_id` (path, required): string
- Responses: `200` `application/json` -> AIQuotaUtilization, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/ai/reprocess`
- Summary: Reprocess Ai For Recent Items
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Request body: `application/json` -> AIReprocessRequest
- Responses: `200` `application/json` -> AIReprocessResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/settings`
- Summary: Get Ai Settings
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Responses: `200` `application/json` -> AISettingsResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/ai/settings`
- Summary: Update Ai Settings
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Request body: `application/json` -> AISettingsUpdate
- Responses: `200` `application/json` -> AISettingsResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/ai/test-connection`
- Summary: Test Ai Connection
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Responses: `200` `application/json` -> AITestConnectionResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/ai/usage`
- Summary: Get Ai Usage
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Responses: `200` `application/json` -> AIUsageSummaryResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Alerts

### `GET /v1/alerts`
- Summary: List Alert Interests
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:alerts`
- Parameters:
  - `include_disabled` (query, optional): boolean
  - `team_id` (query, optional): Team Id
  - `queue_scope` (query, optional): string ('all', 'personal', 'team')
- Responses: `200` `application/json` -> array[AlertInterestResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/alerts`
- Summary: Create Alert Interest
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:alerts`
- Request body: `application/json` -> AlertInterestCreate
- Responses: `201` `application/json` -> AlertInterestResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/alerts/matches`
- Summary: List Alert Matches
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:alerts`, `read:items`
- Parameters:
  - `q` (query, optional): Q
  - `alert_ids` (query, optional): Alert Ids
  - `categories` (query, optional): Categories
  - `include_disabled` (query, optional): boolean
  - `is_starred` (query, optional): Is Starred
  - `is_read` (query, optional): Is Read
  - `since` (query, optional): Since
  - `until` (query, optional): Until
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
  - `sort` (query, optional): string
- Responses: `200` `application/json` -> AlertMatchListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/alerts/occurrences`
- Summary: Get Alert Occurrences
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:alerts`, `read:items`
- Parameters:
  - `lifecycle_states` (query, optional): array[string]
  - `severities` (query, optional): array[string]
  - `alert_interest_id` (query, optional): Alert Interest Id
  - `suppressed` (query, optional): Suppressed
  - `snoozed` (query, optional): Snoozed
  - `team_id` (query, optional): Team Id
  - `queue_scope` (query, optional): string ('all', 'personal', 'team')
  - `assignee_user_id` (query, optional): Assignee User Id
  - `unassigned` (query, optional): boolean
  - `overdue` (query, optional): boolean
  - `escalated` (query, optional): boolean
  - `since` (query, optional): Since
  - `until` (query, optional): Until
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> AlertOccurrenceListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/alerts/occurrences/bulk/acknowledge`
- Summary: Bulk Acknowledge Alert Occurrences
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:alerts`, `read:items`
- Request body: `application/json` -> AlertOccurrenceBulkUpdate
- Responses: `200` `application/json` -> AlertOccurrenceBulkResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/alerts/occurrences/bulk/close`
- Summary: Bulk Close Alert Occurrences
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:alerts`, `read:items`
- Request body: `application/json` -> AlertOccurrenceBulkUpdate
- Responses: `200` `application/json` -> AlertOccurrenceBulkResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/alerts/occurrences/evaluations`
- Summary: Get Alert Evaluations
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:alerts`
- Parameters:
  - `states` (query, optional): array[string]
  - `sources` (query, optional): array[string]
  - `item_id` (query, optional): Item Id
  - `needs_attention` (query, optional): boolean
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> AlertEvaluationRequestListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/alerts/occurrences/evaluations/{request_id}`
- Summary: Get Alert Evaluation Detail
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:alerts`
- Parameters:
  - `request_id` (path, required): string
- Responses: `200` `application/json` -> AlertEvaluationRequestResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/alerts/occurrences/evaluations/{request_id}/activity`
- Summary: Get Alert Evaluation Activity
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:alerts`
- Parameters:
  - `request_id` (path, required): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> AlertEvaluationActivityListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/alerts/occurrences/evaluations/{request_id}/replay`
- Summary: Replay Alert Evaluation
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:alerts`
- Parameters:
  - `request_id` (path, required): string
- Request body: `application/json` -> AlertEvaluationReplayRequest
- Responses: `202` `application/json` -> AlertEvaluationReplayResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/alerts/occurrences/metrics`
- Summary: Get Alert Occurrence Metrics
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:alerts`
- Parameters:
  - `team_id` (query, optional): Team Id
  - `since` (query, optional): Since
  - `until` (query, optional): Until
  - `severities` (query, optional): array[string]
  - `lifecycle_states` (query, optional): array[string]
  - `suppressed` (query, optional): Suppressed
  - `limit` (query, optional): integer
- Responses: `200` `application/json` -> AlertOccurrenceMetricListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/alerts/occurrences/reconciliation/apply`
- Summary: Apply Alert Occurrence Backfill
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:alerts`, `read:items`
- Request body: `application/json` -> AlertBackfillApplyRequest
- Responses: `202` `application/json` -> AlertBackfillApplyResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/alerts/occurrences/reconciliation/preview`
- Summary: Preview Alert Occurrence Backfill
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:alerts`, `read:items`
- Request body: `application/json` -> AlertBackfillRequest
- Responses: `200` `application/json` -> AlertBackfillPreviewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/alerts/occurrences/{occurrence_id}`
- Summary: Get Alert Occurrence Detail
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:alerts`, `read:items`
- Parameters:
  - `occurrence_id` (path, required): string
- Responses: `200` `application/json` -> AlertOccurrenceResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/alerts/occurrences/{occurrence_id}/activity`
- Summary: Get Alert Occurrence Activity
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:alerts`
- Parameters:
  - `occurrence_id` (path, required): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> AlertOccurrenceActivityListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/alerts/occurrences/{occurrence_id}/assignment`
- Summary: Patch Alert Assignment
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:alerts`, `write:teams`, `read:items`
- Parameters:
  - `occurrence_id` (path, required): string
- Request body: `application/json` -> AssignmentRequest
- Responses: `200` `application/json` -> AlertOccurrenceResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/alerts/occurrences/{occurrence_id}/deadline`
- Summary: Patch Alert Deadline
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:alerts`, `write:teams`, `read:items`
- Parameters:
  - `occurrence_id` (path, required): string
- Request body: `application/json` -> DeadlineRequest
- Responses: `200` `application/json` -> AlertOccurrenceResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/alerts/occurrences/{occurrence_id}/lifecycle`
- Summary: Patch Alert Occurrence Lifecycle
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:alerts`, `read:items`
- Parameters:
  - `occurrence_id` (path, required): string
- Request body: `application/json` -> AlertOccurrenceLifecycleUpdate
- Responses: `200` `application/json` -> AlertOccurrenceResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/alerts/occurrences/{occurrence_id}/snooze`
- Summary: Patch Alert Occurrence Snooze
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:alerts`, `read:items`
- Parameters:
  - `occurrence_id` (path, required): string
- Request body: `application/json` -> AlertOccurrenceSnoozeUpdate
- Responses: `200` `application/json` -> AlertOccurrenceResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/alerts/preview`
- Summary: Preview Alert Interest
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:alerts`, `read:items`
- Request body: `application/json` -> AlertInterestPreviewRequest
- Responses: `200` `application/json` -> AlertMatchListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/alerts/{alert_id}`
- Summary: Delete Alert Interest
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:alerts`
- Parameters:
  - `alert_id` (path, required): string
  - `expected_revision` (query, optional): Expected Revision
  - `expected_row_version` (query, optional): Expected Row Version
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/alerts/{alert_id}`
- Summary: Update Alert Interest
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:alerts`
- Parameters:
  - `alert_id` (path, required): string
- Request body: `application/json` -> AlertInterestUpdate
- Responses: `200` `application/json` -> AlertInterestResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Audit

### `GET /v1/audit-logs`
- Summary: List Audit Logs
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:audit`
- Parameters:
  - `action` (query, optional): Action
  - `actor_user_id` (query, optional): Actor User Id
  - `actor_principal_type` (query, optional): Actor Principal Type
  - `actor_principal_id` (query, optional): Actor Principal Id
  - `credential_kind` (query, optional): Credential Kind
  - `credential_id` (query, optional): Credential Id
  - `elevation_id` (query, optional): Elevation Id
  - `approval_id` (query, optional): Approval Id
  - `execution_receipt_id` (query, optional): Execution Receipt Id
  - `resource_type` (query, optional): Resource Type
  - `resource_id` (query, optional): Resource Id
  - `request_id` (query, optional): Request Id
  - `source_ip` (query, optional): Source Ip
  - `success` (query, optional): Success
  - `created_from` (query, optional): Created From
  - `created_to` (query, optional): Created To
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> AuditLogListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/audit-logs/export`
- Summary: Export Audit Logs
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:audit`
- Parameters:
  - `action` (query, optional): Action
  - `actor_user_id` (query, optional): Actor User Id
  - `actor_principal_type` (query, optional): Actor Principal Type
  - `actor_principal_id` (query, optional): Actor Principal Id
  - `credential_kind` (query, optional): Credential Kind
  - `credential_id` (query, optional): Credential Id
  - `elevation_id` (query, optional): Elevation Id
  - `approval_id` (query, optional): Approval Id
  - `execution_receipt_id` (query, optional): Execution Receipt Id
  - `resource_type` (query, optional): Resource Type
  - `resource_id` (query, optional): Resource Id
  - `request_id` (query, optional): Request Id
  - `source_ip` (query, optional): Source Ip
  - `success` (query, optional): Success
  - `created_from` (query, optional): Created From
  - `created_to` (query, optional): Created To
  - `limit` (query, optional): integer
- Responses: `200` `application/json` -> AuditLogExportResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Auth

### `POST /v1/auth/change-password`
- Summary: Change Password
- Auth: ApiTokenBearer or SessionCookieAuth
- Request body: `application/json` -> ChangePasswordRequest
- Responses: `200` `application/json` -> ChangePasswordResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/auth/login`
- Summary: Login
- Auth: none
- Request body: `application/json` -> LoginRequest
- Responses: `200` `application/json` -> TokenResponse, `422` `application/json` -> ApiErrorResponse
### `POST /v1/auth/logout`
- Summary: Logout
- Auth: none
- Responses: `200` `application/json` -> unspecified
### `GET /v1/auth/me`
- Summary: Me
- Auth: ApiTokenBearer or SessionCookieAuth
- Responses: `200` `application/json` -> CurrentUserResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/auth/mfa/verify`
- Summary: Verify Mfa Login
- Auth: none
- Request body: `application/json` -> MFALoginVerifyRequest
- Responses: `200` `application/json` -> TokenResponse, `422` `application/json` -> ApiErrorResponse
### `DELETE /v1/auth/oidc/access-policy`
- Summary: Remove Oidc Access Policy
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Parameters:
  - `expected_revision` (query, required): integer
- Responses: `200` `application/json` -> OIDCAccessPolicyStateResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/auth/oidc/access-policy`
- Summary: Get Oidc Access Policy
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:iam`
- Responses: `200` `application/json` -> OIDCAccessPolicyStateResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/auth/oidc/access-policy`
- Summary: Post Oidc Access Policy
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Request body: `application/json` -> OIDCAccessPolicyCreateRequest
- Responses: `201` `application/json` -> OIDCAccessPolicyStateResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/auth/oidc/access-policy`
- Summary: Put Oidc Access Policy
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Request body: `application/json` -> OIDCAccessPolicyUpdateRequest
- Responses: `200` `application/json` -> OIDCAccessPolicyStateResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/auth/oidc/access-policy/mapping-sets`
- Summary: Post Oidc Mapping Set
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Request body: `application/json` -> OIDCClaimMappingSetCreateRequest
- Responses: `201` `application/json` -> OIDCAccessPolicyStateResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/auth/oidc/access-policy/mapping-sets/{mapping_set_id}`
- Summary: Remove Oidc Mapping Set
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Parameters:
  - `mapping_set_id` (path, required): string
  - `expected_revision` (query, required): integer
- Responses: `200` `application/json` -> OIDCAccessPolicyStateResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/auth/oidc/access-policy/mapping-sets/{mapping_set_id}`
- Summary: Put Oidc Mapping Set
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Parameters:
  - `mapping_set_id` (path, required): string
- Request body: `application/json` -> OIDCClaimMappingSetUpdateRequest
- Responses: `200` `application/json` -> OIDCAccessPolicyStateResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/auth/oidc/account`
- Summary: Unlink Oidc Account
- Auth: ApiTokenBearer or SessionCookieAuth
- Request body: `application/json` -> OIDCUnlinkRequest
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/auth/oidc/account`
- Summary: Oidc Account Status
- Auth: ApiTokenBearer or SessionCookieAuth
- Responses: `200` `application/json` -> OIDCAccountStatusResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/auth/oidc/callback`
- Summary: Oidc Callback
- Auth: none
- Parameters:
  - `state` (query, optional): State
  - `code` (query, optional): Code
  - `error` (query, optional): Error
- Responses: `302`, `422` `application/json` -> ApiErrorResponse
### `POST /v1/auth/oidc/link`
- Summary: Start Oidc Link
- Auth: ApiTokenBearer or SessionCookieAuth
- Request body: `application/json` -> Payload
- Responses: `200` `application/json` -> OIDCStartResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/auth/oidc/login`
- Summary: Start Oidc Login
- Auth: none
- Responses: `200` `application/json` -> unspecified
### `GET /v1/auth/oidc/provider`
- Summary: Get Oidc Provider
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:users`
- Responses: `200` `application/json` -> OIDCProviderResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/auth/oidc/provider`
- Summary: Update Oidc Provider
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:users`
- Request body: `application/json` -> OIDCProviderUpdateRequest
- Responses: `200` `application/json` -> OIDCProviderResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/auth/oidc/provider/test`
- Summary: Test Configured Oidc Provider
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:users`
- Responses: `200` `application/json` -> OIDCProviderTestResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/auth/oidc/reauth`
- Summary: Start Oidc Reauthentication
- Auth: ApiTokenBearer or SessionCookieAuth
- Responses: `200` `application/json` -> OIDCReauthenticationStartResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/auth/oidc/settings`
- Summary: Public Oidc Settings
- Auth: none
- Responses: `200` `application/json` -> OIDCPublicSettingsResponse
### `POST /v1/auth/passkeys/login`
- Summary: Complete Passkey Login
- Auth: none
- Request body: `application/json` -> PasskeyAssertion
- Responses: `200` `application/json` -> TokenResponse, `422` `application/json` -> ApiErrorResponse
### `POST /v1/auth/passkeys/login/options`
- Summary: Begin Passkey Login
- Auth: none
- Responses: `200` `application/json` -> Response Begin Passkey Login V1 Auth Passkeys Login Options Post
### `POST /v1/auth/register`
- Summary: Register
- Auth: none
- Request body: `application/json` -> RegisterRequest
- Responses: `200` `application/json` -> UserResponse, `422` `application/json` -> ApiErrorResponse
### `GET /v1/auth/registration-settings`
- Summary: Registration Settings
- Auth: none
- Responses: `200` `application/json` -> RegistrationSettingsResponse
### `DELETE /v1/auth/security/mfa`
- Summary: Remove Totp
- Auth: ApiTokenBearer or SessionCookieAuth
- Request body: `application/json` -> TOTPSensitiveActionRequest
- Responses: `200` `application/json` -> TOTPDisableResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/auth/security/mfa`
- Summary: Get Mfa Status
- Auth: ApiTokenBearer or SessionCookieAuth
- Responses: `200` `application/json` -> TOTPStatusResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/auth/security/mfa/confirm`
- Summary: Confirm Totp
- Auth: ApiTokenBearer or SessionCookieAuth
- Request body: `application/json` -> TOTPConfirmRequest
- Responses: `200` `application/json` -> TOTPRecoveryCodesResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/auth/security/mfa/enroll`
- Summary: Enroll Totp
- Auth: ApiTokenBearer or SessionCookieAuth
- Request body: `application/json` -> TOTPEnrollmentStartRequest
- Responses: `200` `application/json` -> TOTPEnrollmentStartResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/auth/security/mfa/enrollment`
- Summary: Cancel Totp Enrollment
- Auth: ApiTokenBearer or SessionCookieAuth
- Responses: `200` `application/json` -> TOTPEnrollmentCancelResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/auth/security/mfa/recovery-codes`
- Summary: Replace Recovery Codes
- Auth: ApiTokenBearer or SessionCookieAuth
- Request body: `application/json` -> TOTPSensitiveActionRequest
- Responses: `200` `application/json` -> TOTPRecoveryCodesResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/auth/security/passkeys`
- Summary: List Passkeys
- Auth: ApiTokenBearer or SessionCookieAuth
- Responses: `200` `application/json` -> PasskeyInventory, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/auth/security/passkeys/enroll`
- Summary: Complete Passkey Enrollment
- Auth: ApiTokenBearer or SessionCookieAuth
- Request body: `application/json` -> PasskeyEnrollment
- Responses: `200` `application/json` -> PasskeySummary, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/auth/security/passkeys/enroll/options`
- Summary: Begin Passkey Enrollment
- Auth: ApiTokenBearer or SessionCookieAuth
- Request body: `application/json` -> PasskeyProof
- Responses: `200` `application/json` -> Response Begin Passkey Enrollment V1 Auth Security Passkeys Enroll Options Post, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/auth/security/passkeys/{key_id}`
- Summary: Remove Passkey
- Auth: ApiTokenBearer or SessionCookieAuth
- Parameters:
  - `key_id` (path, required): string
- Request body: `application/json` -> PasskeyProof
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/auth/security/reauthenticate`
- Summary: Reauthenticate Local Session
- Auth: ApiTokenBearer or SessionCookieAuth
- Request body: `application/json` -> RecentAuthenticationRequest
- Responses: `200` `application/json` -> RecentAuthenticationResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/auth/security/sessions`
- Summary: List Sessions
- Auth: ApiTokenBearer or SessionCookieAuth
- Responses: `200` `application/json` -> AuthSessionListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/auth/security/sessions/revoke-others`
- Summary: Revoke Other Sessions
- Auth: ApiTokenBearer or SessionCookieAuth
- Responses: `200` `application/json` -> SessionBulkRevocationResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/auth/security/sessions/{session_id}`
- Summary: Revoke Session
- Auth: ApiTokenBearer or SessionCookieAuth
- Parameters:
  - `session_id` (path, required): string
- Responses: `200` `application/json` -> SessionRevocationResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Data Lifecycle

### `GET /v1/operations/lifecycle`
- Summary: Get Lifecycle Overview
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:operations`
- Responses: `200` `application/json` -> LifecycleOverviewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/operations/lifecycle/policies/{target_key}`
- Summary: Put Lifecycle Policy
- Auth: SessionCookieAuth
- Parameters:
  - `target_key` (path, required): string ('article_content', 'audit_logs', 'action_approval_history', 'ai_task_history', 'ai_usage_history', 'tag_feedback_history', 'integration_run_history', 'inactive_auth_sessions', 'system_health_samples', 'integration_delivery_history', 'integration_event_history', 'integration_metrics', 'closed_alert_history', 'alert_activity_history', 'alert_evaluation_history', 'alert_metrics')
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> LifecyclePolicyUpdateRequest
- Responses: `200` `application/json` -> LifecyclePolicyResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/operations/lifecycle/preview`
- Summary: Post Lifecycle Preview
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:operations`
- Request body: `application/json` -> LifecyclePreviewRequest
- Responses: `200` `application/json` -> LifecyclePreviewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/operations/lifecycle/runs`
- Summary: Get Lifecycle Runs
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:operations`
- Parameters:
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
  - `target_key` (query, optional): Target Key
  - `status` (query, optional): Status
  - `trigger_source` (query, optional): Trigger Source
- Responses: `200` `application/json` -> LifecycleRunListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/operations/lifecycle/runs`
- Summary: Post Lifecycle Run
- Auth: SessionCookieAuth
- Parameters:
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> LifecycleRunCreateRequest
- Responses: `202` `application/json` -> LifecycleRunResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/operations/lifecycle/runs/{run_id}`
- Summary: Get Lifecycle Run Detail
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:operations`
- Parameters:
  - `run_id` (path, required): string
- Responses: `200` `application/json` -> LifecycleRunResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/operations/lifecycle/runs/{run_id}/cancel`
- Summary: Post Lifecycle Run Cancel
- Auth: SessionCookieAuth
- Parameters:
  - `run_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> LifecycleRunCancelRequest
- Responses: `200` `application/json` -> LifecycleRunResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Data Policies

### `GET /v1/iam/data-policies`
- Summary: Get Data Policy Overview
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:data_policies`
- Responses: `200` `application/json` -> DataPolicyOverviewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/iam/data-policies/feeds/{feed_id}`
- Summary: Put Feed Handling Label
- Auth: SessionCookieAuth
- Parameters:
  - `feed_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> FeedHandlingLabelAssignmentRequest
- Responses: `200` `application/json` -> FeedHandlingLabelAssignmentResponse, `400` `application/json` -> ApiErrorResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/data-policies/labels`
- Summary: Post Handling Label
- Auth: SessionCookieAuth
- Parameters:
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> HandlingLabelCreateRequest
- Responses: `201` `application/json` -> HandlingLabelMutationResponse, `400` `application/json` -> ApiErrorResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/iam/data-policies/labels/{label_id}`
- Summary: Patch Handling Label
- Auth: SessionCookieAuth
- Parameters:
  - `label_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> HandlingLabelUpdateRequest
- Responses: `200` `application/json` -> HandlingLabelMutationResponse, `400` `application/json` -> ApiErrorResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/iam/data-policies/labels/{label_id}/role-grants`
- Summary: Put Handling Label Role Grants
- Auth: SessionCookieAuth
- Parameters:
  - `label_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> HandlingLabelRoleGrantsRequest
- Responses: `200` `application/json` -> HandlingLabelMutationResponse, `400` `application/json` -> ApiErrorResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/iam/data-policies/labels/{label_id}/status`
- Summary: Put Handling Label Status
- Auth: SessionCookieAuth
- Parameters:
  - `label_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> HandlingLabelStatusRequest
- Responses: `200` `application/json` -> HandlingLabelMutationResponse, `400` `application/json` -> ApiErrorResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/iam/data-policies/mode`
- Summary: Put Data Policy Mode
- Auth: SessionCookieAuth
- Parameters:
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> DataPolicyModeUpdateRequest
- Responses: `200` `application/json` -> DataPolicyModeUpdateResponse, `400` `application/json` -> ApiErrorResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/data-policies/preflight`
- Summary: Get Data Policy Preflight
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:data_policies`
- Responses: `200` `application/json` -> DataPolicyPreflightResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Elevations

### `GET /v1/iam/elevations`
- Summary: Get Elevations
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:elevations`
- Parameters:
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
  - `target_user_id` (query, optional): Target User Id
  - `stored_status` (query, optional): Stored Status
- Responses: `200` `application/json` -> TemporaryElevationListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/elevations`
- Summary: Post Elevation
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:elevations`
- Parameters:
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> ElevationRequestCreate
- Responses: `201` `application/json` -> TemporaryElevationResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/elevations/{elevation_id}`
- Summary: Get Elevation
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:elevations`
- Parameters:
  - `elevation_id` (path, required): string
- Responses: `200` `application/json` -> TemporaryElevationResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/elevations/{elevation_id}/close`
- Summary: Post Elevation Close
- Auth: ApiTokenBearer or SessionCookieAuth
- Parameters:
  - `elevation_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> ElevationCloseRequest
- Responses: `200` `application/json` -> TemporaryElevationResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/elevations/{elevation_id}/decision`
- Summary: Post Elevation Decision
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `approve:elevations`
- Parameters:
  - `elevation_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> ElevationDecisionRequest
- Responses: `200` `application/json` -> TemporaryElevationResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Exports

### `POST /v1/exports`
- Summary: Download Export
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Request body: `application/json` -> ArticleExportRequest
- Responses: `200`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/exports/capabilities`
- Summary: Get Export Capabilities
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Responses: `200` `application/json` -> ArticleExportCapabilitiesResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/exports/jobs`
- Summary: List Export Jobs
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Parameters:
  - `limit` (query, optional): integer
  - `offset` (query, optional): integer
- Responses: `200` `application/json` -> ArticleExportJobList, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/exports/jobs`
- Summary: Accept Export Job
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Request body: `application/json` -> ArticleExportJobRequest
- Responses: `202` `application/json` -> ArticleExportJobResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/exports/jobs/{job_id}`
- Summary: Get Export Job
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Parameters:
  - `job_id` (path, required): string
- Responses: `200` `application/json` -> ArticleExportJobResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/exports/jobs/{job_id}/cancel`
- Summary: Cancel Export Job
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Parameters:
  - `job_id` (path, required): string
- Responses: `200` `application/json` -> ArticleExportJobResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/exports/jobs/{job_id}/download`
- Summary: Download Export Job
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Parameters:
  - `job_id` (path, required): string
- Responses: `200`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/exports/preview`
- Summary: Preview Export
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Request body: `application/json` -> ArticleExportPreviewRequest
- Responses: `200` `application/json` -> ArticleExportPreviewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Feeds

### `GET /v1/feeds`
- Summary: List Feeds
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:feeds`
- Responses: `200` `application/json` -> array[FeedResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/feeds`
- Summary: Create Feed
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:feeds`
- Request body: `application/json` -> FeedCreate
- Responses: `201` `application/json` -> FeedResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/feeds/export`
- Summary: Export Feeds Sanitized
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:feeds`
- Responses: `200` `application/json` -> FeedExportResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/feeds/export/backup`
- Summary: Export Feeds Backup
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `admin:feeds`
- Responses: `200` `application/json` -> FeedExportResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/feeds/import`
- Summary: Import Feeds
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:feeds`
- Request body: `application/json` -> FeedImportRequest
- Responses: `200` `application/json` -> FeedImportResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/feeds/metadata`
- Summary: Get Feed Metadata
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:feeds`
- Request body: `application/json` -> FeedMetadataRequest
- Responses: `200` `application/json` -> FeedMetadataResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/feeds/{feed_id}`
- Summary: Delete Feed
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `admin:feeds`
- Parameters:
  - `feed_id` (path, required): string
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/feeds/{feed_id}`
- Summary: Update Feed
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:feeds`
- Parameters:
  - `feed_id` (path, required): string
- Request body: `application/json` -> FeedUpdate
- Responses: `200` `application/json` -> FeedResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/feeds/{feed_id}/refresh`
- Summary: Refresh Feed
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:feeds`
- Parameters:
  - `feed_id` (path, required): string
- Responses: `202` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Health

### `GET /v1/health`
- Summary: Health
- Auth: ApiTokenBearer or SessionCookieAuth
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/health/beat`
- Summary: Beat
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:health`
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/health/encrypted-data`
- Summary: Encrypted Data
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:health`
- Responses: `200` `application/json` -> EncryptedDataInventoryResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/health/live`
- Summary: Live
- Auth: none
- Responses: `200` `application/json` -> unspecified
### `GET /v1/health/notifications`
- Summary: Notifications
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:health`
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/health/ready`
- Summary: Ready
- Auth: ApiTokenBearer or SessionCookieAuth
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/health/worker`
- Summary: Worker
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:health`
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Iam

### `GET /v1/iam/effective`
- Summary: Get My Effective Access
- Auth: ApiTokenBearer or SessionCookieAuth
- Responses: `200` `application/json` -> EffectiveAccessResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/effective/explain`
- Summary: Explain My Access
- Auth: ApiTokenBearer or SessionCookieAuth
- Parameters:
  - `permission` (query, required): string
- Responses: `200` `application/json` -> AccessExplanationResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/groups`
- Summary: Get Groups
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:iam`
- Responses: `200` `application/json` -> array[GroupResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/groups`
- Summary: Post Group
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Request body: `application/json` -> GroupWriteRequest
- Responses: `201` `application/json` -> GroupResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/iam/groups/{group_id}`
- Summary: Remove Group
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Parameters:
  - `group_id` (path, required): string
  - `expected_revision` (query, required): integer
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/iam/groups/{group_id}`
- Summary: Patch Group
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Parameters:
  - `group_id` (path, required): string
- Request body: `application/json` -> GroupUpdateRequest
- Responses: `200` `application/json` -> GroupResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/groups/{group_id}/members`
- Summary: Get Group Members
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:iam`
- Parameters:
  - `group_id` (path, required): string
  - `limit` (query, optional): integer
  - `offset` (query, optional): integer
- Responses: `200` `application/json` -> array[GroupMemberResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/groups/{group_id}/members`
- Summary: Post Group Member
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Parameters:
  - `group_id` (path, required): string
- Request body: `application/json` -> GroupMemberRequest
- Responses: `201` `application/json` -> GroupMemberResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/iam/groups/{group_id}/members/{membership_id}`
- Summary: Delete Group Member
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Parameters:
  - `group_id` (path, required): string
  - `membership_id` (path, required): string
  - `expected_group_revision` (query, required): integer
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/groups/{group_id}/role-assignments`
- Summary: Get Group Roles
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:iam`
- Parameters:
  - `group_id` (path, required): string
- Responses: `200` `application/json` -> array[GroupRoleAssignmentResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/groups/{group_id}/role-assignments`
- Summary: Post Group Role
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Parameters:
  - `group_id` (path, required): string
- Request body: `application/json` -> GroupRoleRequest
- Responses: `201` `application/json` -> GroupResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/iam/groups/{group_id}/role-assignments/{assignment_id}`
- Summary: Delete Group Role
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Parameters:
  - `group_id` (path, required): string
  - `assignment_id` (path, required): string
  - `expected_group_revision` (query, required): integer
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/permissions`
- Summary: Get Permissions
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:iam`
- Responses: `200` `application/json` -> array[PermissionResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/roles`
- Summary: Get Roles
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:iam`
- Responses: `200` `application/json` -> array[RoleResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/roles`
- Summary: Post Role
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Request body: `application/json` -> RoleWriteRequest
- Responses: `201` `application/json` -> RoleResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/iam/roles/{role_id}`
- Summary: Remove Role
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Parameters:
  - `role_id` (path, required): string
  - `expected_revision` (query, required): integer
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/roles/{role_id}`
- Summary: Get Role
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:iam`
- Parameters:
  - `role_id` (path, required): string
- Responses: `200` `application/json` -> RoleResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/iam/roles/{role_id}`
- Summary: Patch Role
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Parameters:
  - `role_id` (path, required): string
- Request body: `application/json` -> RoleUpdateRequest
- Responses: `200` `application/json` -> RoleResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/users/{user_id}/effective`
- Summary: Get User Effective Access
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:iam`
- Parameters:
  - `user_id` (path, required): string
- Responses: `200` `application/json` -> EffectiveAccessResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/users/{user_id}/role-assignments`
- Summary: Get User Roles
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:iam`
- Parameters:
  - `user_id` (path, required): string
- Responses: `200` `application/json` -> array[UserRoleAssignmentResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/users/{user_id}/role-assignments`
- Summary: Post User Role
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Parameters:
  - `user_id` (path, required): string
- Request body: `application/json` -> UserRoleAssignmentRequest
- Responses: `201` `application/json` -> UserRoleAssignmentResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/iam/users/{user_id}/role-assignments/{assignment_id}`
- Summary: Delete User Role
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Parameters:
  - `user_id` (path, required): string
  - `assignment_id` (path, required): string
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Indicator Intelligence

### `GET /v1/items/{item_id}/indicators`
- Summary: Get Item Indicators
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Parameters:
  - `item_id` (path, required): string
  - `team_id` (query, optional): Team Id
  - `ioc_id` (query, optional): Ioc Id
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> IndicatorPage, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/items/{item_id}/indicators/{ioc_id}/assessment`
- Summary: Patch Indicator Assessment
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `item_id` (path, required): string
  - `ioc_id` (path, required): string
  - `team_id` (query, required): string
- Request body: `application/json` -> AssessmentCommand
- Responses: `200` `application/json` -> AssessmentResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/items/{item_id}/indicators/{ioc_id}/assessment/history`
- Summary: Get Indicator History
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`
- Parameters:
  - `item_id` (path, required): string
  - `ioc_id` (path, required): string
  - `team_id` (query, required): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> IndicatorHistoryPage, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/teams/{team_id}/indicator-suppressions`
- Summary: Get Indicator Suppressions
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`
- Parameters:
  - `team_id` (path, required): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> SuppressionPage, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/teams/{team_id}/indicator-suppressions`
- Summary: Create Indicator Suppression
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `team_id` (path, required): string
- Request body: `application/json` -> SuppressionCreate
- Responses: `201` `application/json` -> SuppressionResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/teams/{team_id}/indicator-suppressions/{suppression_id}`
- Summary: Patch Indicator Suppression
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `team_id` (path, required): string
  - `suppression_id` (path, required): string
- Request body: `application/json` -> SuppressionUpdate
- Responses: `200` `application/json` -> SuppressionResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/teams/{team_id}/indicator-suppressions/{suppression_id}/history`
- Summary: Get Suppression History
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`
- Parameters:
  - `team_id` (path, required): string
  - `suppression_id` (path, required): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> IndicatorHistoryPage, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Integrations

### `GET /v1/integrations`
- Summary: List Integrations
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:integrations`
- Responses: `200` `application/json` -> array[IntegrationSummaryResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/integrations/connectors`
- Summary: Get Integration Connectors
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:integrations`
- Responses: `200` `application/json` -> array[IntegrationConnectorResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/integrations/deliveries/{delivery_id}/replay`
- Summary: Replay Integration Delivery
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:integrations`
- Parameters:
  - `delivery_id` (path, required): string
- Responses: `200` `application/json` -> IntegrationDeliveryReplayResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/integrations/smtp/analytics`
- Summary: Get Smtp Analytics
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:integrations`
- Responses: `200` `application/json` -> SMTPAnalyticsResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/integrations/smtp/hooks`
- Summary: Get Smtp Hooks
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:integrations`
- Responses: `200` `application/json` -> array[SMTPHookResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/integrations/smtp/hooks`
- Summary: Create Smtp Hook
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:integrations`
- Request body: `application/json` -> SMTPHookWrite
- Responses: `201` `application/json` -> SMTPHookResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/integrations/smtp/hooks/test`
- Summary: Test Smtp Hook
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:integrations`
- Request body: `application/json` -> SMTPHookTestRequest
- Responses: `200` `application/json` -> SMTPTestResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/integrations/smtp/hooks/{hook_id}`
- Summary: Delete Smtp Hook
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:integrations`
- Parameters:
  - `hook_id` (path, required): string
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/integrations/smtp/hooks/{hook_id}`
- Summary: Update Smtp Hook
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:integrations`
- Parameters:
  - `hook_id` (path, required): string
- Request body: `application/json` -> SMTPHookWrite
- Responses: `200` `application/json` -> SMTPHookResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/integrations/smtp/hooks/{hook_id}/deliveries`
- Summary: Get Smtp Hook Deliveries
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:integrations`
- Parameters:
  - `hook_id` (path, required): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> SMTPDeliveryListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/integrations/smtp/hooks/{hook_id}/deliveries/{delivery_id}/replay`
- Summary: Replay Smtp Hook Delivery
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:integrations`
- Parameters:
  - `hook_id` (path, required): string
  - `delivery_id` (path, required): string
- Responses: `200` `application/json` -> IntegrationDeliveryReplayResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/integrations/smtp/hooks/{hook_id}/test-runs`
- Summary: Get Smtp Hook Test Runs
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:integrations`
- Parameters:
  - `hook_id` (path, required): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> SMTPTestRunListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/integrations/smtp/settings`
- Summary: Get Smtp Settings
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:integrations`
- Responses: `200` `application/json` -> SMTPSettingsResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/integrations/smtp/settings`
- Summary: Update Smtp Settings
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:integrations`
- Request body: `application/json` -> SMTPSettingsUpdate
- Responses: `200` `application/json` -> SMTPSettingsResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/integrations/smtp/template-defaults`
- Summary: Get Smtp Template Defaults
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:integrations`
- Responses: `200` `application/json` -> array[SMTPTemplateDefaultResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/integrations/smtp/test`
- Summary: Test Smtp Settings
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:integrations`
- Request body: `application/json` -> SMTPTestRequest
- Responses: `200` `application/json` -> SMTPTestResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Investigations

### `GET /v1/investigations`
- Summary: Get Investigations
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:investigations`
- Parameters:
  - `team_id` (query, optional): Team Id
  - `q` (query, optional): Q
  - `statuses` (query, optional): array[string]
  - `severities` (query, optional): array[string]
  - `assigned_to_me` (query, optional): boolean
  - `include_archived` (query, optional): boolean
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> InvestigationListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/investigations`
- Summary: Post Investigation
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:investigations`
- Request body: `application/json` -> InvestigationCreate
- Responses: `201` `application/json` -> InvestigationDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/investigations/member-candidates`
- Summary: Get Investigation Member Candidates
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:investigations`
- Parameters:
  - `q` (query, optional): Q
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> InvestigationMemberCandidateListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/investigations/{investigation_id}`
- Summary: Get Investigation
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:investigations`
- Parameters:
  - `investigation_id` (path, required): string
- Responses: `200` `application/json` -> InvestigationDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/investigations/{investigation_id}`
- Summary: Patch Investigation
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:investigations`
- Parameters:
  - `investigation_id` (path, required): string
- Request body: `application/json` -> InvestigationUpdate
- Responses: `200` `application/json` -> InvestigationDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/investigations/{investigation_id}/activity`
- Summary: Get Investigation Activity
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:investigations`
- Parameters:
  - `investigation_id` (path, required): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> InvestigationActivityListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/investigations/{investigation_id}/evidence`
- Summary: Get Investigation Evidence
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:investigations`
- Parameters:
  - `investigation_id` (path, required): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> InvestigationEvidenceListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/investigations/{investigation_id}/evidence`
- Summary: Post Investigation Evidence
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:investigations`
- Parameters:
  - `investigation_id` (path, required): string
- Request body: `application/json` -> InvestigationEvidenceAdd
- Responses: `200` `application/json` -> InvestigationDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/investigations/{investigation_id}/evidence-candidates`
- Summary: Post Investigation Evidence Candidates
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:investigations`
- Parameters:
  - `investigation_id` (path, required): string
- Request body: `application/json` -> InvestigationEvidenceCandidateSearch
- Responses: `200` `application/json` -> InvestigationEvidenceCandidateListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/investigations/{investigation_id}/evidence/{evidence_id}`
- Summary: Delete Investigation Evidence
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:investigations`
- Parameters:
  - `investigation_id` (path, required): string
  - `evidence_id` (path, required): string
  - `expected_version` (query, required): integer
- Responses: `200` `application/json` -> InvestigationDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/investigations/{investigation_id}/members`
- Summary: Post Investigation Member
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:investigations`
- Parameters:
  - `investigation_id` (path, required): string
- Request body: `application/json` -> InvestigationMemberAdd
- Responses: `200` `application/json` -> InvestigationDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/investigations/{investigation_id}/members/{member_user_id}`
- Summary: Delete Investigation Member
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:investigations`
- Parameters:
  - `investigation_id` (path, required): string
  - `member_user_id` (path, required): string
  - `expected_version` (query, required): integer
- Responses: `200` `application/json` -> InvestigationDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/investigations/{investigation_id}/members/{member_user_id}`
- Summary: Patch Investigation Member
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:investigations`
- Parameters:
  - `investigation_id` (path, required): string
  - `member_user_id` (path, required): string
- Request body: `application/json` -> InvestigationMemberUpdate
- Responses: `200` `application/json` -> InvestigationDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/investigations/{investigation_id}/notes`
- Summary: Get Investigation Notes
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:investigations`
- Parameters:
  - `investigation_id` (path, required): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> InvestigationNoteListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/investigations/{investigation_id}/notes`
- Summary: Post Investigation Note
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:investigations`
- Parameters:
  - `investigation_id` (path, required): string
- Request body: `application/json` -> InvestigationNoteCreate
- Responses: `200` `application/json` -> InvestigationDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/investigations/{investigation_id}/notes/{note_id}`
- Summary: Delete Investigation Note
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:investigations`
- Parameters:
  - `investigation_id` (path, required): string
  - `note_id` (path, required): string
  - `expected_note_version` (query, required): integer
  - `expected_investigation_version` (query, required): integer
- Responses: `200` `application/json` -> InvestigationDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/investigations/{investigation_id}/notes/{note_id}`
- Summary: Patch Investigation Note
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:investigations`
- Parameters:
  - `investigation_id` (path, required): string
  - `note_id` (path, required): string
- Request body: `application/json` -> InvestigationNoteUpdate
- Responses: `200` `application/json` -> InvestigationDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Items

### `GET /v1/items`
- Summary: List Items
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Parameters:
  - `q` (query, optional): Q
  - `feed_id` (query, optional): Feed Id
  - `feed_ids` (query, optional): Feed Ids
  - `tag` (query, optional): Tag
  - `tags` (query, optional): Tags
  - `tags_mode` (query, optional): string
  - `ai_relevance` (query, optional): string
  - `is_starred` (query, optional): Is Starred
  - `is_read` (query, optional): Is Read
  - `since` (query, optional): Since
  - `until` (query, optional): Until
  - `has_article` (query, optional): Has Article
  - `date_basis` (query, optional): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
  - `sort` (query, optional): string
- Responses: `200` `application/json` -> ItemListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/items/library`
- Summary: List Item Library Page
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Parameters:
  - `q` (query, optional): Q
  - `feed_id` (query, optional): Feed Id
  - `feed_ids` (query, optional): Feed Ids
  - `tag` (query, optional): Tag
  - `tags` (query, optional): Tags
  - `tags_mode` (query, optional): string
  - `ai_relevance` (query, optional): string
  - `is_starred` (query, optional): Is Starred
  - `is_read` (query, optional): Is Read
  - `since` (query, optional): Since
  - `until` (query, optional): Until
  - `has_article` (query, optional): Has Article
  - `date_basis` (query, optional): string
  - `cursor` (query, optional): Cursor
  - `page_size` (query, optional): integer
  - `sort` (query, optional): string
- Responses: `200` `application/json` -> ItemLibraryPage, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/items/{item_id}`
- Summary: Get Item
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Parameters:
  - `item_id` (path, required): string
- Responses: `200` `application/json` -> ItemDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/items/{item_id}/article-preview`
- Summary: Get Item Article Preview
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Parameters:
  - `item_id` (path, required): string
  - `external_resources` (query, optional): boolean
- Responses: `200` `text/html` -> string, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/items/{item_id}/graph`
- Summary: Get Item Graph
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Parameters:
  - `item_id` (path, required): string
  - `focus_node_id` (query, optional): Focus Node Id
  - `related_item_limit` (query, optional): integer
  - `ioc_limit` (query, optional): integer
  - `since_days` (query, optional): integer
- Responses: `200` `application/json` -> ItemGraphResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/items/{item_id}/note`
- Summary: Set Item Note
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:items`
- Parameters:
  - `item_id` (path, required): string
- Request body: `application/json` -> NoteUpdateRequest
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/items/{item_id}/read`
- Summary: Set Item Read
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:items`
- Parameters:
  - `item_id` (path, required): string
- Request body: `application/json` -> ReadUpdateRequest
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/items/{item_id}/retry-article-fetch`
- Summary: Retry Item Article Fetch
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:items`
- Parameters:
  - `item_id` (path, required): string
- Responses: `202` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/items/{item_id}/star`
- Summary: Set Item Star
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:items`
- Parameters:
  - `item_id` (path, required): string
- Request body: `application/json` -> StarUpdateRequest
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/items/{item_id}/tag-suggestions`
- Summary: Get Item Tag Suggestions
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`
- Parameters:
  - `item_id` (path, required): string
- Responses: `200` `application/json` -> ItemTagSuggestionListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/items/{item_id}/tags`
- Summary: Set Item Tags
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:items`
- Parameters:
  - `item_id` (path, required): string
- Request body: `application/json` -> ItemTagsUpdateRequest
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Notifications

### `GET /v1/notifications/analytics`
- Summary: Get Notifications Analytics
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:notifications`
- Responses: `200` `application/json` -> NotificationAnalyticsResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/notifications/automation/executions`
- Summary: List Automation Executions
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:notifications`, `read:items`
- Parameters:
  - `after` (query, optional): After
  - `include_archived` (query, optional): boolean
  - `webhook_id` (query, optional): Webhook Id
  - `limit` (query, optional): integer
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/notifications/automation/executions/{execution_id}/callbacks`
- Summary: Receive Automation Callback
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:notifications`, `read:items`
- Parameters:
  - `execution_id` (path, required): string
- Request body: `application/json` -> ExecutionCallback
- Responses: `200` `application/json` -> ExecutionResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/notifications/automation/executions/{execution_id}/findings`
- Summary: Attach Automation Findings
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:notifications`, `read:items`, `write:investigations`
- Parameters:
  - `execution_id` (path, required): string
- Request body: `application/json` -> AttachFindings
- Responses: `200` `application/json` -> ExecutionResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/notifications/automation/receivers/executions/{execution_id}/callbacks`
- Summary: Receive Machine Callback
- Auth: none
- Parameters:
  - `execution_id` (path, required): string
- Request body: `application/json` -> ExecutionCallback
- Responses: `200` `application/json` -> unspecified, `422` `application/json` -> ApiErrorResponse
### `GET /v1/notifications/automation/receivers/updates`
- Summary: Machine Policy Updates
- Auth: none
- Parameters:
  - `after` (query, optional): After
  - `limit` (query, optional): integer
- Responses: `200` `application/json` -> unspecified, `422` `application/json` -> ApiErrorResponse
### `POST /v1/notifications/automation/receivers/updates/{update_id}/ack`
- Summary: Machine Acknowledge Policy
- Auth: none
- Parameters:
  - `update_id` (path, required): string
- Responses: `200` `application/json` -> PolicyUpdateResponse, `422` `application/json` -> ApiErrorResponse
### `POST /v1/notifications/automation/reconcile`
- Summary: Reconcile Automation Executions
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:notifications`
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/notifications/automation/updates`
- Summary: List Automation Policy Updates
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:notifications`
- Parameters:
  - `after` (query, optional): After
  - `limit` (query, optional): integer
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/notifications/automation/updates/{update_id}/ack`
- Summary: Acknowledge Automation Policy Update
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:notifications`
- Parameters:
  - `update_id` (path, required): string
- Responses: `200` `application/json` -> PolicyUpdateResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/notifications/credential-profiles`
- Summary: List Credential Profiles
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:notifications`
- Responses: `200` `application/json` -> array[WebhookCredentialResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/notifications/credential-profiles`
- Summary: Create Credential Profile
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:notifications`
- Request body: `application/json` -> WebhookCredentialWrite
- Responses: `201` `application/json` -> WebhookCredentialResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/notifications/credential-profiles/{profile_id}`
- Summary: Update Credential Profile
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:notifications`
- Parameters:
  - `profile_id` (path, required): string
- Request body: `application/json` -> WebhookCredentialWrite
- Responses: `200` `application/json` -> WebhookCredentialResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/notifications/template-variables`
- Summary: Get Notification Template Variables
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:notifications`
- Responses: `200` `application/json` -> array[NotificationTemplateVariable], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/notifications/webhooks`
- Summary: List Notification Webhooks
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:notifications`
- Responses: `200` `application/json` -> array[NotificationWebhookResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/notifications/webhooks`
- Summary: Create Notification Webhook
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:notifications`
- Request body: `application/json` -> NotificationWebhookWrite
- Responses: `201` `application/json` -> NotificationWebhookResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/notifications/webhooks/events`
- Summary: List Webhook Events
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:notifications`
- Parameters:
  - `event_type` (query, required): string ('rss_item_new', 'alert_match', 'feed_failing', 'webhook_failed', 'daily_digest', 'report_ready', 'intel.extraction.ready', 'intel.indicators.changed', 'hunt.approved', 'article.ai.ready')
  - `limit` (query, optional): integer
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/notifications/webhooks/preview`
- Summary: Preview Webhook
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:notifications`
- Request body: `application/json` -> WebhookPreviewRequest
- Responses: `200` `application/json` -> WebhookPreviewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/notifications/webhooks/test`
- Summary: Test Notification Webhook
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:notifications`
- Request body: `application/json` -> NotificationWebhookTestRequest
- Responses: `200` `application/json` -> NotificationWebhookTestResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/notifications/webhooks/{webhook_id}`
- Summary: Delete Notification Webhook
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:notifications`
- Parameters:
  - `webhook_id` (path, required): string
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/notifications/webhooks/{webhook_id}`
- Summary: Update Notification Webhook
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:notifications`
- Parameters:
  - `webhook_id` (path, required): string
- Request body: `application/json` -> NotificationWebhookWrite
- Responses: `200` `application/json` -> NotificationWebhookResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/notifications/webhooks/{webhook_id}/deliveries`
- Summary: List Notification Webhook Deliveries
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:notifications`
- Parameters:
  - `webhook_id` (path, required): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> NotificationWebhookDeliveryListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/notifications/webhooks/{webhook_id}/deliveries/{delivery_id}/retry`
- Summary: Retry Notification Webhook Delivery
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:notifications`
- Parameters:
  - `webhook_id` (path, required): string
  - `delivery_id` (path, required): string
- Responses: `200` `application/json` -> NotificationWebhookDeliveryResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Operations

### `GET /v1/operations/diagnostics`
- Summary: Diagnostics
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:operations`
- Responses: `200` `application/json` -> OperationsDiagnosticsResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/operations/health-history`
- Summary: Health History
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:operations`
- Parameters:
  - `window` (query, optional): string ('1h', '6h', '24h', '7d', '30d')
- Responses: `200` `application/json` -> OperationsHealthHistoryResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/operations/overview`
- Summary: Overview
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:operations`
- Responses: `200` `application/json` -> OperationsOverviewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/operations/runs`
- Summary: Runs
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:operations`
- Parameters:
  - `operation_type` (query, optional): Operation Type
  - `status` (query, optional): Status
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> SystemOperationRunListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/operations/workers`
- Summary: Workers
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:operations`
- Responses: `200` `application/json` -> OperationsWorkerTopologyResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Processing

### `GET /v1/processing/recovery-runs`
- Summary: Get Processing Recoveries
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:operations`, `read:items`
- Parameters:
  - `limit` (query, optional): integer
  - `cursor` (query, optional): Cursor
- Responses: `200` `application/json` -> ProcessingRecoveryList, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/processing/recovery-runs`
- Summary: Post Processing Recovery
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:operations`, `read:items`
- Request body: `application/json` -> ProcessingRecoveryRequest
- Responses: `202` `application/json` -> ProcessingRecoveryResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/processing/recovery-runs/{run_id}`
- Summary: Get Processing Recovery
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:operations`, `read:items`
- Parameters:
  - `run_id` (path, required): string
- Responses: `200` `application/json` -> ProcessingRecoveryResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/processing/recovery-runs/{run_id}/cancel`
- Summary: Post Processing Recovery Cancel
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:operations`
- Parameters:
  - `run_id` (path, required): string
- Request body: `application/json` -> ProcessingRecoveryCancel
- Responses: `200` `application/json` -> ProcessingRecoveryResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/processing/work`
- Summary: Get Processing Work
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:operations`, `read:items`
- Parameters:
  - `stage` (query, optional): Stage
  - `state` (query, optional): State
  - `feed_id` (query, optional): Feed Id
  - `limit` (query, optional): integer
  - `cursor` (query, optional): Cursor
- Responses: `200` `application/json` -> ProcessingWorkList, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Reports

### `GET /v1/reports`
- Summary: List Reports
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:reports`
- Parameters:
  - `status` (query, optional): Status
  - `created_from` (query, optional): Created From
  - `created_before` (query, optional): Created Before
  - `limit` (query, optional): integer
  - `offset` (query, optional): integer
- Responses: `200` `application/json` -> array[ReportListItem], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/reports`
- Summary: Create Report
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:reports`
- Parameters:
  - `Idempotency-Key` (header, optional): Idempotency-Key
- Request body: `application/json` -> ReportCreateRequest
- Responses: `202` `application/json` -> ReportQueueResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/reports/capabilities`
- Summary: Get Report Capabilities
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:reports`
- Responses: `200` `application/json` -> ReportCapabilitiesResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/reports/library`
- Summary: List Report Library
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:reports`
- Parameters:
  - `q` (query, optional): string
  - `status` (query, optional): Status
  - `publication_status` (query, optional): Publication Status
  - `report_type` (query, optional): Report Type
  - `trigger_source` (query, optional): Trigger Source
  - `created_from` (query, optional): Created From
  - `created_before` (query, optional): Created Before
  - `cursor` (query, optional): Cursor
  - `limit` (query, optional): integer
- Responses: `200` `application/json` -> ReportLibraryPage, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/reports/preview`
- Summary: Preview Report
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:reports`
- Request body: `application/json` -> ReportPreviewRequest
- Responses: `200` `application/json` -> ReportPreviewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/reports/schedules`
- Summary: List Schedules
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:reports`
- Responses: `200` `application/json` -> array[ReportScheduleResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/reports/schedules`
- Summary: Create Schedule
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:reports`
- Parameters:
  - `Idempotency-Key` (header, optional): Idempotency-Key
- Request body: `application/json` -> ReportScheduleCreate
- Responses: `201` `application/json` -> ReportScheduleResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/reports/schedules/{schedule_id}`
- Summary: Remove Schedule
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:reports`
- Parameters:
  - `schedule_id` (path, required): string
  - `If-Match` (header, optional): If-Match
- Responses: `204`, `400` `application/json` -> ApiErrorResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `412` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/reports/schedules/{schedule_id}`
- Summary: Update Schedule
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:reports`
- Parameters:
  - `schedule_id` (path, required): string
  - `If-Match` (header, optional): If-Match
- Request body: `application/json` -> ReportScheduleUpdate
- Responses: `200` `application/json` -> ReportScheduleResponse, `400` `application/json` -> ApiErrorResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `412` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/reports/schedules/{schedule_id}/run`
- Summary: Run Schedule
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:reports`
- Parameters:
  - `schedule_id` (path, required): string
  - `Idempotency-Key` (header, optional): Idempotency-Key
  - `If-Match` (header, optional): If-Match
- Responses: `202` `application/json` -> array[ReportQueueResponse], `400` `application/json` -> ApiErrorResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `412` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/reports/templates`
- Summary: List Report Templates
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:reports`
- Responses: `200` `application/json` -> array[ReportTemplateResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/reports/templates`
- Summary: Create Template
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:reports`
- Parameters:
  - `Idempotency-Key` (header, optional): Idempotency-Key
- Request body: `application/json` -> ReportTemplateCreate
- Responses: `201` `application/json` -> ReportTemplateResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/reports/templates/{template_id}`
- Summary: Remove Template
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:reports`
- Parameters:
  - `template_id` (path, required): string
  - `If-Match` (header, optional): If-Match
- Responses: `204`, `400` `application/json` -> ApiErrorResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `412` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/reports/templates/{template_id}`
- Summary: Update Template
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:reports`
- Parameters:
  - `template_id` (path, required): string
  - `If-Match` (header, optional): If-Match
- Request body: `application/json` -> ReportTemplateUpdate
- Responses: `200` `application/json` -> ReportTemplateResponse, `400` `application/json` -> ApiErrorResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `412` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/reports/templates/{template_id}/clone`
- Summary: Clone Template
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:reports`
- Parameters:
  - `template_id` (path, required): string
  - `Idempotency-Key` (header, optional): Idempotency-Key
- Responses: `201` `application/json` -> ReportTemplateResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/reports/{report_id}`
- Summary: Remove Report
- Auth: ApiTokenBearer or SessionCookieAuth
- Parameters:
  - `report_id` (path, required): string
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/reports/{report_id}`
- Summary: Get Report
- Auth: ApiTokenBearer or SessionCookieAuth
- Parameters:
  - `report_id` (path, required): string
- Responses: `200` `application/json` -> ReportDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/reports/{report_id}/download`
- Summary: Download Report
- Auth: ApiTokenBearer or SessionCookieAuth
- Parameters:
  - `report_id` (path, required): string
  - `format` (query, optional): string
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/reports/{report_id}/draft`
- Summary: Edit Report Draft
- Auth: ApiTokenBearer or SessionCookieAuth
- Parameters:
  - `report_id` (path, required): string
- Request body: `application/json` -> ReportDraftUpdate
- Responses: `200` `application/json` -> ReportDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/reports/{report_id}/editorial`
- Summary: Change Report Editorial State
- Auth: ApiTokenBearer or SessionCookieAuth
- Parameters:
  - `report_id` (path, required): string
- Request body: `application/json` -> ReportEditorialTransition
- Responses: `200` `application/json` -> ReportDetailResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/reports/{report_id}/retry`
- Summary: Retry Report
- Auth: ApiTokenBearer or SessionCookieAuth
- Parameters:
  - `report_id` (path, required): string
  - `Idempotency-Key` (header, optional): Idempotency-Key
- Responses: `202` `application/json` -> ReportQueueResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/reports/{report_id}/sources/{citation_key}/evidence`
- Summary: Get Report Source Evidence
- Auth: ApiTokenBearer or SessionCookieAuth
- Parameters:
  - `report_id` (path, required): string
  - `citation_key` (path, required): string
  - `editorial_version` (query, required): integer
  - `offset` (query, optional): integer
  - `limit` (query, optional): integer
  - `source_revision` (query, optional): Source Revision
- Responses: `200` `application/json` -> ReportSourceEvidenceResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Research

### `GET /v1/research/capabilities`
- Summary: Research Capabilities
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:research`
- Responses: `200` `application/json` -> ResearchCapabilities, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/research/runs/{run_id}`
- Summary: Get Research Run
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:research`, `read:items`
- Parameters:
  - `run_id` (path, required): string
- Responses: `200` `application/json` -> ResearchRunView, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/research/runs/{run_id}/cancel`
- Summary: Cancel Research Run
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:research`, `write:research`
- Parameters:
  - `run_id` (path, required): string
- Request body: `application/json` -> ResearchRevision
- Responses: `200` `application/json` -> ResearchCancelView, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/research/runs/{run_id}/report-draft`
- Summary: Draft Research Report
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:research`, `write:research`, `read:items`, `read:reports`, `write:reports`
- Parameters:
  - `run_id` (path, required): string
  - `Idempotency-Key` (header, optional): Idempotency-Key
- Request body: `application/json` -> ResearchRevision
- Responses: `202` `application/json` -> ReportQueueResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/research/runs/{run_id}/report-preview`
- Summary: Preview Research Report
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:research`, `write:research`, `read:items`, `read:reports`, `write:reports`
- Parameters:
  - `run_id` (path, required): string
- Responses: `200` `application/json` -> ReportPreviewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/research/runs/{run_id}/status`
- Summary: Research Run Status
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:research`
- Parameters:
  - `run_id` (path, required): string
- Responses: `200` `application/json` -> ResearchCancelView, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/research/sessions`
- Summary: List Research Sessions
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:research`, `read:items`
- Parameters:
  - `cursor` (query, optional): Cursor
  - `limit` (query, optional): integer
- Responses: `200` `application/json` -> ResearchSessionList, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/research/sessions`
- Summary: Create Research Session
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:research`, `write:research`, `read:items`
- Parameters:
  - `Idempotency-Key` (header, optional): Idempotency-Key
- Request body: `application/json` -> ResearchSessionCreate
- Responses: `201` `application/json` -> ResearchSessionView, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/research/sessions/{session_id}`
- Summary: Delete Research Session
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:research`, `write:research`, `read:items`
- Parameters:
  - `session_id` (path, required): string
- Request body: `application/json` -> ResearchRevision
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/research/sessions/{session_id}`
- Summary: Get Research Session
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:research`, `read:items`
- Parameters:
  - `session_id` (path, required): string
  - `run_cursor` (query, optional): Run Cursor
  - `run_limit` (query, optional): integer
- Responses: `200` `application/json` -> ResearchSessionView, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/research/sessions/{session_id}/runs`
- Summary: Create Research Run
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:research`, `write:research`, `read:items`
- Parameters:
  - `session_id` (path, required): string
  - `Idempotency-Key` (header, optional): Idempotency-Key
- Request body: `application/json` -> ResearchRunCreate
- Responses: `202` `application/json` -> ResearchRunView, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Research Connectors

### `GET /v1/research/connectors`
- Summary: List Research Connectors
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:integrations`
- Parameters:
  - `limit` (query, optional): integer
  - `offset` (query, optional): integer
- Responses: `200` `application/json` -> ResearchConnectorList, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/research/connectors`
- Summary: Create Research Connector
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:integrations`
- Request body: `application/json` -> ResearchConnectorCreate
- Responses: `201` `application/json` -> ResearchConnectorView, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/research/connectors/{identifier}`
- Summary: Update Research Connector
- Auth: ApiTokenBearer or SessionCookieAuth
- Parameters:
  - `identifier` (path, required): string
- Request body: `application/json` -> ResearchConnectorUpdate
- Responses: `200` `application/json` -> ResearchConnectorView, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/research/connectors/{identifier}/discover`
- Summary: Discover Research Connector
- Auth: ApiTokenBearer or SessionCookieAuth
- Parameters:
  - `identifier` (path, required): string
- Request body: `application/json` -> ResearchConnectorDiscovery
- Responses: `200` `application/json` -> ResearchConnectorView, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/research/connectors/{identifier}/tools/{tool_id}/approval`
- Summary: Approve Research Connector Tool
- Auth: ApiTokenBearer or SessionCookieAuth
- Parameters:
  - `identifier` (path, required): string
  - `tool_id` (path, required): string
- Request body: `application/json` -> ResearchToolApproval
- Responses: `200` `application/json` -> ResearchConnectorView, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Reviewed Intelligence

### `GET /v1/teams/{team_id}/indicator-publications`
- Summary: List Indicator Publications
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`
- Parameters:
  - `team_id` (path, required): string
  - `limit` (query, optional): integer
  - `cursor` (query, optional): Cursor
- Responses: `200` `application/json` -> PublicationPage, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/teams/{team_id}/indicator-publications`
- Summary: Create Indicator Publication
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `team_id` (path, required): string
- Request body: `application/json` -> PublicationCreate
- Responses: `201` `application/json` -> PublicationResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/teams/{team_id}/indicator-publications/preview`
- Summary: Preview Indicator Publication
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`
- Parameters:
  - `team_id` (path, required): string
- Request body: `application/json` -> PublicationPreviewRequest
- Responses: `200` `application/json` -> PublicationPreview, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/teams/{team_id}/indicator-publications/{publication_id}/download`
- Summary: Download Indicator Publication
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`
- Parameters:
  - `team_id` (path, required): string
  - `publication_id` (path, required): string
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/teams/{team_id}/indicator-publications/{publication_id}/withdraw`
- Summary: Withdraw Indicator Publication
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `team_id` (path, required): string
  - `publication_id` (path, required): string
- Request body: `application/json` -> PublicationWithdraw
- Responses: `200` `application/json` -> PublicationResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Reviewed Intelligence Distribution

### `POST /v1/publication-distribution/acknowledgements`
- Summary: Acknowledge Publication Changes
- Auth: none
- Parameters:
  - `authorization` (header, optional): Authorization
- Request body: `application/json` -> ConsumerAcknowledgement
- Responses: `200` `application/json` -> unspecified, `422` `application/json` -> ApiErrorResponse
### `GET /v1/publication-distribution/changes`
- Summary: Publication Consumer Changes
- Auth: none
- Parameters:
  - `after` (query, optional): integer
  - `generation` (query, optional): integer
  - `limit` (query, optional): integer
  - `authorization` (header, optional): Authorization
- Responses: `200` `application/json` -> unspecified, `422` `application/json` -> ApiErrorResponse
### `POST /v1/publication-distribution/reset`
- Summary: Reset Publication Consumer
- Auth: none
- Parameters:
  - `authorization` (header, optional): Authorization
- Request body: `application/json` -> ConsumerReset
- Responses: `200` `application/json` -> unspecified, `422` `application/json` -> ApiErrorResponse
### `GET /v1/publication-distribution/status`
- Summary: Publication Consumer Status
- Auth: none
- Parameters:
  - `authorization` (header, optional): Authorization
- Responses: `200` `application/json` -> unspecified, `422` `application/json` -> ApiErrorResponse
### `GET /v1/teams/{team_id}/publication-consumers`
- Summary: List Publication Consumers
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `team_id` (path, required): string
- Responses: `200` `application/json` -> array[ConsumerResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/teams/{team_id}/publication-consumers`
- Summary: Register Publication Consumer
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `team_id` (path, required): string
- Request body: `application/json` -> ConsumerCreate
- Responses: `201` `application/json` -> ConsumerCreated, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/teams/{team_id}/publication-consumers/{consumer_id}`
- Summary: Revoke Publication Consumer
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `team_id` (path, required): string
  - `consumer_id` (path, required): string
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/teams/{team_id}/publication-consumers/{consumer_id}/archive`
- Summary: Archive Publication Consumer
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `team_id` (path, required): string
  - `consumer_id` (path, required): string
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/teams/{team_id}/publication-consumers/{consumer_id}/retire`
- Summary: Retire Publication Consumer
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `team_id` (path, required): string
  - `consumer_id` (path, required): string
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/teams/{team_id}/publication-consumers/{consumer_id}/rotate`
- Summary: Rotate Publication Consumer
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `team_id` (path, required): string
  - `consumer_id` (path, required): string
- Responses: `200` `application/json` -> ConsumerCreated, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/teams/{team_id}/publication-consumers/{consumer_id}/subscriptions`
- Summary: Subscribe Publication Consumer
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `team_id` (path, required): string
  - `consumer_id` (path, required): string
- Request body: `application/json` -> SubscriptionCommand
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Service-Accounts

### `GET /v1/iam/service-accounts`
- Summary: Get Service Accounts
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:service_accounts`
- Parameters:
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> ServiceAccountListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/service-accounts`
- Summary: Post Service Account
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:service_accounts`
- Request body: `application/json` -> ServiceAccountCreateRequest
- Responses: `201` `application/json` -> ServiceAccountResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/iam/service-accounts/{service_account_id}`
- Summary: Delete Disabled Service Account
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:service_accounts`
- Parameters:
  - `service_account_id` (path, required): string
  - `expected_revision` (query, required): integer
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/service-accounts/{service_account_id}`
- Summary: Get Service Account
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:service_accounts`
- Parameters:
  - `service_account_id` (path, required): string
- Responses: `200` `application/json` -> ServiceAccountResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/iam/service-accounts/{service_account_id}`
- Summary: Patch Service Account
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:service_accounts`
- Parameters:
  - `service_account_id` (path, required): string
- Request body: `application/json` -> ServiceAccountUpdateRequest
- Responses: `200` `application/json` -> ServiceAccountResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/service-accounts/{service_account_id}/credentials`
- Summary: Get Credentials
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:service_accounts`
- Parameters:
  - `service_account_id` (path, required): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> ServiceAccountCredentialListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/service-accounts/{service_account_id}/credentials`
- Summary: Post Credential
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:service_accounts`
- Parameters:
  - `service_account_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> ServiceAccountCredentialIssueRequest
- Responses: `201` `application/json` -> ServiceAccountCredentialIssueResponse, `400` `application/json` -> ApiErrorResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/service-accounts/{service_account_id}/credentials/{credential_id}/revoke`
- Summary: Post Revoke Credential
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:service_accounts`
- Parameters:
  - `service_account_id` (path, required): string
  - `credential_id` (path, required): string
- Request body: `application/json` -> ServiceAccountRevisionRequest
- Responses: `200` `application/json` -> ServiceAccountCredentialResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/service-accounts/{service_account_id}/credentials/{credential_id}/rotate`
- Summary: Post Rotate Credential
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:service_accounts`
- Parameters:
  - `service_account_id` (path, required): string
  - `credential_id` (path, required): string
  - `Idempotency-Key` (header, required): string
- Request body: `application/json` -> ServiceAccountCredentialIssueRequest
- Responses: `201` `application/json` -> ServiceAccountCredentialRotateResponse, `400` `application/json` -> ApiErrorResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/service-accounts/{service_account_id}/disable`
- Summary: Post Disable Service Account
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:service_accounts`
- Parameters:
  - `service_account_id` (path, required): string
- Request body: `application/json` -> ServiceAccountRevisionRequest
- Responses: `200` `application/json` -> ServiceAccountResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/iam/service-accounts/{service_account_id}/role-assignments`
- Summary: Get Role Assignments
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:service_accounts`
- Parameters:
  - `service_account_id` (path, required): string
- Responses: `200` `application/json` -> array[ServiceAccountRoleAssignmentResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/iam/service-accounts/{service_account_id}/role-assignments`
- Summary: Post Role Assignment
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:service_accounts`
- Parameters:
  - `service_account_id` (path, required): string
- Request body: `application/json` -> ServiceAccountRoleAssignmentRequest
- Responses: `201` `application/json` -> ServiceAccountRoleAssignmentResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/iam/service-accounts/{service_account_id}/role-assignments/{assignment_id}`
- Summary: Delete Role Assignment
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:service_accounts`
- Parameters:
  - `service_account_id` (path, required): string
  - `assignment_id` (path, required): string
  - `expected_revision` (query, required): integer
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `404` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Stats

### `GET /v1/stats/activity-heatmap`
- Summary: Get Activity Heatmap
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:stats`
- Parameters:
  - `days` (query, optional): integer
  - `feed_ids` (query, optional): Feed Ids
- Responses: `200` `application/json` -> ActivityHeatmapResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/stats/feed-timeseries`
- Summary: Get Feed Timeseries
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:stats`
- Parameters:
  - `days` (query, optional): integer
  - `feed_ids` (query, optional): Feed Ids
  - `top_feeds` (query, optional): integer
- Responses: `200` `application/json` -> FeedTimeSeriesResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/stats/overview`
- Summary: Get Stats Overview
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:stats`
- Parameters:
  - `days` (query, optional): integer
  - `feed_ids` (query, optional): Feed Ids
  - `feed_limit` (query, optional): Feed Limit
- Responses: `200` `application/json` -> StatsOverviewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/stats/signal-radar`
- Summary: Get Signal Radar
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:stats`
- Parameters:
  - `days` (query, optional): integer
  - `feed_ids` (query, optional): Feed Ids
- Responses: `200` `application/json` -> SignalRadarResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Tagging

### `POST /v1/tagging/reapply`
- Summary: Queue Tagging Reapply
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:tagging`
- Request body: `application/json` -> TaggingReapplyRequest
- Responses: `200` `application/json` -> TaggingReapplyResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/tagging/rules`
- Summary: Create Tagging Rule
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:tagging`
- Request body: `application/json` -> TaggingRuleWrite
- Responses: `201` `application/json` -> TaggingRuleResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/tagging/rules/preview`
- Summary: Preview Tagging Rule
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:tagging`
- Request body: `application/json` -> TaggingRulePreviewRequest
- Responses: `200` `application/json` -> TaggingRulePreviewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/tagging/rules/{rule_id}`
- Summary: Delete Tagging Rule
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:tagging`
- Parameters:
  - `rule_id` (path, required): string
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/tagging/rules/{rule_id}`
- Summary: Update Tagging Rule
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:tagging`
- Parameters:
  - `rule_id` (path, required): string
- Request body: `application/json` -> TaggingRuleWrite
- Responses: `200` `application/json` -> TaggingRuleResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/tagging/settings`
- Summary: Get Tagging Settings Bundle
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:tagging`
- Responses: `200` `application/json` -> TaggingSettingsBundleResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/tagging/settings`
- Summary: Update Tagging Settings
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:tagging`
- Request body: `application/json` -> TaggingSettingsUpdate
- Responses: `200` `application/json` -> TaggingSettingsResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Tags

### `GET /v1/tags`
- Summary: List Tags
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:tags`
- Responses: `200` `application/json` -> array[TagResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/tags`
- Summary: Create Tag
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:tags`
- Request body: `application/json` -> TagCreate
- Responses: `201` `application/json` -> TagResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Team Ai Governance

### `GET /v1/ai/team-governance/{team_id}`
- Summary: Get Admin Team Ai Governance
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:ai`
- Parameters:
  - `team_id` (path, required): string
- Responses: `200` `application/json` -> TeamAIGovernanceResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/ai/team-governance/{team_id}`
- Summary: Approve Team Ai Governance
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:ai`
- Parameters:
  - `team_id` (path, required): string
- Request body: `application/json` -> TeamAIGovernancePolicy
- Responses: `200` `application/json` -> TeamAIGovernanceResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/teams/{team_id}/ai-governance`
- Summary: Get Team Ai Governance
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:teams`
- Parameters:
  - `team_id` (path, required): string
- Responses: `200` `application/json` -> TeamAIGovernanceResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/teams/{team_id}/ai-governance`
- Summary: Select Team Ai Destination
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:teams`
- Parameters:
  - `team_id` (path, required): string
- Request body: `application/json` -> TeamAISelection
- Responses: `200` `application/json` -> TeamAIGovernanceResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Team Assessments

### `GET /v1/items/{item_id}/team-assessment`
- Summary: Get Team Assessment
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`
- Parameters:
  - `item_id` (path, required): string
  - `team_id` (query, required): string
- Responses: `200` `application/json` -> TeamAssessmentEnvelope, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/items/{item_id}/team-assessment`
- Summary: Queue Team Assessment
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `item_id` (path, required): string
- Request body: `application/json` -> TeamAssessmentCommand
- Responses: `202` `application/json` -> TeamAssessmentEnvelope, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/items/{item_id}/team-assessment/hunts/{hunt_id}`
- Summary: Review Team Hunt
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `item_id` (path, required): string
  - `hunt_id` (path, required): string
- Request body: `application/json` -> HuntReviewCommand
- Responses: `200` `application/json` -> TeamAssessmentEnvelope, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/items/{item_id}/team-assessment/hunts/{hunt_id}/investigation`
- Summary: Create Team Hunt Investigation
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`, `write:investigations`
- Parameters:
  - `item_id` (path, required): string
  - `hunt_id` (path, required): string
- Request body: `application/json` -> TeamAssessmentCommand
- Responses: `200` `application/json` -> TeamAssessmentEnvelope, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Team Hunts

### `GET /v1/teams/{team_id}/hunts`
- Summary: List Team Hunt Worklist
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`
- Parameters:
  - `team_id` (path, required): string
  - `status` (query, optional): Status
  - `ownership` (query, optional): string ('all', 'mine', 'unclaimed')
  - `order` (query, optional): string ('newest', 'oldest', 'due')
  - `priority` (query, optional): Priority
  - `overdue` (query, optional): boolean
  - `cursor` (query, optional): Cursor
  - `limit` (query, optional): integer
- Responses: `200` `application/json` -> HuntWorklistPage, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/teams/{team_id}/hunts/views`
- Summary: Get Team Hunt Views
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:teams`
- Parameters:
  - `team_id` (path, required): string
- Responses: `200` `application/json` -> HuntViewPage, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/teams/{team_id}/hunts/views/{view_id}`
- Summary: Delete Team Hunt View
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:teams`
- Parameters:
  - `team_id` (path, required): string
  - `view_id` (path, required): string
  - `expected_version` (query, required): integer
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/teams/{team_id}/hunts/views/{view_id}`
- Summary: Save Team Hunt View
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:teams`
- Parameters:
  - `team_id` (path, required): string
  - `view_id` (path, required): string
- Request body: `application/json` -> HuntViewWrite
- Responses: `200` `application/json` -> HuntViewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/teams/{team_id}/hunts/{assessment_id}/{hunt_id}/claim`
- Summary: Update Team Hunt Claim
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `team_id` (path, required): string
  - `assessment_id` (path, required): string
  - `hunt_id` (path, required): string
- Request body: `application/json` -> HuntClaimCommand
- Responses: `200` `application/json` -> HuntClaimResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/teams/{team_id}/hunts/{assessment_id}/{hunt_id}/reminder-acknowledgement`
- Summary: Acknowledge Hunt Review Reminder
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `team_id` (path, required): string
  - `assessment_id` (path, required): string
  - `hunt_id` (path, required): string
- Request body: `application/json` -> HuntReminderAcknowledgement
- Responses: `200` `application/json` -> HuntReviewSchedule, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/teams/{team_id}/hunts/{assessment_id}/{hunt_id}/schedule`
- Summary: Update Hunt Review Schedule
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:items`, `read:teams`, `write:teams`
- Parameters:
  - `team_id` (path, required): string
  - `assessment_id` (path, required): string
  - `hunt_id` (path, required): string
- Request body: `application/json` -> HuntReviewScheduleCommand
- Responses: `200` `application/json` -> HuntReviewSchedule, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Teams

### `GET /v1/teams`
- Summary: List Teams
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:teams`
- Parameters:
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> TeamListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/teams`
- Summary: Create Team
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Request body: `application/json` -> TeamCreate
- Responses: `201` `application/json` -> TeamResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/teams/admin`
- Summary: List Admin Teams
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:iam`
- Parameters:
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> TeamListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/teams/admin/{team_id}`
- Summary: Get Admin Team
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:iam`
- Parameters:
  - `team_id` (path, required): string
- Responses: `200` `application/json` -> TeamResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/teams/{team_id}`
- Summary: Get Team
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:teams`
- Parameters:
  - `team_id` (path, required): string
- Responses: `200` `application/json` -> TeamResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/teams/{team_id}`
- Summary: Update Team
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:teams`
- Parameters:
  - `team_id` (path, required): string
- Request body: `application/json` -> TeamUpdate
- Responses: `200` `application/json` -> TeamResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/teams/{team_id}/ai-context`
- Summary: Get Ai Context
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:teams`
- Parameters:
  - `team_id` (path, required): string
- Responses: `200` `application/json` -> TeamAIContextResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/teams/{team_id}/ai-context`
- Summary: Update Ai Context
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:teams`
- Parameters:
  - `team_id` (path, required): string
- Request body: `application/json` -> TeamAIContextUpdate
- Responses: `200` `application/json` -> TeamAIContextResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/teams/{team_id}/bindings`
- Summary: Update Team Bindings
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:iam`
- Parameters:
  - `team_id` (path, required): string
- Request body: `application/json` -> TeamBindingsUpdate
- Responses: `200` `application/json` -> TeamResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/teams/{team_id}/integrations`
- Summary: List Team Integrations
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:teams`, `write:notifications`
- Parameters:
  - `team_id` (path, required): string
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/teams/{team_id}/integrations/{webhook_id}/adopt`
- Summary: Adopt Team Integration
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:teams`, `write:notifications`
- Parameters:
  - `team_id` (path, required): string
  - `webhook_id` (path, required): string
- Request body: `application/json` -> AdoptIntegration
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/teams/{team_id}/integrations/{webhook_id}/configuration`
- Summary: Get Team Integration Configuration
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:teams`, `write:notifications`
- Parameters:
  - `team_id` (path, required): string
  - `webhook_id` (path, required): string
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/teams/{team_id}/integrations/{webhook_id}/configuration`
- Summary: Update Team Integration Configuration
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:teams`, `write:notifications`
- Parameters:
  - `team_id` (path, required): string
  - `webhook_id` (path, required): string
  - `expected_revision` (query, required): integer
- Request body: `application/json` -> NotificationWebhookWrite
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/teams/{team_id}/integrations/{webhook_id}/enabled`
- Summary: Set Team Integration Enabled
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:teams`, `write:notifications`
- Parameters:
  - `team_id` (path, required): string
  - `webhook_id` (path, required): string
- Request body: `application/json` -> IntegrationEnabled
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/teams/{team_id}/integrations/{webhook_id}/receiver-credentials`
- Summary: List Receiver Credentials
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:teams`, `write:notifications`
- Parameters:
  - `team_id` (path, required): string
  - `webhook_id` (path, required): string
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/teams/{team_id}/integrations/{webhook_id}/receiver-credentials`
- Summary: Issue Receiver Credential
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:teams`, `write:notifications`
- Parameters:
  - `team_id` (path, required): string
  - `webhook_id` (path, required): string
- Request body: `application/json` -> ReceiverCredentialWrite
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/teams/{team_id}/integrations/{webhook_id}/receiver-credentials/{credential_id}`
- Summary: Revoke Receiver Credential
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:teams`, `write:notifications`
- Parameters:
  - `team_id` (path, required): string
  - `webhook_id` (path, required): string
  - `credential_id` (path, required): string
- Responses: `200` `application/json` -> unspecified, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/teams/{team_id}/members`
- Summary: List Team Members
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:teams`
- Parameters:
  - `team_id` (path, required): string
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
  - `q` (query, optional): Q
- Responses: `200` `application/json` -> TeamMemberListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Tokens

### `GET /v1/tokens`
- Summary: List Tokens
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:tokens`
- Parameters:
  - `user_id` (query, optional): User Id
- Responses: `200` `application/json` -> array[ApiTokenResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/tokens`
- Summary: Create Token
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:tokens`
- Request body: `application/json` -> ApiTokenCreateRequest
- Responses: `201` `application/json` -> ApiTokenCreateResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/tokens/inventory`
- Summary: List Token Inventory
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:tokens`
- Parameters:
  - `user_id` (query, optional): User Id
  - `page` (query, optional): integer
  - `page_size` (query, optional): integer
- Responses: `200` `application/json` -> ApiTokenListResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/tokens/{token_id}`
- Summary: Revoke Token
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:tokens`
- Parameters:
  - `token_id` (path, required): string
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Users

### `GET /v1/users`
- Summary: List Users
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:users`
- Responses: `200` `application/json` -> array[UserAdminResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/users`
- Summary: Create User
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:users`
- Request body: `application/json` -> UserCreateRequest
- Responses: `201` `application/json` -> UserAdminResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/users/directory`
- Summary: List User Directory
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:users`
- Parameters:
  - `q` (query, optional): Q
  - `role` (query, optional): Role
  - `provisioning_source` (query, optional): Provisioning Source
  - `limit` (query, optional): integer
  - `offset` (query, optional): integer
- Responses: `200` `application/json` -> UserDirectoryResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/users/{user_id}`
- Summary: Get User
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:users`
- Parameters:
  - `user_id` (path, required): string
- Responses: `200` `application/json` -> UserAdminResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/users/{user_id}`
- Summary: Update User
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:users`
- Parameters:
  - `user_id` (path, required): string
- Request body: `application/json` -> UserUpdateRequest
- Responses: `200` `application/json` -> UserAdminResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `409` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/users/{user_id}/mfa/reset`
- Summary: Reset User Mfa
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:users`
- Parameters:
  - `user_id` (path, required): string
- Request body: `application/json` -> AdminMFAResetRequest
- Responses: `200` `application/json` -> AdminMFAResetResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Views

### `GET /v1/views`
- Summary: List Views
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:views`
- Parameters:
  - `team_id` (query, optional): Team Id
- Responses: `200` `application/json` -> array[SavedViewResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/views`
- Summary: Create View
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:views`
- Request body: `application/json` -> SavedViewCreate
- Responses: `201` `application/json` -> SavedViewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `DELETE /v1/views/{view_id}`
- Summary: Delete View
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:views`
- Parameters:
  - `view_id` (path, required): string
  - `expected_revision` (query, optional): Expected Revision
- Responses: `204`, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PATCH /v1/views/{view_id}`
- Summary: Update View
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:views`
- Parameters:
  - `view_id` (path, required): string
- Request body: `application/json` -> SavedViewUpdate
- Responses: `200` `application/json` -> SavedViewResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse

## Workspace

### `GET /v1/workspace/effective`
- Summary: Get My Effective Workspace
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:workspace`
- Responses: `200` `application/json` -> WorkspaceEffectiveResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/workspace/modules`
- Summary: Get Workspace Modules
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:workspace`
- Responses: `200` `application/json` -> WorkspaceRegistryResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/workspace/preferences`
- Summary: Get My Workspace Preferences
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:workspace`
- Responses: `200` `application/json` -> WorkspaceUserPreferenceResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/workspace/preferences`
- Summary: Put My Workspace Preferences
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:workspace_preferences`
- Request body: `application/json` -> WorkspaceUserPreferenceWriteRequest
- Responses: `200` `application/json` -> WorkspaceUserPreferenceResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/workspace/preferences/reset`
- Summary: Reset My Workspace Preferences
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:workspace_preferences`
- Request body: `application/json` -> WorkspaceUserPreferenceResetRequest
- Responses: `200` `application/json` -> WorkspaceUserPreferenceResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/workspace/role-policies`
- Summary: Get Workspace Role Policies
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:workspace`
- Responses: `200` `application/json` -> array[WorkspaceRolePolicyResponse], `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `GET /v1/workspace/role-policies/{role}`
- Summary: Get Workspace Role Policy
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `read:workspace`
- Parameters:
  - `role` (path, required): string
- Responses: `200` `application/json` -> WorkspaceRolePolicyResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `PUT /v1/workspace/role-policies/{role}`
- Summary: Put Workspace Role Policy
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:workspace`
- Parameters:
  - `role` (path, required): string
- Request body: `application/json` -> WorkspaceRolePolicyWriteRequest
- Responses: `200` `application/json` -> WorkspaceRolePolicyResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
### `POST /v1/workspace/role-policies/{role}/reset`
- Summary: Reset Workspace Role Policy
- Auth: ApiTokenBearer or SessionCookieAuth
- Token scopes: `write:workspace`
- Parameters:
  - `role` (path, required): string
- Request body: `application/json` -> WorkspaceRolePolicyResetRequest
- Responses: `200` `application/json` -> WorkspaceRolePolicyResponse, `401` `application/json` -> ApiErrorResponse, `403` `application/json` -> ApiErrorResponse, `422` `application/json` -> ApiErrorResponse, `503` `application/json` -> ApiErrorResponse
