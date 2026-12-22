# Masking prompts before AI provider submission

An operator can mask selected text in every chat-completions request, including
named and legacy providers, research, report generation, article enrichment,
daily briefs, team assessments, connection tests and contract probes. The shared
client applies the rules again on every retry before constructing the HTTP body.

## Configure and verify

Leave `AI_REDACTION_PATTERNS_JSON` empty to keep the original behavior. Supply a
nonempty JSON array of 1–64 Python regular expressions to enable masking. Protect
the deployment configuration. Do not put actual credentials in the rules. For
example, these synthetic patterns match internal ticket numbers and addresses
at one example mail domain. Single quotes are for the Compose environment file.

```dotenv
AI_REDACTION_PATTERNS_JSON='["(?i)internal-ticket-[0-9]+","(?i)[a-z0-9._%+-]+@staff[.]example"]'
```

JSON escapes a regex backslash as `\\`. Expressions are case sensitive unless a
flag such as `(?i)` changes that. Matching is per text field. Include the complete
sensitive value in the match. Capturing groups do not restrict masking. Every
rule sees the original field, and overlapping matches from different rules are
merged. Each match becomes `***`, or `*` for a match shorter than three characters.

Use the backend environment with the proposed variable exported to verify a
synthetic case before enabling the policy. This check uses no model or network.

```bash
cd backend
AI_REDACTION_PATTERNS_JSON='["(?i)internal-ticket-[0-9]+","(?i)[a-z0-9._%+-]+@staff[.]example"]' python - <<'PY'
from app.core.config import get_settings
from app.services.ai_redaction import redact_messages

messages = [{"role": "user", "content": '{"summary":"internal-ticket-123 for demo@staff.example"}'}]
masked = redact_messages(messages, get_settings().ai_redaction_patterns_json)
assert masked[0]["content"] == '{"summary":"*** for ***"}'
PY
```

Drain pending AI work before changing or rolling back a policy. Apply the same
setting to the API, scheduler and every worker, then recreate the processes
together. Settings are loaded at process startup. A mixed deployment can still
send requests under its old rules. Roll back to the last approved ruleset and
repeat the synthetic check before restarting work. No schema change is needed.

## Scope and limits

- System messages are plain text. For application JSON prompts, strings are
  decoded individually before matching, so Unicode and quote escaping do not
  hide those characters. If masking would change a JSON key or number, the
  entire request stops to preserve the structured contract. A rule cannot
  span fields, separate messages, article chunks or multiple model calls.
- Matching covers the text selected for submission. Encodings inside a value,
  split identifiers, alternate spellings and information inferred from context
  can evade literal patterns. Verify patterns against representative examples.
  Keep data-handling access, provider restrictions and [connector destination
  controls](../reference/outbound-request-budgets.md) in place.
- Model names, authentication headers and provider routing remain unchanged.
  Masking leaves original records, user prompts, local evidence and earlier
  history intact. Responses are not passed back through these regexes. Separate
  external MCP calls, exports, SMTP and webhooks retain their own policies.
- Grounding and exact-quote checks use original local evidence. A quotation
  containing a mask can fail validation. No fallback resubmits an unmasked
  source. Select narrower patterns or omit that evidence. Operations retain
  their normal authorization and usage accounting. Request fingerprints bind
  both the source and effective rules, so a saved request under different rules
  cannot silently resume the same attempt.
- Configuration is limited to 65,536 characters with up to 4,000 characters
  per expression. Each submission allows 256 messages, 2,000,000 characters,
  50,000 fields, 50,000 matches and a 16,000,000-byte evaluator input. The
  [isolated evaluator](../reference/custom-regex-execution.md) applies a 50 ms
  per-rule and 400 ms matching budget, with a one-second subprocess timeout.
  The masked request must still fit the original token estimate and the model
  context limit.

Invalid JSON, invalid patterns, expressions matching empty input and a missing
evaluator prevent startup when the policy is enabled. A zero-width match on
actual data, input or time overflow, invalid structured input or evaluator
failure blocks that request. Check AI usage for `redaction_failed` and the
`not_sent` outcome. Diagnostics exclude the prompt and the pattern. Review
configuration and retry deliberately after correcting the cause. Existing
uncertain receipts still require [normal reconciliation](ai-workflow-recovery.md).
