# Tests

End-to-end coverage for the actions, run by [`.github/workflows/test.yml`](../../.github/workflows/test.yml).

## `e2e-deploy`

A sanity check that the `deploy` action can actually deploy to a real Connect:

1. [`posit-dev/with-connect`](https://github.com/posit-dev/with-connect) starts a
   Connect container in start-only mode and exposes its server URL and API key.
2. Four content records are created via the Connect API (production, draft,
   Quarto, and static HTML) (the `deploy` action
   *updates* existing content, so the records must exist first).
3. A manifest is generated for the [`fastapi-app`](fastapi-app) fixture, then the
   `deploy` action runs several times:
   - `draft: false` (production), via the `manifest.json` path;
   - again on the same record *without* a manifest, so it exercises the other
     `deploy.sh` branch — query Connect for `app_mode` (`posit connect api`), map
     it to a `posit connect deploy` subcommand, and deploy;
   - once more from a `pyproject.toml` + `uv.lock` copy, exercising
     `generate-requirements.sh`'s lockfile-export branch;
   - twice more with **no** explicit `connect-server`/`content-guid`, resolving
     both from a deployment TOML — once auto-detected from
     `.posit/publish/deployments/` (tier 3, the "commit the Posit Publisher TOML"
     workflow) and once named via the `deployment-file` input from a non-default
     location (tier 2). Both use the manifest-free app copy so the resolved
     `entrypoint` is actually used. (The resolution logic and its error cases —
     zero/multiple TOMLs, missing file — are unit-tested in
     [`tests/test_config.py`](../test_config.py) and
     [`tests/test_cli.py`](../test_cli.py).)
   - `draft: true` (preview), on the draft-capable legs.
4. A separate [`quarto-doc`](quarto-doc) fixture (a minimal `.qmd` with Python
   content) exercises the Quarto path against its own content record:
   - first via a generated `manifest.json` (the manifest-free record starts as
     `app_mode` `unknown`), which also sets the record's `app_mode` to
     `quarto-static`;
   - then again *without* a manifest, driven by a deployment TOML whose
     `type = "quarto-static"`. This is the leg that covers the Quarto-specific
     action code: the TOML type makes config resolution report a `quarto`
     `content_type` (triggering the action's "Set up Quarto" step), and
     `deploy.sh` maps `quarto-static` to the `quarto` subcommand and passes the
     resolved entrypoint as the positional document argument (Quarto has no
     `--entrypoint` flag).

   This second leg also exercises the `extra_files` path. `report.qmd` reads a
   supplementary file ([`data/message.txt`](quarto-doc/data/message.txt)) that a
   single-file Quarto entrypoint won't auto-bundle, so the render — and therefore
   the deploy — only succeeds if the file is carried along. On this leg the
   deployment TOML declares it in `[configuration].files`, which the action
   derives `extra_files` from and passes to `posit connect deploy quarto` as an
   `EXTRA_FILES` positional; drop it from the array and this deploy fails. That
   makes this the leg covering the `extra_files` action code. (The manifest
   bootstrap leg renders the same document, so it carries the file too — but
   there it just rides in the manifest, added via `write-manifest`'s extra-file
   argument, not through the `extra_files` action code.)
5. A [`static-site`](static-site) fixture (two HTML pages and a stylesheet in a
   subdirectory) exercises the `static` app mode against its own record.
   rsconnect has no `write-manifest html`, so the record is bootstrapped with a
   direct `posit connect deploy html`, which sets its `app_mode` to `static`.
   Then the action deploys it twice without a manifest, both times mapping
   `static` to the `html` subcommand:
   - with explicit inputs and no entrypoint, so rsconnect infers `index.html`;
   - from an auto-detected deployment TOML whose `entrypoint` is `about.html`,
     which `deploy.sh` passes as `--entrypoint`.

   Each leg fetches the served content and checks that the expected page is at
   the content root (and, on the first leg, that `css/style.css` was bundled).
6. The job verifies each deploy set a non-empty `content-url`, that the URL is a
   draft URL only for the draft deploy, and that bundles were uploaded.

A freshly created content record has an `app_mode` of `unknown`, so the deploys go
through the action's `manifest.json` path — the one path that takes a brand-new
record straight to deployed without looking up the app type from Connect.

The workflow's own steps talk to Connect through `posit connect api`, which reads
`CONNECT_SERVER` / `CONNECT_API_KEY` from the environment, so no login is needed.

### Prerequisite

The workflow needs a Posit Connect license file stored as the
`CONNECT_LICENSE_TESTING` secret (the file contents, following the `with-connect`
convention). Without it the Connect container will not start.

The suite runs against a matrix of Connect versions (`fail-fast: false`) to catch
version-specific regressions and enforce the supported range:

- **`2024.12.0`** — older than every version-gated feature (draft previews,
  metadata, OIDC). Asserts the baseline still works: a plain API-key production
  deploy. The draft and cleanup legs are skipped (`supports-drafts: false`).
- **`2025.07.0`** — the floor for working draft previews. Metadata is still silently skipped (needs
  2025.12.0) but the deploy succeeds.
- **`2025.12.0`** — the metadata floor; the full suite runs with git provenance
  metadata.
- **`release`** — the latest Connect build, to surface breakage early.

The deploy action reads the server version and degrades gracefully where a
feature is missing, so the older legs pass without it rather than failing.

### Running

It runs automatically on pull requests and on pushes to `main`, and can be
triggered manually from the Actions tab (`workflow_dispatch`).
