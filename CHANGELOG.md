# Changelog

Notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0]

### Added

- Check one or more HTTP(S) endpoints and report status and latency; 2xx and 3xx count as healthy, and redirects are reported rather than followed.
- `--timeout` per endpoint; results print as they arrive.
- Query strings and credentials never appear in output, error text is sanitised, and response bodies are never read.
