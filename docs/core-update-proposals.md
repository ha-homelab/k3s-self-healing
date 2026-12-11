# Stable Core updates through a reviewed pull request

This optional mode adds a source proposal before the existing, explicit Core
approval. It does not change the default stable channel, enable unattended
installation, or downgrade an installed beta to an older stable release.

## Flow

```mermaid
sequenceDiagram
  participant G as GitHub Actions
  participant H as Home Assistant
  participant W as External updater
  G->>G: Discover stable release and immutable image digest
  G->>G: Create one version PR with both image pins and any new profile
  W->>G: Read and validate exact proposal via Git
  W->>H: Offer version, PR link and candidate identity
  H->>W: User Install: exact version and candidate
  W->>W: Maintenance guard, fresh backup, target preflight
  W->>G: Push unique merge-request tag at approved PR head
  G->>G: Validate allowed changes, merge exact PR normally
  W->>G: Verify main ancestry and unchanged image pins
  W->>W: Deploy, verify health, publish durable outcome
```

The proposal changes only `helm/values-pajikos.yaml`,
`native_backup/cronjob.yaml` and `core_updates/candidate.json`, or those three
files plus `native_backup/contract.py` when the version has no reviewed backup
profile yet. The manifest contains public source metadata, not the private
approval candidate or backup receipt. Each version has one
`ha-core-updates/VERSION` branch. A partially created PR is completed on retry.
A closed PR is not automatically reopened.

## Reviewed backup profile

Native preflight refuses a Core candidate whose backup source or dependencies
differ from a reviewed profile in `native_backup/contract.py`. For a stable
version that the contract does not review yet, the proposal derives the profile
from the exact upstream tag `home-assistant/core@VERSION`:

- every `homeassistant/components/backup/*.py` blob, keyed as
  `components/backup/...`, plus `homeassistant/components/synology_dsm/backup.py`,
  each as the SHA-256 of the raw file bytes;
- `source_sha256`, the SHA-256 of those fingerprints as sorted, compact JSON, so
  a profile cannot drift from its own file list;
- the `securetar` and `py-synologydsm-api` pins from `requirements_all.txt`.

The proposal writes exactly one `REVIEWED_PROFILES['VERSION'] = {...}`
assignment immediately before `def source_digest(` and re-parses the result
before pushing it. A version that is already reviewed inserts nothing. A
non-stable version, missing upstream pins for those two packages, or an
ambiguous insertion point fails the proposal instead of guessing.

The merge gate stays fail-closed. A proposal may change either the existing
three files or those three plus the contract, and nothing else. Both contract
versions are read with `ast` as string-only literals and are never executed, so
a proposal head cannot run code during verification. When the contract is
listed, the head must differ from the base, must add exactly one profile for
the manifest version, and must otherwise be one inserted assignment: existing
profiles and `REVIEWED_DEPENDENCIES` are unchanged, the added fingerprints are
SHA-256 digests whose recomputed collection digest equals `source_sha256`, and
its dependencies, when present, must equal pins the base contract already
reviews or the default pins. When the contract is not listed, the base must
already review the manifest version; otherwise the proposal is refused, since
native preflight could not accept it.

The trade-off is that a profile is computed from the exact tag rather than
written by a reviewer. Nothing is trusted beyond that: the accepted change set
is still fixed, the fingerprints and digest are recomputed during verification,
and the candidate image is still checked by native preflight before any
deployment. A wrong profile can therefore reject a release, but it cannot widen
what a proposal is allowed to change.

The updater evaluates the contract its installer copied into the updater
ConfigMap, so a newly merged profile takes effect for preflight only after the
Core updater is reinstalled during a maintenance window; until then preflight
still uses the previously installed contract.

## Installation order

1. Import this release into the deployment repository. Copy
   `examples/workflows/core-update-proposals.yml` to its `.github/workflows/`.
   Keep `main` as the base branch. Configure the existing private automation
   runner labels or use the hosted runner fallback. Allow Actions to create PRs.
