# SIWC authentication and inference design

**Design only. No authentication code, OAuth request, token exchange, model-list call, or inference was performed.** Revalidate these details against OpenAI's current documentation before implementing a later phase.

## Registration / callback sequence

1. Require an explicit, interactive user action to begin. Keep AI disabled until the connection is fully verified and the account has opted into ChatGPT plan usage.
2. Generate a stable, opaque `ext_agent_host_id` before first sign-in. The OSS guide recommends a JWK thumbprint URI derived from a host public key or supports `urn:uuid:<UUIDv4>`. Store one ID per host; never use PII.
3. Start a short-lived callback listener on the browser-running machine at HTTP loopback `127.0.0.1`. The path and selected port must exactly match the authorization and exchange URIs; the URI may use a different port next time, but not `localhost` or a changed path. A callback on Windows cannot reach the remote Ubuntu VM.
4. For new OSS registration, open the system browser at `https://auth.openai.com/api/accounts/authorize` with `client_id=dynamic_agent_client`, the real and consistent `agent_name_hint`, the host ID, `response_type=code`, `redirect_uri`, `resource=https://api.openai.com/v1`, scopes `openid profile email offline_access resource.invoke chatgpt.tokens.use.direct`, fresh random `state`, fresh OIDC `nonce`, and PKCE `code_challenge_method=S256` plus base64url SHA-256 challenge. URL-encode parameter values. Existing registrations reuse their issued client ID and omit the initial registration name hint.
5. Validate the callback's state and OAuth error before use. For initial registration, require the issued client ID in the callback and save that ID (not `dynamic_agent_client`) alongside the validated identity and workspace context. Reject a mismatched client ID on a return flow.
6. POST a form-encoded authorization-code grant to `https://auth.openai.com/api/accounts/oauth/token` with the issued client ID, code, same redirect URI and resource, and PKCE verifier. No client secret is used in this documented OSS public-client flow.
7. Load OIDC metadata from `https://auth.openai.com/.well-known/openid-configuration`; use its issuer and `jwks_uri`, not token-controlled URLs. Validate signature, algorithm, issuer, audience, expiry, issued-at, subject, and nonce. Keep unknown claims opaque.
8. Enable plan usage only if the token response's **granted** scopes include `chatgpt.tokens.use.direct` and `resource.invoke`, the identity matches the selected account, and the user has explicitly consented. If the scope is absent, leave identity sign-in separate and prohibit AI requests. Do not offer an API-key or paid fallback.

The SIWC UI/UX guidance calls for a one-time confirmation when ChatGPT plan usage is first enabled, a clear indication near the generation action while the plan is in use, and a nearby link to ChatGPT usage controls. Explain that app-level usage limits cap the account allowance and that usage/credits are governed by the user's account settings.

## Separate Windows and Ubuntu hosts

The OpenAI self-hosted VM guide describes authorizing on the computer running the browser, transferring the protected credential record over SSH, and allowing the VM to own later refreshes. For one account/workspace, the issued client ID may be shared between hosts, but Windows and Ubuntu must have distinct stable host IDs. Do not run simultaneous refresh owners for the same credential record. Do not transfer Codex CLI credentials or read/reuse any other Codex login state.

Any transfer helper must avoid writing a plaintext token file to a shared staging directory, command-line argument, shell history, logs, clipboard, browser storage, or repository. This design has not tested the transfer or added an SSH utility.

## Model selection and requests

