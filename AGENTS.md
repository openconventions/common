# AGENTS.md – common

This repository is part of Open Conventions, a public, neutral standard. It holds what every base
shares: the release and tooling contracts, the extension model, the glossary, the release library
`tools/oc_release.py`, the code the tools of the bases share (`tools/oc_tools.py`), the tool that
makes a release (`tools/oc_publish.py`) and the manifest and findings schemas. The bases vendor its
`dist/`; organisations do not extend it.

## Commands

Tools come from the Nix dev shell (`nix develop` or direnv).

- `scripts/check` – the check gate: licences (REUSE), EditorConfig, Markdown, links and anchors,
  typos, JSON Schemas, the specification's examples, the unit tests and the freshness of `dist/`.
  Green before every commit.
- `scripts/build` – rebuilds `dist/`, the release the bases vendor. Run it after changing
  `schemas/`, `spec/`, `docs/`, `tools/`, `VERSION` or `CHANGELOG.md`, and commit the result.

## Hard rules

- Everything is written in English.
- Never name a real organisation, person or customer anywhere in this repository; examples use
  fictional names such as "Example Co" and reserved domains (`example.com`). Open standards,
  platforms and reference tools may be named.
- Normative text uses the BCP 14 key words in capitals only where they are meant normatively.
- Schemas under `schemas/v1/` are a contract: a breaking change needs `schemas/v2/` and a major
  version. `$id` URLs never change.
- The files in `tools/` use the Python standard library only. Code goes
  into `oc_tools.py` only when two or more tools of the bases share it, with its tests in
  `tests/test_oc_tools.py`.
- A change here reaches the bases only through a new release that they vendor; after changing
  `dist/`, vendor it again in every base (`vendir sync`) and run their gates.
- Requirements are phrased as outcomes, not as tools; tools appear only as the reference
  implementation. How the reference tool behaves (its limits, mechanics and command lines) goes into
  `docs/reference-tool.md`, not into `spec/` (decision 0031 of the project handbook).
- The pages for people follow
  [the look of our pages](https://github.com/openconventions/handbook/blob/main/docs/look.md):
  the head of a README, its sections and the emojis. `vendir sync` copies the logo from a release of
  `brand` into `external/brand/`; never edit it. It stays out of `dist/`.
- Every change goes into `CHANGELOG.md` under "Unreleased".
- Commit, push, tag and publish only on the operator's explicit instruction.