2. Run the workflow manually and verify its result. GitHub's built-in job token
   receives contents/PR write permission only in this job. The workflow needs no
   HA credential, Kubernetes access or additional personal token.
3. Set `proposal_workflow: true` in the external updater's private settings and
   reinstall its ConfigMap/deployment while idle. Recommended discovery interval:
   `check_interval_seconds: 900`; the proposal workflow runs hourly.
4. Install the `core_update_bridge` custom integration from the public HA
   configuration repository, using the existing private Bearer authorization.
   Set `native_update_entity: true` in the updater, then remove/rename only the
   retired MQTT registry entry before loading the native integration. Preserve
   `update.home_assistant_core` so notifications and maintenance guards retain
   their existing identity. Empty retained MQTT discovery retires the old entity;
   status topics remain available and never authorize installation.
5. Verify the native entity supports Install, specific version and release notes,
   the installed version is correct, and discovery alone has not run a backup,
   pushed a merge-request tag or changed the HA image.

The HA configuration repository is
[ha-homelab/home-assistant](https://github.com/ha-homelab/home-assistant).
Its `docs/core-native-updates.md` describes the bridge configuration and native
UI. The legacy approval endpoint and dashboard remain supported.

## Approval and failures

The native dialog sends its displayed version. The bridge compares its captured
candidate with freshly authenticated status before a single POST. The server
rejects stale, expired, already consumed or maintenance-blocked approvals. The
worker rechecks the exact proposal head before the backup and merge request.
A timeout is not automatically retried.

`ha-core-install/RANDOM` tags request source merges; they do not deploy anything.
The Actions job validates the same-repository PR, expected head, ancestry, file
allowlist and exact pin changes before using the ordinary GitHub merge API.
Branch protections remain effective. The worker must observe the approved head
in main, with both pins intact, before Helm. A premerged PR can still be installed
through explicit approval, including after automatic branch deletion.

If no proposal exists yet, check the scheduled workflow. If it cannot create a
PR, inspect Actions permissions. If merge confirmation times out, inspect the
workflow for the matching merge-request tag and the PR state. The updater records
ambiguous writes as recovery-required; never clear those flags just to retry.
Use the existing recovery/reoffer runbook after verifying actual cluster state.

Backup compatibility still requires reviewed source profiles. A stable release
without one gets its profile generated in the proposal from the exact tag, so a
changed backup implementation is fingerprinted rather than assumed compatible;
native preflight still refuses a candidate whose source or dependencies differ
from the reviewed profile. Review and release a compatible profile instead of
bypassing that check. Configuration-only backup remains an explicit site
policy, independent of proposal mode; the default sample still includes
history.

An explicit `backup_mode: scheduled` policy can use an independently qualified
backup schedule instead of creating another archive for every Core update. Full
backup remains the default. This policy still requires the maintenance guard,
exact target preflight, stable deployment and source/image checks; it does not
establish that an external backup schedule is healthy. Qualify that schedule and
its recovery procedure before enabling the policy.

After merge confirmation times out, a new authenticated request may resume only
the recorded scheduled-policy attempt with known no-backup history, no started
deployment, unchanged approval/proposal identity and unchanged Helm revision.
The completed exact target preflight must be after approval and between zero
and 3600 seconds old; a future timestamp is refused. The worker confirms the
approved source merge and pins again before deployment. Unknown backup outcomes
or a prior deployment attempt remain recovery-required and cannot use this path.

Maintenance and connectivity refusals preserve the unconsumed approval. The API
returns 423 for an active maintenance guard or 503 for unavailable guard status,
using fixed public classifications rather than operator diagnostics.

## Verification scope

Tests cover proposal idempotency, partial creation, closed PRs, exact changes,
generated and tampered contract profiles, stale candidates, backup/preflight
order, merge failure, and server-side maintenance exclusion. They use synthetic
repositories and never deploy Core.
The first real new version still needs the normal explicit Install and post-run
health checks. No simulated percentage is shown in the native UI.
