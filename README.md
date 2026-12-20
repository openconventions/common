# common

The parts that every base of Open Conventions shares, for the people and agents who build the
bases or write tools on them. Part of [Open Conventions][open-conventions]: shared, versioned
conventions for handbooks, brands and design systems.

> [!NOTE]
> Pre-release, draft 0.1.0. Nothing is published yet; links to other Open Conventions
> repositories work once they are.

Open Conventions is for organisations: their people and above all their AI agents read the rules
and keep the repositories in line with them. An organisation adopts a base ([handbook-base],
[brand-base] or [design-system-base]), never `common` itself, and does not extend it. Each base
vendors a release of `common` (keeps an unchanged, checked copy of it) and ships what its tools
need, so a vendored base runs offline on its own.

You get:

- **Contracts**: what a release contains, how tools report their findings, and the six steps in
  which every base is extended.
- **One glossary**: the terms of every base, one meaning per word.
- **Shared code and schemas**: the release library `oc_release.py`, the code the tools of the bases
  share (`oc_tools.py`), and the JSON Schemas of release manifests and of findings.

## Use it in a base or a tool

You need: Python 3.11 or later; the tests and the schema checks also need `jsonschema` 4.18 or
later, as the dev shell provides.

A base vendors `dist/` of a release unchanged into `external/common/` with
[vendir](https://carvel.dev/vendir/) and verifies it offline:

```sh
vendir sync
python3 external/common/tools/oc_release.py verify external/common
```

- Until `common` is published, the base's `vendir.yml` names the directory `../common/dist`; after
  the first release it becomes a `git` source pinned to a tag `vX.Y.Z`.
- A tool imports `oc_release` and `oc_tools` from `external/common/tools/` in the base's repository
  and from `tools/` of the base's release.
- A tool resolves the schemas by their `$id` without network access. The `$id`s are
  `https://openconventions.github.io/common/schemas/v1/<name>` and never change; a breaking change
  gets `schemas/v2/` and a major version.

## Documentation

| I want to … | Read |
| --- | --- |
| know what a release contains: `dist/`, manifest, `SHA256SUMS`, licences, version, changelog | [spec/releases.md](spec/releases.md) |
| know the commands, exit codes and findings (`--json`) of every tool, and how a tool runs checks | [spec/tooling.md](spec/tooling.md) |
| see the six steps in which every base is extended | [spec/extension-model.md](spec/extension-model.md) |
| look up a term | [spec/glossary.md](spec/glossary.md) |
| validate a release manifest or a findings object | [manifest.schema.json](schemas/v1/manifest.schema.json), [findings.schema.json](schemas/v1/findings.schema.json) |
| use `oc_release.py` or `oc_tools.py`: command line, functions and limits | [docs/reference-tool.md](docs/reference-tool.md) |
| see every document of the specification | [spec/README.md](spec/README.md) |

## Example

Each base vendors `common` into `external/common/`; [examples] shows the bases at work for the
fictional Example Co.

## Working on this repository

Inside the dev shell (`nix develop` or direnv):

```sh
scripts/check          # the gate: licences, EditorConfig, Markdown, links, typos, schemas, tests, dist/
scripts/build          # rebuilds dist/, the release the bases vendor
scripts/build --check  # compares dist/ with a fresh build
```

The rules for people and agents are in [AGENTS.md](AGENTS.md); how to contribute is in
[CONTRIBUTING][contributing].

## Licence

Code and schemas: Apache-2.0. Specification and documentation: CC BY 4.0.
See [`REUSE.toml`](REUSE.toml) and [`LICENSES/`](LICENSES/); every release carries its licence
texts and a `REUSE.toml` of its own.

[open-conventions]: https://github.com/openconventions
[handbook-base]: https://github.com/openconventions/handbook-base
[brand-base]: https://github.com/openconventions/brand-base
[design-system-base]: https://github.com/openconventions/design-system-base
[examples]: https://github.com/openconventions/examples
[contributing]: https://github.com/openconventions/.github/blob/main/CONTRIBUTING.md
