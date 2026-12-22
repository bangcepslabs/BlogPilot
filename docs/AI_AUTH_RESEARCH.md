# Sign in with ChatGPT / SIWC research

> **Status:** Reconstructed on 2026-12-15. This is a new research summary, not a recovered copy of the prior text. The former file was valid UTF-8 but contained 1,237 literal ASCII `?` characters where Korean text had been lost. Its SHA-256 and an exact backup are recorded in `docs/PHASE_2_1_REPORT.md`; the backup is outside the Git working tree.

## Finding

OpenAI documents a separate Sign in with ChatGPT token-sharing flow for open-source and locally hosted apps. The flow can request an eligible user's ChatGPT plan for eligible Responses API requests. Its documented self-hosted VM workflow supports completing authorization on the browser's local machine and securely transferring the protected credential record to the VM. This documents a technical path for BlogPilot's open-source / self-hosted shape; it does not guarantee that a particular account, workspace, feature, or use case will be admitted.

No account was connected, OAuth client was registered, token endpoint contacted, model list requested, or inference sent during this phase. The app remains AI-disabled. The main decision blocker is that the official material does not expressly determine whether BlogPilot's unattended scheduled blog drafting is an eligible use, and ChatGPT-account credit settings can make usage incur extra charges. Do not enter Phase 2-2 until these matters are resolved and the account is explicitly configured to forbid credit usage and automatic credit purchases.

## Open-source registration differs from commercial SIWC registration

The open-source guide describes user-driven dynamic registration: an initial authorization uses `client_id=dynamic_agent_client`, `agent_name_hint`, and a stable `ext_agent_host_id`; the callback returns the issued client ID. `dynamic_agent_client` is only the registration entry point and must not be stored as the issued client ID. The direct OSS flow says it needs neither a client secret nor a partner API key.

The separate “Request a client ID” flow for website / commercial SIWC says access is offered to a select group of commercial partners, with a waitlist / interest form and OAuth app review. Do not apply that commercial client-registration process to the documented OSS dynamic flow. Conversely, do not assume that having a public repository or MIT license automatically grants access to every SIWC feature or any user's plan.

## Documented OAuth outline

- Authorization endpoint: `https://auth.openai.com/api/accounts/authorize`
- Token endpoint: `https://auth.openai.com/api/accounts/oauth/token`
- Production OIDC discovery document: `https://auth.openai.com/.well-known/openid-configuration`
- Production issuer: `https://auth.openai.com`; the discovery document supplies the JWKS URI (the current website guide example is `https://auth.openai.com/.well-known/jwks.json`).
- OSS loopback callback: HTTP on `127.0.0.1`; keep the exact scheme, host, path, and chosen port consistent between authorization and code exchange. The port may differ on later attempts. Do not substitute `localhost`.
- First-use parameters include `response_type=code`, identity scopes `openid profile email`, plan-use scopes `offline_access resource.invoke chatgpt.tokens.use.direct`, `resource=https://api.openai.com/v1`, fresh `state`, OIDC `nonce`, and PKCE `S256` challenge. First registration also includes the real app name as `agent_name_hint` and the stable host ID.
- Exchange the authorization code at the token endpoint with the issued `client_id`, the same `redirect_uri` and resource, and the PKCE verifier. The OSS flow is a public client; do not invent a client secret or API key.
- Verify `state` before exchanging. Validate the ID token signature through the issuer JWKS and check issuer, audience against the issued client ID, expiration, and the original nonce. Check the token response's granted scopes: a valid identity token without `chatgpt.tokens.use.direct` does **not** enable plan usage.

## Host, profiles, and session lifetime

`client_id` identifies the registration bound to the signed-in user and selected workspace. One client ID can be reused across hosts for that same account/workspace, but every host needs a distinct, stable, opaque `ext_agent_host_id`. Generate and persist it before first sign-in; do not use email or a user identifier. OpenAI recommends a JWK thumbprint URI, with `urn:uuid:<UUIDv4>` also supported. A public-key-derived host ID is currently only an identifier; the service does not prove possession of the matching private key.

With `offline_access`, the token response contains access, refresh, and ID tokens plus scopes and expiry metadata. The current token reference documents a one-hour access token and a 30-day rotating refresh token; each successful refresh replaces the refresh token and starts a fresh 30-day lifetime. Serialize refreshes for one session. For a self-hosted VM, the official guide says the VM should own later refreshes and use its own host ID. The guide also states that host-specific usage attribution and remote revocation for transferred sessions are not yet available.

## API path and preview restrictions

- `GET https://api.openai.com/v1/models` returns the selected account's model catalog. The documented example displays entries where `visibility == "list"` and sends the selected `slug` to inference. **Do not call it in Phase 2-1.**
- `POST https://api.openai.com/v1/responses` is the documented inference route, authenticated with the SIWC OAuth access token as a bearer token. Do not use ChatGPT `backend-api` routes or a conventional API-key provider.
- Each request must use `store=false`, `stream=true`, and an `input` array. Process through `response.completed`; handle `response.failed`, `response.incomplete`, explicit stream errors, and a stream ending without completion as failures.
- The current Preview limitations page disallows the `background` parameter and several other fields, requires the prompt context in `input`, and says to use `instructions` or developer messages rather than an explicit system-role message. It lists image generation, file search, Code Interpreter, native computer use, hosted MCP/connectors, and `tool_search` as unsupported in this flow.
- Do not enable automatic request retry. Keep endpoints fixed, set bounded connect/read timeouts, do not auto-switch billing paths, and do not infer a usage reset time.

## Usage, credits, and terms

OpenAI's current help material says Plus is among the plans whose eligible usage can be shared with supported apps. SIWC app use counts against account usage; an app limit is a cap, not a separate usage pool. On personal plans, available credits can be used after included limits only when the account has separately allowed apps to use credits. Automatic reload is a distinct account setting and can charge the default payment method to replenish credits. Turning off automatic reload alone does not prevent use of credits already held. Availability, account eligibility, and limits vary; the user's settings were not inspected or changed.

The OpenAI Terms of Use also prohibit automatically or programmatically extracting data or Output and prohibit representing generated output as human-generated. The SIWC developer docs explicitly describe an API request path, but they do not expressly resolve whether BlogPilot's unattended scheduler for recurring blog drafts is eligible. Treat that as an unresolved policy / eligibility question; keep scheduling and automatic publication disabled and seek authoritative clarification before unattended use.

## Source register

All sources below were opened and checked on 2026-12-15. Product and usage details can change; recheck immediately before any future implementation.

- [Sign in with ChatGPT overview](https://developers.openai.com/siwc)
- [Open-source app plan usage overview](https://developers.openai.com/siwc/token-sharing-open-source)
- [Open-source registration and sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in)
- [Accounts and sessions](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions)
- [Models and inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)
- [Self-hosted VMs](https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms)
- [Errors and recovery](https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery)
- [Token reference](https://developers.openai.com/siwc/token-sharing-open-source/token-reference)
- [UI/UX guidelines](https://developers.openai.com/siwc/ui-ux-guidelines)
- [Preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)
- [Request a client ID (commercial SIWC flow)](https://developers.openai.com/siwc/request-client-id)
- [OpenAI Terms of Use](https://openai.com/policies/terms-of-use/)
- [Using your ChatGPT plan in other apps](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites)
- [ChatGPT Plus and Pro rate card / credits](https://help.openai.com/en/articles/12642688-chatgpt-rate-card-plus-and-pro-plans)
- [Windows Credential Locker](https://learn.microsoft.com/en-us/windows/apps/develop/security/credential-locker)
- [Windows DPAPI CryptProtectData](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)
