# SIWC credential security design

**Status:** Proposed controls only; no credential, token, OAuth state, or secret was created or moved.

## Data to protect

Treat the access token, rotating refresh token, retained ID token, PKCE verifier, OAuth state, nonce, issued `client_id`, and host ID as confidential or security-sensitive. The `client_id` and `ext_agent_host_id` are identifiers rather than passwords, but keep them out of unnecessary logs and do not combine one account's tokens with another registration. Never store credentials in browser local storage or expose them through the status API.

## Windows development host

- Prefer Windows user-scoped DPAPI or an application credential vault, accessed by the same Windows user that owns the local development process. Microsoft documents that normal `CryptProtectData` data is typically decryptable only by the same logon user and same machine; it is not a transport-encryption scheme.
- Windows Credential Locker is intended for application credentials and is preferable to plaintext app settings. Credential Locker guidance says not to persist credentials in plaintext app data.
- Do not use machine-wide DPAPI scope unless a concrete multi-user need is separately threat-modeled; it broadens which local accounts can decrypt data.
- DPAPI-protected Windows ciphertext is not portable to Ubuntu. Decrypt only inside the authorized process and send a credential transfer only through a protected, authenticated SSH channel, without writing plaintext to a shared staging path or including it in command arguments, environment dumps, terminal history, logs, or clipboard.

## Ubuntu / Docker host

- The official SIWC guide shows a local protected credential file under an app-specific configuration directory with owner-only Unix mode `0600` and atomic writes. Use a dedicated directory owned by the non-root app UID (current container UID 999) and directory mode `0700`.
- Keep credentials in a dedicated mount / host secret store separate from `blogpilot_data` and the SQLite database. The current container has a read-only root FS, which can remain read-only if a separately mounted credential store provides the minimal writable state needed for rotation.
- Keep any encryption key outside the credential-data volume and outside the image, `.env`, build args, environment dumps, and source control. The host-side key storage / key recovery mechanism for a self-managed Ubuntu Compose installation is **not yet selected or tested**; do not claim a plaintext bind-mounted secret or Compose file secret is encrypted at rest.
- Write a replacement credential record to a same-directory temporary file with restrictive permissions, flush it, then atomically replace the old record. Update the access token, refresh token, expiry, and scopes as one unit. Serialize refreshes using a lock that is effective for the single host process.
- Do not include tokens in application logs, exceptions, tracebacks, HTTP status endpoints, support exports, Docker labels, image layers, or test fixtures. Redact `Authorization` headers and any authorization URL containing `id_token_hint`.
- Permit only the intended BlogPilot process to read the secret mount. Keep Docker socket, privileged mode, host networking, public port exposure, and root access absent.

## Windows-to-Ubuntu transfer / ownership

The official self-hosted VM guide permits transferring the protected SIWC credential record over a secure channel such as SSH. Complete OAuth locally because the loopback callback returns to the browser-running machine. Assign the Ubuntu VM a distinct stable host ID before import. After the protected record is installed, the VM becomes the sole refresh owner; do not let the Windows copy continue to refresh the same rotating token. Do not reuse credentials from Codex CLI or another OpenAI app.

The official guide notes that host-specific usage attribution and remote revocation for transferred sessions are not yet available. The user must understand this before any future transfer. Revocation / sign-out design must use the revocation endpoint from OIDC discovery and accurately report if a network failure prevents confirmed remote revocation.

## Recovery and lifecycle

- Keep a tested recovery/re-authentication process that does not copy backups into Git. Backups must be encrypted under a separate key and have restricted retention; restoring credentials must not create concurrent refresh owners.
- A terminal unusable-refresh-token result such as `invalid_grant` requires stopping the request path and interactive reauthorization chosen by the user. Temporary timeout or 5xx does not by itself justify deleting a credential record.
- Record only non-secret audit facts such as account-profile ID, host ID, timestamps, outcome code, and request ID. Never log token contents or PKCE verifier/state/nonce values.

## Sources checked 2026-12-15

- [SIWC registration and local credential record](https://developers.openai.com/siwc/token-sharing-open-source/sign-in)
- [Accounts, rotating refresh, and token protection](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions)
- [Self-hosted VM transfer and refresh ownership](https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms)
- [Token lifetime reference](https://developers.openai.com/siwc/token-sharing-open-source/token-reference)
- [Windows Credential Locker](https://learn.microsoft.com/en-us/windows/apps/develop/security/credential-locker)
- [Windows CryptProtectData / DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)
- [Windows DPAPI example and cross-machine limits](https://learn.microsoft.com/en-us/windows/win32/SecCrypto/example-c-program-using-cryptprotectdata)
