# Running this fork

This repository is a fork of
[data-privacy-stack/presidio](https://github.com/data-privacy-stack/presidio).
We build the analyzer, anonymizer and image-redactor images from it and publish
them to our own Google Artifact Registry instead of running the upstream images.

## Images

`.github/workflows/publish-images.yml` runs on every push to `main` that touches
`presidio-analyzer/`, `presidio-anonymizer/` or `presidio-image-redactor/`, and
on demand from the Actions tab. For each image it:

1. builds `linux/amd64` from the component's `Dockerfile`;
2. scans the local image with Google Artifact Analysis and stops, pushing
   nothing, if a critical vulnerability with a fix is found;
3. pushes it as `<GAR_REPOSITORY>/<image>:<version>-<short sha>` and
   `:sha-<full sha>`. There is no `latest` tag.

The job summary prints each image's digest. Deploying is a separate, reviewed
step: copy the digest into the Terraform that runs the services.

The workflow needs three repository variables (Settings > Secrets and variables >
Actions > Variables) and a `production` environment limited to `main`:

| Variable | Value |
|---|---|
| `GAR_REPOSITORY` | `<region>-docker.pkg.dev/<project>/<repository>` |
| `GCP_WORKLOAD_IDENTITY_PROVIDER` | Full name of the Workload Identity provider that trusts this repository |
| `GCP_PUBLISHER_SERVICE_ACCOUNT` | Service account with `roles/artifactregistry.writer` on the repository and `roles/ondemandscanning.admin` |

Without `GAR_REPOSITORY` the workflow does nothing, so it is inert upstream and
in other forks.

## Analyzer recognizers

The analyzer image we publish loads
`presidio-analyzer/presidio_analyzer/conf/clinical_recognizers.yaml` instead of
`default_recognizers.yaml`: `publish-images.yml` passes it as the
`RECOGNIZER_REGISTRY_CONF_FILE` build argument. The file loads the same stock
recognizers as the default for English, and adds patterns for identifiers in
clinical documents: labelled record numbers, clinician names, US addresses,
labelled and vanity phone numbers, CLIA numbers and laboratory names. Each added
recognizer has its own entity type, so a caller selects them with the analyzer's
`entities` parameter. The comments at the top of the file give the conventions
that its patterns follow.

- `tests/test_clinical_recognizers.py` fails when the stock part of the file and
  `default_recognizers.yaml` differ. When an upstream sync changes the default
  list, make the same change in the clinical file.
- The file holds generic patterns only. Lists of names, facilities or payers
  belong to the caller, which sends them with each request as ad-hoc
  recognizers. This repository is public.
- The image redactor does not use this file: it builds its analyzer with the
  package defaults. The end-to-end tests in `ci.yml` build the analyzer with the
  default registry too, so only the unit tests cover the clinical file.

## Workflows

Kept from upstream:

- `ci.yml`: lint, dependency review, unit tests on every supported Python, and
  the end-to-end tests against freshly built images.
- `codeql-analysis.yml`: code scanning.

Removed, because they publish as upstream or only serve upstream's project:
`release.yml` (PyPI and upstream's GHCR images), `release-docs.yml` (upstream's
docs site), `defender-for-devops.yml` (Microsoft's scanner bundle, which also
downloads Trivy), `label-areas.yml`, `label-external.yml` (with `labeler.yml`) and
`github-repo-stats.yml`. When an upstream sync touches one of them, git reports a
modify/delete conflict: keep the deletion with `git rm <file>`.

## Dependencies

Dependency and base-image updates come from Dependabot (`.github/dependabot.yml`,
inherited from upstream): weekly Python, Docker and Actions patch updates with a
7-day cooldown, base images pinned by digest. Dependabot version updates are off
in forks by default; turn them on under Settings > Code security.

## Staying in sync with upstream

`.github/workflows/upstream-sync-check.yml` runs weekly and keeps one open issue,
"Sync from upstream Presidio", listing the upstream commits we do not have. To
take them, merge upstream `main` on a branch and open a PR:

```bash
git checkout -b sync/upstream-$(date +%Y%m%d)
git fetch https://github.com/data-privacy-stack/presidio.git main
git merge FETCH_HEAD
```

Resolve conflicts on the removed workflows by keeping them removed (see
Workflows). Review the PR for changes to detection behavior (patterns, scores, context
words) before merging; after merge, the publish workflow builds new images.
