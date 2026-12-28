# AGENTS.md – common

This repository is part of Open Conventions, a public, neutral standard. It holds what every base
shares: the release and tooling contracts, the extension model, the glossary, the release library
`tools/oc_release.py`, the code the tools of the bases share (`tools/oc_tools.py`), the tool that
makes a release (`tools/oc_publish.py`) and the manifest and findings schemas. The bases vendor its
`dist/`; organisations do not extend it.

Read `.agents/handbook.md` first: it is the handbook of the project, vendored in
`external/handbook/`. Before you change a convention, read the
[roadmap](https://github.com/openconventions/handbook/blob/main/docs/roadmap.md) and the
[decisions](https://github.com/openconventions/handbook/blob/main/docs/decisions/README.md) too.

@.agents/handbook.md

## Commands

Tools come from the Nix dev shell (`nix develop` or direnv).

- `scripts/check` – the check gate: licences (REUSE), EditorConfig, Markdown, links and anchors,
  typos, JSON Schemas, the specification's examples, the unit tests and the freshness of `dist/`.
  Green before every commit.
- `scripts/build` – rebuilds `dist/`, the release the bases vendor. Run it after changing
  `schemas/`, `spec/`, `docs/`, `tools/`, `VERSION` or `CHANGELOG.md`, and commit the result.
- `scripts/release` – makes the release of the version in `VERSION` after the gate; `--dry-run`
  tries it, and only `--publish` pushes the tag and publishes.

## Hard rules

- Normative text uses the BCP 14 key words in capitals only where they are meant normatively.
- Schemas under `schemas/v1/` are a contract: a breaking change needs `schemas/v2/` and a major
  version. `$id` URLs never change.
- The files in `tools/` use the Python standard library only. Code goes
  into `oc_tools.py` only when two or more tools of the bases share it, with its tests in
  `tests/test_oc_tools.py`.
- A change here reaches the bases only through a new release that they vendor; after changing
  `dist/`, vendor it again in every base (`vendir sync`) and run their gates.
- How the reference tool behaves (its limits, mechanics and command lines) goes into
  `docs/reference-tool.md`, not into `spec/` (decision 0031 of the project handbook).
- `vendir sync` copies the logo from a release of `brand` into `external/brand/`, only for the pages
  for people; it stays out of `dist/`.

## Deviations from the handbook

Deviations of this repository are in `repository.toml`.
