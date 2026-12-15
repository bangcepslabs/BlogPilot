# SIWC usage and billing guard design

**Status:** Design only; no account settings or billing configuration were accessed or changed.

## Key finding

SIWC is not the same as an OpenAI API key. Eligible requests made with an authorized ChatGPT plan token draw on account usage; they are not automatically free of all extra charges. OpenAI's current Help Center says personal-plan app usage may consume available credits after included usage if the user separately allows apps to use credits. Automatic credit reload is a separate control and can charge the default payment method. Disabling reload alone does not stop usage of credits already present.

An app cap is a limit over the user's overall usage, not a separate quota. The current account's availability, remaining allowance, app cap, credit-use permission, credit balance, and automatic-reload setting are unknown because we did not sign in.

## No-extra-charge preconditions for any future inference

Before enabling the SIWC provider, the user would need to inspect their own ChatGPT **Settings → Usage** and confirm all of the following without relying on application defaults:

1. ChatGPT plan use is explicitly enabled for BlogPilot, and an appropriately low BlogPilot app limit is saved.
2. The account setting allowing connected apps to use credits after included usage is **off**.
3. Automatic credit reload / purchase is **off**.
4. The user has accepted that included ChatGPT plan allowance will be consumed by eligible requests and understands that usage is shared / limited by the account and per-app controls.
5. The app never offers an API key, paid API, fallback provider, credits purchase, or silent billing switch.

These settings and confirmations are not machine-verifiable from the documented SIWC token response. Therefore code-only checks cannot guarantee no additional spend. If the user cannot confirm the account controls or does not accept consumption of their included allowance, keep AI disabled. This phase did not interact with the account settings.

## Application guard requirements

- Require valid identity, the exact granted `chatgpt.tokens.use.direct` and `resource.invoke` scopes, and explicit per-feature user consent before any request.
- Default the provider, scheduler, external requests, image generation, auto-publish, paid API, fallback, and automatic credit purchase to disabled. Never add an API key path.
- Use the documented fixed `/v1/responses` route only; send `store=false`, `stream=true`; disable SDK retries and any automatic retry after ambiguous, partial, rate-limited, or failed outcomes.
- Enforce an application request cap as a secondary safety limit. Make clear it does not reveal or reserve the user's total usage and cannot replace account-level app/credit settings.
- If a plan-use permission is missing, admission fails, or a usage limit is reached, stop and present a status. Never switch billing path or request that credits be purchased. A user may manually review ChatGPT Settings → Usage.
- Do not infer a reset window. Use only a reset time the account explicitly shows; do not repeatedly try to learn whether usage has returned.
- Require human review of generated drafts. Keep publishing independent and manual.

## Relevant errors

- `subscription_sharing_usage_limit_exceeded`: HTTP 429; pause new requests and do not infer reset time.
- `subscription_sharing_usage_unavailable`: HTTP 503; preserve the connection and stop this operation.
- `subscription_sharing_user_not_eligible`: HTTP 403; explain the restriction and stop.
- Missing `chatgpt.tokens.use.direct`: identity may be valid, but plan usage is not authorized; do not infer.
- `chatpass_v2_scope_not_authorized` / `chatpass_v2_invalid_authorization_context`: stop with no paid fallback.

## Decision

**A zero-extra-charge guarantee cannot currently be made from BlogPilot's code alone.** The account-level credit permission, automatic reload, and usage limits must be confirmed by the account owner. As a result, the Phase 2-2 OAuth/inference step remains blocked. No setting was changed and no credit purchase was attempted.

## Official sources checked 2026-12-15

- [Use your ChatGPT plan in other apps and sites](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites)
- [ChatGPT Rate Card: Plus / Pro credits, reload, and usage](https://help.openai.com/en/articles/12642688-chatgpt-rate-card-plus-and-pro-plans)
- [SIWC UI/UX usage guidance](https://developers.openai.com/siwc/ui-ux-guidelines)
- [SIWC errors and recovery](https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery)
