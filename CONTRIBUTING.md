# Contributing

Bug reports, questions and ideas are welcome as issues on GitHub. For a security problem, follow
[SECURITY.md](SECURITY.md) instead: never a public issue.

r2 is a personal project, maintained on personal time: an answer can take a while, and a feature can be declined
because it does not fit the frame described in [ARCHITECTURE.md](ARCHITECTURE.md).

## Pull requests

Open an issue first for anything larger than a small fix. This repository is published from a private one, which also
holds the configuration of the author's server. An accepted pull request is therefore applied there and comes back
with the next published version, with credit to its author in the commit and in the changelog, instead of being
merged here.

- `./check.sh` must pass (see [Tests](README.md#tests)). It needs no Docker, no network and no model.
- A fix comes with a test that fails without it.
- A change to a trust boundary, to where a secret lives or to what a person must approve needs a
  [decision record](docs/adr/README.md).
- Everything is in English, and no real name, address, site or server appears in code, tests or documents.

Contributions are accepted under the [Apache License 2.0](LICENSE), as its section 5 says.
