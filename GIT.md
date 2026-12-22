# Git, CI and releases

## Migration status

The single-branch workflow described below is being introduced by the open pull request from `develop` to `main`. Until that pull request is merged, the workflows on `main` remain the previous ones. `develop` is retained during the transition; do not delete it until the merge and release process have been verified. GitHub Release publication has not yet been exercised end to end.

## Branching and pull requests

After migration, `main` is the only permanent branch. Start changes on a short-lived branch from an up-to-date `main` and open a pull request targeting `main`. Run relevant tests locally, check the PR's CI result, review the change, then merge and remove the temporary branch. A normal merge does not publish a release.

Branch protection and required checks depend on GitHub repository settings and plan availability. When they cannot be enforced, contributors must follow this process and check CI manually. Never assume a green check replaces review or validates an untested release.

## Continuous integration

`.github/workflows/ci.yml` runs for pull requests to `main` and pushes to `main`. It installs the application and test dependencies on Ubuntu 26.04, then runs the test suite. It has read-only repository permissions and does not publish a package or release.

## Release workflow

`.github/workflows/release.yml` runs when a tag matching `v*` is pushed. It:

1. Requires an exact stable `vMAJOR.MINOR.PATCH` tag matching `project.version` in `pyproject.toml` and a tagged commit reachable from `main`.
2. Runs the full test suite on the tagged commit.
3. Builds an Ubuntu 26.04 amd64 `.deb` with an isolated Python environment under `/opt/swm`, installs it on the runner, and smoke-tests `/usr/bin/swm --help`.
4. Creates and checks `SHA256SUMS`, then transfers the files as a short-lived workflow artifact.
5. Creates a GitHub Release with generated notes and attaches the `.deb` and checksum file. Only the publication job receives content-write permission.

A failed validation, test, build, smoke test or checksum prevents publication. Workflow artifacts are retained for seven days; release attachments are the distribution files. The package targets Ubuntu 26.04 amd64 and declares Python 3.14; it is not guaranteed to work on other systems.

## Publishing a stable version

1. Create a short-lived branch from up-to-date `main`, update `project.version` in `pyproject.toml`, and include any relevant documentation updates.
2. Open a PR into `main`, review it and wait for CI to pass. Merge it and check CI on the resulting `main` commit.
3. On the exact intended release commit in `main`, create and push the matching tag. Replace the example with the approved version:

   ```bash
   git switch main
   git pull --ff-only
   git tag v0.2.0
   git push origin v0.2.0
   ```

4. Monitor the Release workflow. Verify the GitHub Release, generated notes, `.deb` and `SHA256SUMS`; add human-readable upgrade or compatibility notes as needed.

`v0.1.0` denotes the historical initial release and must not be reused for later code. The next version must be explicitly chosen and recorded in `pyproject.toml`. Treat published tags as immutable: release a new version for a correction instead of moving a tag. If an uncompleted workflow fails, investigate before retrying; do not claim a release exists merely because a tag was pushed.

## Safety

Do not rewrite shared history, force-push, move published tags, merge, delete branches or change repository settings without authorization. Rewriting history affects all clones and cannot guarantee removal from forks, caches or existing copies. Never commit credentials or personal configuration; examples in documentation must be fictional.
