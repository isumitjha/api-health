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

`--expect` replaces that rule with the codes you list. `--expect 200` treats a redirect as a failure, and `--expect 401` checks that an endpoint turns away requests without credentials:

```console
$ api-health --expect 401 https://api.example.com/admin
401     54 ms  https://api.example.com/admin
$ echo $?
0
```

| Option | Default | Meaning |
| ------ | ------- | ------- |
| `--timeout SECONDS` | 10 | How long to wait for each endpoint |
| `--count N` | 1 | Check each endpoint N times, then print a summary |
| `--interval SECONDS` | 1 | Pause between repeated checks |
| `--expect CODES` | any 2xx or 3xx | Comma-separated status codes that count as healthy, such as `200,204` |

| Exit code | Meaning |
| --------- | ------- |
| 0 | Every endpoint answered 2xx or 3xx, or one of the `--expect` codes when given |
| 1 | At least one endpoint failed or answered any other status |
| 2 | Invalid arguments |

### Repeated checks

One request tells you little about latency. `--count` repeats each check and adds a summary line, which is handy to confirm a flaky endpoint or to compare two regions:

```console
$ api-health https://api.example.com/health --count 5
200     81 ms  https://api.example.com/health
200     64 ms  https://api.example.com/health
200    412 ms  https://api.example.com/health
200     66 ms  https://api.example.com/health
200     63 ms  https://api.example.com/health
https://api.example.com/health  5/5 healthy  min 63 ms  median 66 ms  max 412 ms
```

Every attempt must succeed for the exit code to be 0. Latency figures cover the attempts that got an answer; connection errors and timeouts only count against the healthy total.

### JSON output

`--json` prints one JSON array once every check has finished, with an object per attempt. Exit codes are the same as for the text output.

```console
$ api-health --json https://api.example.com/health
[
  {
    "url": "https://api.example.com/health",
    "status": 200,
    "elapsed_ms": 63,
    "error": null,
    "healthy": true
  }
]
```

- `url`: the URL without query string or fragment, as in the text output.
- `status`: the HTTP status, or `null` when there was no answer.
- `elapsed_ms`: milliseconds until the answer or the error.
- `error`: why there was no answer, otherwise `null`.
- `healthy`: whether the status counts as healthy, following `--expect`.

```sh
api-health --json --count 10 https://api.example.com/health | jq '[.[].elapsed_ms] | max'
```

### In CI

```yaml
- name: Smoke test
  run: uvx --from git+https://github.com/isumitjha/api-health api-health "$PREVIEW_URL/health"
```

## Safe by default

- **Only what you name is contacted.** There is no crawling, and redirects are not followed, so a check never ends up on another host. The standard `HTTP_PROXY`/`HTTPS_PROXY` variables are honoured.
- **No secrets from the URL in the output.** Query strings and fragments are shown as `?…`. URLs with `user:password@` are refused and never echoed. Error messages that could quote the request are reduced to the error's name, and control characters from the server are stripped. This applies to `--json` output too. A secret in the URL *path* (some webhook URLs work that way) is shown, so keep those out of shared logs.
- **Bodies are never read.** Only the status line is used, so large or sensitive responses are not downloaded.
- **Plain `http` and `https` only.** `file://`, `ftp://` and other schemes are rejected.

## Development

```sh
uv sync
uv run ruff check . && uv run ruff format --check . && uv run ty check
uv run pytest
```

Tests use a stand-in opener and make no network requests. See [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE)
