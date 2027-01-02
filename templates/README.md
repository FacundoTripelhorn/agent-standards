# <Project name>

<!-- README: what the project is and how to run it, short, linking to the
rest (docs/agent/rules/docs.md). Keep every fact in the one document that
owns it. Delete these comments. -->

[![CI](https://github.com/<owner>/<repo>/actions/workflows/ci.yml/badge.svg)](https://github.com/<owner>/<repo>/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/<owner>/<repo>)](https://github.com/<owner>/<repo>/releases/latest)
[![License](https://img.shields.io/github/license/<owner>/<repo>)](LICENSE)

<!-- Badges update themselves. Keep the ones that apply: no Release badge
without releases, no License badge without a LICENSE file. -->

<One or two sentences: what it is, who it is for, what it solves.>

<!-- One picture of the real thing: a screenshot, a short GIF or an example
exchange. Keep the file in the repository, never a link to elsewhere. -->

![<What the picture shows>](docs/images/<picture>.png)

## Features

<!-- Three to seven bullets, each something a user can do today. No
roadmap and no "coming soon". -->

- **<Feature>:** <one line>.

## Quick start

<!-- For the person who uses it: download or install, then the first run.
Run every command before merging. Detail lives in the linked documents. -->

1. <Step>.

## Development

Requirements: <runtime and version>, [just](https://just.systems) 1.59.0.

```bash
just dev     # run it
just check   # lint, format check, type check
just test
just build
```

Which checks a change needs:
[docs/agent/verification-matrix.md](docs/agent/verification-matrix.md).

## Documentation

<!-- The documents a reader may want next, each with its one job. -->

| Document                         | What it covers                |
| -------------------------------- | ----------------------------- |
| [docs/design.md](docs/design.md) | How it works, and why         |
| [AGENTS.md](AGENTS.md)           | Rules for working on the code |

## License

[<License>](LICENSE)
