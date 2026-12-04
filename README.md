# api-health

[![CI](https://github.com/isumitjha/api-health/actions/workflows/ci.yml/badge.svg)](https://github.com/isumitjha/api-health/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A quick "is it up, and how fast?" for one or more HTTP endpoints. Use it after a deploy, in a CI smoke test, or when someone says "the API feels slow". It is built on the standard library only, so there is nothing else to install or audit.

## Install

Requires Python 3.13+.

```sh
uv tool install git+https://github.com/isumitjha/api-health
```

## Usage

```console
$ api-health https://example.com/ https://api.example.com/health https://staging.example.com/
200     63 ms  https://example.com/
503    118 ms  https://api.example.com/health
ERR  10004 ms  https://staging.example.com/  (timed out)
$ echo $?
1
```

Each endpoint is requested once with `GET`. Redirects are reported, not followed: a 301 or 302 counts as up, and you see the status. Anything 2xx or 3xx is healthy; 4xx, 5xx and connection errors are not.

| Option | Default | Meaning |
| ------ | ------- | ------- |
| `--timeout SECONDS` | 10 | How long to wait for each endpoint |

| Exit code | Meaning |
| --------- | ------- |
| 0 | Every endpoint answered 2xx or 3xx |
| 1 | At least one endpoint failed or answered 4xx/5xx |
| 2 | Invalid arguments |

### In CI

```yaml
- name: Smoke test
  run: uvx --from git+https://github.com/isumitjha/api-health api-health "$PREVIEW_URL/health"
```

## Safe by default

- **Only what you name is contacted.** There is no crawling, and redirects are not followed, so a check never ends up on another host. The standard `HTTP_PROXY`/`HTTPS_PROXY` variables are honoured.
- **No secrets from the URL in the output.** Query strings and fragments are shown as `?…`. URLs with `user:password@` are refused and never echoed. Error messages that could quote the request are reduced to the error's name, and control characters from the server are stripped. A secret in the URL *path* (some webhook URLs work that way) is shown, so keep those out of shared logs.
- **Bodies are never read.** Only the status line is used, so large or sensitive responses are not downloaded.
- **Plain `http` and `https` only.** `file://`, `ftp://` and other schemes are rejected.

## Development

```sh
uv sync
uv run ruff check . && uv run ruff format --check . && uv run ty check
uv run pytest
```

Tests use a stand-in opener and make no network requests. See [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).

## Roadmap

- Repeat checks with latency statistics
- Expected status codes other than 2xx
- JSON output

## License

[MIT](LICENSE)
