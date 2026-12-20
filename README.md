# common

**For** the bases of Open Conventions ([handbook-base], [brand-base], [design-system-base]) and
for people who write tools on them. **You get** what every base shares, in one place: the release
contract, the tooling contract, the extension model, the glossary, the release library
`oc_release.py`, the shared code of the tools `oc_tools.py` and the JSON Schemas of release
manifests and of findings.

Organisations do not adopt or extend this repository. They adopt a base, which vendors a release
of `common` and ships what its tools need from it (`tools/oc_release.py`, `tools/oc_tools.py`
and `schemas/common/v1/`) in its own release, so a vendored base runs offline on its own.

> Status: draft 0.1.0. Nothing is released yet; the bases vendor `dist/` of this repository from
> the folder next to them.

**Needs** Python 3.11 or later; the tests and the schema checks also need `jsonschema` 4.18 or
later, as the dev shell provides.

[handbook-base]: https://github.com/openconventions/handbook-base
[brand-base]: https://github.com/openconventions/brand-base
[design-system-base]: https://github.com/openconventions/design-system-base

## Contents

| Path | What it is |
| --- | --- |
| [spec/releases.md](spec/releases.md) | The release contract: `dist/`, manifest, `SHA256SUMS`, licences, version source, versioning, changelog |
| [spec/tooling.md](spec/tooling.md) | Commands, exit codes and the findings object (`--json`) of every tool |
| [spec/extension-model.md](spec/extension-model.md) | The six steps in which every base is specialised |
| [spec/glossary.md](spec/glossary.md) | The terms of every base, one meaning per word |
| [schemas/v1/manifest.schema.json](schemas/v1/manifest.schema.json) | `dist/manifest.json` of every release; the bases extend it |
| [schemas/v1/findings.schema.json](schemas/v1/findings.schema.json) | The findings object a tool prints with `--json` |
| [tools/oc_release.py](tools/oc_release.py) | Writes and verifies manifests and `SHA256SUMS`, refuses to replace foreign folders, writes deterministic ZIP files; Python standard library only |
| [tools/oc_tools.py](tools/oc_tools.py) | The code the tools of the bases share: findings and their output, the command line, TOML and `REUSE.toml`, versions and changelogs, licences, WCAG contrast; Python standard library only |
| [docs/reference-tool.md](docs/reference-tool.md) | How `oc_release.py` and `oc_tools.py` behave: command line, functions and limits |

The schemas have the `$id`s `https://openconventions.github.io/common/schemas/v1/<name>`, which
never change; a breaking change gets `schemas/v2/` and a major version.

## Using it in a base or a tool

A base vendors `dist/` of a release unchanged into `external/common/` with
[vendir](https://carvel.dev/vendir/) and verifies it offline:

```sh
vendir sync
python3 external/common/tools/oc_release.py verify external/common
```

Until `common` is published, the base's `vendir.yml` names the directory `../common/dist`; after
the first release it becomes a `git` source pinned to a tag `vX.Y.Z`. A tool imports
`oc_release` and `oc_tools` from `external/common/tools/` in the base's repository and from
`tools/` of the base's release, and resolves the schemas by their `$id` without network access.

## Working on this repository

Inside the dev shell (direnv or `nix develop`):

```sh
scripts/check          # the gate: licences, EditorConfig, Markdown, links, typos, schemas, tests, dist/
scripts/build          # rebuilds dist/, the release the bases vendor
scripts/build --check  # compares dist/ with a fresh build
```

See [AGENTS.md](AGENTS.md) for the rules of this repository.

## Licence

Code and schemas: Apache-2.0. Specification and documentation: CC BY 4.0. See
[`REUSE.toml`](REUSE.toml) and [`LICENSES/`](LICENSES/); the release carries its licence texts
and a `REUSE.toml` of its own.
