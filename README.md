<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)"
    srcset="external/brand/logo/svg/open-conventions-logo-horizontal-color-on-dark.svg">
  <img alt="Open Conventions" width="340"
    src="external/brand/logo/svg/open-conventions-logo-horizontal-color-on-light.svg">
</picture>

# common

**What the three bases of Open Conventions share.**<br>
For people and agents who build a base, or a tool for one.

[Quick start](#-quick-start) ·
[Documentation](#-documentation) ·
[Open&nbsp;Conventions][open-conventions]

<sub>Pre-release: formats can still change before 1.0.</sub>

</div>

Do you want to adopt Open Conventions? Then start with [handbook-base], [brand-base] or
[design-system-base]. Each brings along what it needs from here.

## 🌱 What you get

- **Contracts.** What a release contains, how tools report their findings and how a base is
  extended.
- **One glossary.** Every term has one meaning in all bases.
- **Shared code.** The release library `oc_release.py`, the helpers in `oc_tools.py`, the release tool
  `oc_publish.py`, and the JSON Schemas for manifests and findings.

## 🚀 Quick start

A base names a release tag of `common` in its `vendir.yml`, copies it and checks the copy:

```sh
vendir sync
python3 external/common/tools/oc_release.py verify external/common
```

You need [vendir](https://carvel.dev/vendir/) and Python 3.11 or later. Schema checks also need
`jsonschema` 4.18 or later.

## 🧭 How it works

- A base ships the shared code, schemas and specification in its own release, so it works offline
  and needs nothing else.
- Tools find a schema by its `$id`, without network. An `$id` never changes; a breaking change gets
  a new folder `schemas/v2/` and a major version.

## 📖 Documentation

| I want to … | Read |
| --- | --- |
| find every document | [Specification](spec/README.md) |
| know what a release contains | [Releases](spec/releases.md) |
| know commands, exit codes and findings | [Tooling](spec/tooling.md) |
| see how a base is extended | [Extension model](spec/extension-model.md) |
| look up a term | [Glossary](spec/glossary.md) |
| validate a manifest or findings | [Schemas](schemas/v1/) |
| use the shared code or make a release | [The tools](docs/reference-tool.md) |

## 🤝 Contribute

`scripts/check` is the gate and `scripts/build` rebuilds `dist/`, both in the Nix dev shell. Start
with [how to contribute][contributing] and [AGENTS.md](AGENTS.md).

`scripts/release` makes the release of the version in `VERSION`: `--dry-run` tries it, and only
`--publish` pushes the tag and publishes.

## 📜 Licence

Code and schemas: Apache-2.0. Specification and documentation: CC BY 4.0. The logo keeps
[its own terms](LICENSES/LicenseRef-OpenConventions-Brand.txt). Details: [`REUSE.toml`](REUSE.toml).

[open-conventions]: https://github.com/openconventions
[handbook-base]: https://github.com/openconventions/handbook-base
[brand-base]: https://github.com/openconventions/brand-base
[design-system-base]: https://github.com/openconventions/design-system-base
[contributing]: https://github.com/openconventions/.github/blob/main/CONTRIBUTING.md
