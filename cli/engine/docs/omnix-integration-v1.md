# Omnix integration v1: CLI implementation notes

**Status:** Device sign-in and project linking are implemented in Omnix #219 and Omnix-CLI #47. Remote execution supports typed `plan`, `build`, `qa`, and `repair` capability v1 requests through durable Omnix sessions. Local task and local plan references that cannot be mapped safely are rejected.

The canonical ownership model and protocol contract live in the [Omnix + Omnix CLI Integration RFC v1](https://github.com/bibek200620/Omnix/blob/main/docs/integrations/omnix-cli-integration-rfc-v1.md), tracked by [Omnix #218](https://github.com/bibek200620/Omnix/issues/218) and [Omnix-CLI #46](https://github.com/bibek200620/Omnix-CLI/issues/46). The canonical [session request schema](https://github.com/bibek200620/Omnix/blob/main/docs/integrations/v1/session-request.schema.json) and [run event schema](https://github.com/bibek200620/Omnix/blob/main/docs/integrations/v1/run-event.schema.json) are maintained in Omnix to avoid two sources of truth. This note records how that contract applies to the Python CLI in `cli/engine/`.

## CLI-owned state

- `StateManager` remains the owner of the local `.project/` directory and all detailed project, plan, execution, build, QA, repair, and artifact state.
- Local project files, source, provider configuration/credentials, full prompts/logs, and full artifact contents remain on the device by default.
- Local CLI workflows remain available without login, a linked project, or Omnix connectivity.
- V1 must add a stable local project ID without breaking existing `.project/` files; local run IDs already belong to CLI execution records. Omnix-issued linked-project/session IDs are stored as opaque correlation IDs and do not grant access by themselves.

## Device sign-in and project linking

- Run `omnix login` from an initialized project. The CLI opens the Omnix device approval page and polls until approval or the 10-minute device code expires.
- Approval is tied to the signed-in Omnix user. The CLI then receives a 15-minute opaque access token and a rotating 30-day refresh token. The database stores only SHA-256 hashes; tokens are stored on the client only in the operating-system credential store. If no supported secure keyring is available, login fails without writing credentials to `.project`, `.env`, or another plaintext file.
- Run `omnix link` to choose a workspace or pass `--workspace-id`. Linking rechecks current workspace access in Omnix. `omnix status` shows reachability, link state, and protocol/capability compatibility; `omnix unlink` removes the link; `omnix logout` revokes the device and removes its local credential.
- Omnix Settings → CLI Devices lists approved devices and lets the account owner revoke them. Each protected CLI integration request rechecks the device token, expiry, current workspace membership, and allowed scope. Login requests `workspace:read`, `workspace:write`, `project:link`, and `sessions:execute`. Previously approved devices retain their granted scopes.
- The local project UUID is stored in `.project/omnix_project.json` and contains no credential. Existing `.project/` files remain readable without migration. Set `OMNIX_API_URL` only when using a trusted development endpoint; non-local endpoints must use HTTPS.
- `omnix login`, `link`, `unlink`, `status`, and `logout` are optional. All other local CLI workflows continue to work offline without an Omnix account.

## Remote request handling

- The CLI initiates outbound HTTPS polls; v1 does not open a local network listener. Run `omnix sessions work` to poll once. Each delivered build asks for local confirmation; `--yes` is available for explicitly unattended operation.
- The CLI advertises protocol and capability versions. It accepts only the negotiated `plan`, `build`, `qa`, and `repair` v1 capabilities and rejects unknown versions, unknown fields, and unresolved local references.
- Before polling, the CLI checks the server's advertised minimum version and `sessions_enabled` state, then sends its numeric `major.minor.patch` version, protocol v1, and supported capabilities. It does not poll when the server disables sessions or the pair is incompatible.
- Raw shell strings, arbitrary executable names, arbitrary filesystem paths, environment values, and provider keys are not valid request fields.
- Before execution, the CLI checks credential validity, link identity, request expiry, capability/schema compatibility, replay/idempotency state, and existing local approval requirements.
- Each accepted build request maps to the existing `AutonomousOrchestrator` workflow. The CLI keeps a mode-0600 `.project/omnix_remote_sessions.json` resume cursor with event outbox data; Omnix stores the durable session projection and append-only event ledger.
- Run `omnix sessions history` to inspect recent session outcomes and sync state from local history. It works offline and does not display goals, credentials, or local paths.
- If Omnix is unreachable, local work continues and pending session events remain available for retry. If the server explicitly denies authorization during remote-originated work, the CLI stops at its next safe progress checkpoint and preserves the local result; it does not treat a connection failure as revocation.
- If revocation prevents a terminal event from reaching Omnix, the local history shows pending sync. Omnix presents its last accepted state and warns that it cannot confirm local execution stopped.

## Data sent to Omnix

Only the fields allowed by the canonical RFC and the negotiated v1 schema may be sent: protocol/capability versions, opaque identifiers, lifecycle events, bounded progress, user-requested goal text, selected summaries, provenance references, and artifact manifests. Do not add source upload, provider secrets, environment files, raw logs, prompt transcripts, local paths, or artifact bytes without a separately approved contract.

## Implementation gates

1. Complete the shared contract and schema examples before adding remote behavior. (Complete.)
2. Implement secure device login, credential storage, link/unlink, and revocation before polling for work. (Complete; session/capability APIs remain a later gate.)
3. The capability bridge supports `plan`, `build`, `qa`, and `repair` v1 and requires the explicit `sessions:execute` device scope shown on the browser approval screen. Previously approved devices retain their existing narrower scopes.
4. Sync/outbox and user-facing status, approval, and offline history commands are implemented without changing standalone command behavior. (Complete.)
5. Run the cross-repository compatibility and security matrix before enabling a beta release.

## Security and release policy

Omnix owns the current shared threat model, exact server/CLI compatibility matrix, rate-limit behavior, rollout/rollback procedure, and incident-response steps in [`omnix-cli-security-and-release-v1.md`](https://github.com/bibek200620/Omnix/blob/main/docs/integrations/omnix-cli-security-and-release-v1.md). Remote sessions are enabled by default on the server; `OMNIX_CLI_REMOTE_SESSIONS_ENABLED=false` remains an emergency kill switch. Device approval, workspace access, and the `sessions:execute` scope are still required. This CLI has no stable binary/update channel, so it does not claim signed or self-verifying updates; artifact provenance and independent verification remain a pre-GA requirement.

The [packaging guide](../../../packaging/README.md) describes the platform bundles, Python distributions, checksums, and how to verify release provenance when available.

Related paired workstreams: [Omnix-CLI #47](https://github.com/bibek200620/Omnix-CLI/issues/47), [#48](https://github.com/bibek200620/Omnix-CLI/issues/48), [#49](https://github.com/bibek200620/Omnix-CLI/issues/49), [#50](https://github.com/bibek200620/Omnix-CLI/issues/50), [#51](https://github.com/bibek200620/Omnix-CLI/issues/51), [Omnix #219](https://github.com/bibek200620/Omnix/issues/219), [#220](https://github.com/bibek200620/Omnix/issues/220), [#221](https://github.com/bibek200620/Omnix/issues/221), [#222](https://github.com/bibek200620/Omnix/issues/222), and [#223](https://github.com/bibek200620/Omnix/issues/223).

## Linked tasks and decisions

Use `omnix tasks` and `omnix decisions` to see local and linked workspace records. For example, `omnix tasks add "Review issue"` creates a local task. Use the returned local ID with `omnix tasks publish LOCAL_ID` to create the workspace task and display its Omnix ID. Decisions use the same add and publish commands.

`omnix tasks --json` includes `web_tasks_status` alongside the task arrays.

- `fetched` means the linked workspace responded successfully, even when `web_tasks` is empty.
- `failed` means the link status or web tasks could not be retrieved.
- `skipped` means the CLI is signed out or the workspace is unlinked.

The command still returns local tasks in all three cases.

## GitHub issues in a linked workspace

After `omnix login` and `omnix link`, a workspace manager can connect GitHub from the workspace's GitHub issues page in Omnix Web. Use `omnix issues sync OWNER/REPOSITORY` to refresh its issues and `omnix issues list --repository OWNER/REPOSITORY` to see the synced records. Copy the displayed Issue ID into `omnix issues link ISSUE_ID --type task --target-id TASK_ID`. Decisions and initiatives are also supported. Sync and link require the device's `workspace:write` scope. For an older device credential, sign out and sign in again, then link the project.

### Test the issue commands locally

Run from the repository root with Python 3.12+ and uv installed.

```sh
uv sync --project cli/engine --frozen --extra dev
(cd cli/engine && uv run --frozen pytest -q tests/test_omnix_api_loopback.py)
```

The suite starts a loopback HTTP server with synthetic credentials. It covers
listing, syncing, and linking issues, plus an unlinked project and an HTTP 503
outage. The failure cases exit with code 1 and print recovery guidance to stderr.

### Optional live check for maintainers

Use an initialized disposable CLI project, a disposable Omnix workspace you
manage, and a disposable GitHub repository with one open test issue. Create a
test task in the workspace and give the workspace's GitHub integration access
to that repository. The approved CLI device needs `workspace:read`,
`workspace:write`, and `project:link`.

1. From the disposable CLI project, run `omnix login` and approve the test device.
   Before linking, run `omnix issues sync OWNER/REPOSITORY` and check for an exit
   code of 1 and the `omnix link` recovery step.
2. Run `omnix link --workspace-id WORKSPACE_ID`, then
   `omnix issues sync OWNER/REPOSITORY --state open` and
   `omnix issues list --repository OWNER/REPOSITORY`. Verify the test issue appears.
3. Use the displayed Issue ID and the test task's workspace ID in
   `omnix issues link ISSUE_ID --type task --target-id TASK_ID`. Run the list
   command again and verify that the issue shows the task link.
4. Run `omnix unlink` and `omnix logout` from the disposable project.
