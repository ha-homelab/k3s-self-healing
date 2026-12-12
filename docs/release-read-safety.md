# Release read recovery and rerun validation

Both behaviours this file used to describe as a partial backport are now part of
the shared release engine this project vendors:

- Bounded GET recovery — at most three total attempts (the initial request and up
  to two retries) for recognized transport failures and HTTP 500, 502, 503 or
  504 responses; metadata attempts are limited to 30 seconds and whole-asset and
  Actions ZIP attempts to 120 seconds; failed response bytes are discarded;
  authentication, certificate, missing-resource and rate-limit errors are never
  retried, and writes stay single attempts. The response-header refinement that
  tells a real HTTP denial from status-shaped payload text without copying the
  response body is included.
- Current-attempt validation — on a rerun, successful validation jobs must start
  at or after the exact attempt start, job times must be ordered, and executed
  steps must be contained within their job, so a new job ID or attempt number
  cannot make a copied earlier success current.

The project-owned `test_release_read_safety.py` and
`test_release_response_framing.py` backports were written against the older
engine's internal seams and are retired: they asserted the same invariants
through private helpers that no longer exist, so they could only fail. The
invariants themselves remain covered by the vendored suite, at the current
engine:

- `test_release_control.py`: `test_writes_are_not_replayed`,
  `test_known_transport_losses_retry_whole_metadata_response`,
  `test_retry_releases_failed_response_before_waiting_or_recapturing`,
  `test_unrelated_details_and_longer_status_numbers_do_not_trigger_retry`, and
  the current-attempt job and step time assertions.
- `test_github_missing_status.py`: real 404 handling, header-versus-payload
  framing, exact JSON page boundaries, discarded partial pages, preserved binary
  bytes, and single-attempt writes.

An older engine still fails these tests, so regenerating release tooling cannot
silently regress either behaviour.

## Verify

```sh
python3 -m unittest discover -s .github/release-tests -p 'test_*.py'
python3 scripts/version_plan.py check-base
```

After a terminal release infrastructure failure, inspect existing tags, assets
and active runs before retrying. If the release policy permits reuse before
publication starts, use **Re-run all jobs** at the unchanged source. Earlier
attempt results cannot fill missing validation in a later attempt.
