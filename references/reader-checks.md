# Reader checks in 1.1.1

The signed-in OpenAI reader is enabled by default for selected, authorized primary PDFs. It sends page text and images to the OpenAI model service. SI stays local. Explicit local-only instructions and platform controls take precedence. Use only an approved OpenAI configuration. A nonstandard OPENAI_BASE_URL blocks production.

For diagnosis only, run `python -B scripts/preflight_reader.py`. This performs a small, billable or quota-consuming model check without any paper input and prints a sanitized result with the executable path. Normal extraction runs this check automatically on the first live call in a fresh temporary directory. Concurrent workers share the outcome. The probe is separate from the paper token totals. No CLI state, prompts or raw stderr are exported by this check.

| Signal | Host response |
|---|---|
| permission_required | Ask for scoped access for the failed command through the host. Keep the child CLI read-only. |
| login_unavailable | The sandbox may hide a valid login. Request a scoped external login-status check before recommending sign-in. |
| login_required, service_denied | Check account and service access. Never log credentials. |
| cli_missing, cli_incompatible | Resolve the CLI or its supported flags before retrying. |
| network_error, rate_limited | Resolve transport or quota issues after bounded retries. |
| reader_override, provider_override | Check the intended backend and authorization. Do not silently change destinations. |
| usage_incomplete, smoke_failed | Stop on a missing turn completion, missing review or unexpected probe reply. |

The host manages approval. A plain terminal invocation fails with a diagnostic and cannot display a Codex approval dialog. Do not elevate a whole shell or grant blanket permission. If a separate grant is needed, one example is “Allow the signed-in Codex CLI to read the text and page images of these three primary PDFs via OpenAI and access its runtime for this batch? SI stays local.”

A successful production artifact has `reader_mode=codex`. Under `summary.review`, inspect `reader.backend`, `preflight`, `usage_status`, `completed_calls`, `verified_batches` and `resumed_batches`. When all data comes from cache or checkpoints, preflight may be not_run. A completed turn may omit usage or a model ID. Incomplete usage is explicitly labeled, never estimated. Strict mode requires an additional completed review turn for every page batch. The reviewer sees the draft. This verifies execution, not scientific accuracy.

Only an explicitly requested synthetic developer test may supply both `--test-adapter` and `DISTILL_PDF_READER`. Test output is marked `reader_mode=test_only` and cannot count as a production reading. No automatic fallback exists. Version 1.1.0 caches cannot establish the new completion checks and will be refreshed.
