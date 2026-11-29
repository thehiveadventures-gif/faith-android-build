# Faith Android verification orchestration

This public repository contains build orchestration and test code only. Application source is retrieved into an ephemeral runner from a five-minute signed GitHub archive URL stored as the repository secret `FAITH_SOURCE_ARCHIVE_URL`. Private source, signing keys, API keys and source-containing compiler logs are not published.

Runs are manually dispatched using the exact private source commit as `source_revision`. A fresh archive URL must be installed immediately before dispatch. Only standard `ubuntu-latest` public compute is used. There are no Actions cache or artifact uploads. Generated APKs, checksums and safe QA reports/screenshots are retained as prerelease assets.

CI builds use a disposable signing identity. The owner signs the final personal release separately with the preserved production key. These prereleases are verification artifacts, not production updates.

References: [standard public runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners), [release storage and bandwidth limits](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases#storage-and-bandwidth-quotas).
