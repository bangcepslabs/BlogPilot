# SIWC eligibility assessment for BlogPilot

**Checked:** 2026-12-15. This is a documentation review only; no account, application, or OAuth endpoint was accessed.

## Conclusion

BlogPilot's public MIT-licensed, self-hosted design matches the **category described by OpenAI's open-source / locally hosted app docs**, including a specific self-hosted VM workflow. A personal Plus plan is among the plan types OpenAI currently describes for eligible app usage. These are category-level matches, not an assurance that BlogPilot, the user's ChatGPT account/workspace, or a scheduled generation workflow will be admitted.

| Use case | Official evidence | Assessment |
|---|---|---|
| Individually developed open-source app | OpenAI has a distinct OSS flow for open-source apps, dynamic per-user registration, and eligible Responses API plan usage. | Within the documented category. Public code or MIT alone does not establish approval or successful usage. |
| MIT license | OpenAI describes OSS apps but does not list an exhaustive license allowlist in the reviewed SIWC pages. | MIT is consistent with OSS; no license-specific SIWC guarantee found. |
| Personal self-hosted Ubuntu VM / Docker | The official self-hosted VM guide covers running an open-source app on a remote VM, secure transfer of its protected credential file, and server-owned refresh. | Technically documented for a personal VM. Ubuntu and Docker are not named separately; treat as a design match, not platform certification. |
| Authenticate in Windows, then move to Ubuntu | SIWC says `127.0.0.1` callback reaches the computer running the browser, not a remote VM; it explicitly directs completing OAuth locally and transferring the protected credential file over SSH. | Explicitly documented pattern. The VM must use its own stable host ID and own future refreshes. Never copy Windows DPAPI ciphertext expecting Ubuntu to decrypt it. |
| One ChatGPT Plus account | Help Center lists Plus among plans whose eligible usage may be used by supported apps. SIWC's OSS flow requires account consent and a granted usage scope. | Plan type appears eligible, but account/workspace, feature availability, credit preference, and admission remain unverified without sign-in. |
| User-requested blog text | SIWC docs describe eligible Responses API requests; the OpenAI Terms require human evaluation as appropriate and prohibit claiming AI output was human-generated. | A direct request for a draft fits the documented request pattern, subject to actual account entitlement and policies. Blog-specific endorsement is not stated. Human review before use/publication remains part of the product design. |
| Unattended recurring scheduler | The reviewed SIWC docs do not explicitly approve unattended scheduled content generation. The Preview limitations exclude Responses `background` mode; that alone does not answer whether recurring foreground API requests are eligible. Terms prohibit automatic/programmatic extraction of data or Output. | **Unresolved.** Do not enable APScheduler-driven inference until OpenAI confirms this exact use case. |
| Commercial / remotely hosted service | The OSS docs direct paid or remotely hosted apps to an interest form; the separate client-ID page describes selected commercial partners and review. | Not the intended BlogPilot deployment. Any future multi-user or third-party hosted offering needs separate review. |

## Registration distinctions

The commercial website SIWC client-ID path is a limited partner flow with an interest form, organization OAuth-app access, and review. The OSS plan-usage guide instead describes dynamic first-use registration using the literal entry point `dynamic_agent_client`; the callback issues a user/workspace-bound client ID. That initial sentinel is not saved or used in token exchange. The documented OSS direct flow says it needs no client secret or partner API key.

No interest form was submitted and no OAuth app was registered. If a future OSS run is blocked or the scheduled use case remains unclear, use the official [SIWC interest form](https://openai.com/form/sign-in-with-chatgpt-interest/) only if the question falls within its commercial-partner scope; otherwise ask OpenAI through an official developer support channel. No inquiry has been sent.

## Decision

**Phase 2-2 is blocked.** Before authentication or inference, resolve whether unattended scheduled generation is allowed and verify the account's explicit no-credit and no-auto-reload settings. Neither question can be resolved by code inspection or the static documentation alone. No login or account setting was accessed in this phase.

## Official sources

- [Open-source plan usage overview](https://developers.openai.com/siwc/token-sharing-open-source)
- [Registration and sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in)
- [Self-hosted VMs](https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms)
- [Commercial client-ID process](https://developers.openai.com/siwc/request-client-id)
- [UI/UX guidelines](https://developers.openai.com/siwc/ui-ux-guidelines)
- [Preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)
- [Terms of Use](https://openai.com/policies/terms-of-use/)
- [Use your ChatGPT plan in other apps](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites)
