# Security policy

## Supported versions

Security fixes target the latest published GitHub release. Check the
[release page](https://github.com/Omnix-hq/Omnix-CLI/releases) for the current
version and upgrade instructions.

## Report a vulnerability

Use [GitHub's private vulnerability form](https://github.com/Omnix-hq/Omnix-CLI/security/advisories/new).
Include the CLI version, platform, affected component, expected and observed
behavior, and the impact. Use a disposable workspace with synthetic data and
redact credentials, private source, and personal information from attachments.
Coordinate disclosure with maintainers before posting details publicly.

## Data handling

Model calls send prompts and relevant workspace context to the provider selected
for that role. Review the provider's terms before using sensitive data. Provider
keys are read from environment variables or a local `.env`. Device account tokens
use the operating system keyring. A linked Omnix workspace can exchange data with
the Omnix service when you invoke account, publishing, sync, or session commands.

Treat `.project/` as workspace data. It can contain conversations, decisions, or
generated artifacts. Keep `.env`, local workspace state, and unredacted logs out
of commits and public issues. Remote session work has a separate approval step.
Review generated artifacts before applying them to a project.