- After an account is connected and usage is explicitly enabled, fetch the account-specific model catalog from `GET https://api.openai.com/v1/models`; use only listed models and use the returned slug, rather than hard-coding a model. This endpoint call is not inference, but it still sends a user token and is not permitted in Phase 2-1.
- Use only `POST https://api.openai.com/v1/responses` with the SIWC OAuth bearer token. Never use ChatGPT `backend-api` routes.
- Set `store=false`, `stream=true`, and send all context in an `input` array. Follow Preview limitations: use `instructions` or developer messages, not an explicit system-role item; do not send unsupported request fields such as `background`, `previous_response_id`, `temperature`, `max_output_tokens`, `metadata`, or `tool_search`.
- Disable SDK retry (`max_retries=0`), set finite connect/read timeouts, and use a fixed HTTPS API origin. Do not automatically retry an ambiguous or partially streamed request: it may duplicate usage. Treat only `response.completed` as success; `response.failed`, `response.incomplete`, error events, timeout, or EOF before completion are failures that require review.
- Do not expose tool execution, image generation, hosted MCP, file search, Code Interpreter, or service-tier selection. They are unnecessary for first text drafting and some are explicitly unsupported in this preview.

OpenAI also documents a Codex app-server path that accepts an OAuth access token authorized for ChatGPT plan usage. That path is not selected for BlogPilot. If evaluated later, the app must obtain the SIWC token itself and own token renewal; never read or reuse Codex CLI's private authentication store.

## Refresh and logout

`offline_access` is required for a refresh token. Current token reference: access token expires after 1 hour; refresh token after 30 days; each successful refresh returns a replacement refresh token. Refresh sufficiently before access expiry, serialize refresh operations per profile, atomically replace access token, refresh token, expiry, and granted scopes as one record, and never run Windows and Ubuntu refreshes concurrently. On `invalid_grant`, stop requests and require interactive reauthorization with the retained issued client ID; do not retry the same grant. A future logout should use the revocation endpoint discovered from OIDC metadata and then clear local credential records only after the user chooses sign-out.

## Error gate

| Error | Documented meaning / required handling |
|---|---|
| `subscription_sharing_user_not_eligible` (403) | User, workspace, or policy not eligible. Stop; do not repeat the request or loop OAuth. |
| `subscription_sharing_usage_limit_exceeded` (429) | Stop new requests; direct user to ChatGPT Settings → Usage. Do not guess reset time or automatically purchase credits. |
| `subscription_sharing_usage_unavailable` (503) | Usage service unavailable. Preserve credentials and do not proceed; any later retry must be deliberate and bounded. |
| `subscription_sharing_unsupported_capability` (400) | Inspect exact error parameter; do not retry same unsupported request. |
| `subscription_sharing_route_not_supported` (403) | Verify method and exact `/v1/responses` route; never switch to an undocumented route. |
| `subscription_sharing_invalid_user` (401) | Stop and preserve request ID; reauthenticate only when the user chooses. |
| `chatpass_v2_scope_not_authorized`, `chatpass_v2_invalid_authorization_context` (403) | Stop; check exact client/grant configuration; no billing fallback. |
| `invalid_grant` | Discard an expired/reused authorization code or terminally unusable refresh token and start a new interactive flow only after user action. |
| `invalid_client` | Configuration failure; stop and correct only through the official registration process. |
| Admission HTTP 401 / 403 / 503 | Before a stream, body may not use a standard API error object. Preserve status, sanitized diagnostic body, and request ID. Do not infer scope success from HTTP 200 OAuth alone. |
| Network timeout / unknown outcome | Mark generation outcome unknown and do not automatically reissue; show a manual reconciliation action. |

The official error page also lists `subscription_sharing_user_unavailable` as a 503. Keep parsing behavior tolerant of additional error codes and body shapes, without automatically retrying or changing billing route.

## Current implementation decision

This document is a proposal only. The project currently has `DisabledAIProvider` and a test-only, network-free mock. Do not add an OAuth client, real HTTP provider, model request, credential schema, or scheduler job until Phase 2-2 is separately authorized and eligibility / billing gates are cleared.

## Sources checked 2026-12-15

- [OSS registration and sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in)
- [Models and inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)
- [Accounts and sessions](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions)
- [Self-hosted VMs](https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms)
- [Token reference](https://developers.openai.com/siwc/token-sharing-open-source/token-reference)
- [Errors and recovery](https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery)
- [Preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)
