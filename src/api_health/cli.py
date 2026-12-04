"""Check that HTTP(S) endpoints are up, and how long they take to answer."""

import argparse
import json
import math
import statistics
import time
from collections.abc import Callable, Container
from dataclasses import dataclass
from http.client import HTTPException
from importlib.metadata import version
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

VERSION = version("isumitjha-api-health")
HEALTHY = range(200, 400)


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # report the 3xx answer itself instead of following it


OPENER = build_opener(NoRedirects)


@dataclass(frozen=True)
class Result:
    url: str
    status: int | None
    elapsed_ms: int
    error: str | None = None

    def healthy(self, expected: Container[int] = HEALTHY) -> bool:
        return self.status is not None and self.status in expected


def redact(url: str) -> str:
    """The URL without credentials, query string or fragment, which often carry secrets."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        netloc = f"[{host}]" if ":" in host else host
        if parts.port:
            netloc += f":{parts.port}"
    except ValueError:
        return "<invalid URL>"
    query = "…" if parts.query else ""
    return urlunsplit((parts.scheme, netloc, parts.path, query, ""))


def printable(text: str) -> str:
    """Drop control characters, so a server cannot write escape codes to the terminal."""
    return "".join(char if char.isprintable() else "?" for char in text)


def validate_url(value: str) -> str:
    try:
        parts = urlsplit(value)
        hostname = parts.hostname
    except ValueError as exc:
        raise argparse.ArgumentTypeError("not a valid URL") from exc
    if parts.scheme not in ("http", "https") or not hostname:
        raise argparse.ArgumentTypeError(f"not an http(s) URL: {redact(value)}")
    if parts.username or parts.password:
        raise argparse.ArgumentTypeError("URLs with embedded credentials are not accepted")
    return value


def positive_seconds(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError:
        seconds = math.nan
    if not (math.isfinite(seconds) and seconds > 0):
        raise argparse.ArgumentTypeError("must be a positive number of seconds")
    return seconds


def positive_count(value: str) -> int:
    if not value.isdecimal() or int(value) < 1:
        raise argparse.ArgumentTypeError("must be a whole number of at least 1")
    return int(value)


def status_codes(value: str) -> frozenset[int]:
    codes = value.split(",")
    if not all(code.isdecimal() and 100 <= int(code) <= 599 for code in codes):
        raise argparse.ArgumentTypeError("must be status codes from 100 to 599, such as 200,204")
    return frozenset(map(int, codes))


def check(url: str, timeout: float, opener: Callable = OPENER.open) -> Result:
    """Request `url` once. Only the status line is used; the body is never read."""
    request = Request(url, headers={"User-Agent": f"api-health/{VERSION}"})
    start = time.monotonic()

    def result(status: int | None, error: str | None = None) -> Result:
        return Result(url, status, round((time.monotonic() - start) * 1000), error)

    try:
        with opener(request, timeout=timeout) as response:
            return result(response.status)
    except HTTPError as exc:
        exc.close()
        return result(exc.code)
    except TimeoutError:
        return result(None, "timed out")
    except URLError as exc:
        return result(None, printable(str(exc.reason)))
    except (HTTPException, ValueError) as exc:
        # Their messages can quote the request line, query string included.
        return result(None, type(exc).__name__)
    except OSError as exc:
        return result(None, printable(str(exc) or type(exc).__name__))


def line(result: Result) -> str:
    status = str(result.status) if result.status else "ERR"
    error = f"  ({result.error})" if result.error else ""
    return f"{status:<4}{result.elapsed_ms:>6} ms  {redact(result.url)}{error}"


def record(result: Result, expected: Container[int]) -> dict:
    """One attempt for JSON output, with the URL redacted as in the text output."""
    return {
        "url": redact(result.url),
        "status": result.status,
        "elapsed_ms": result.elapsed_ms,
        "error": result.error,
        "healthy": result.healthy(expected),
    }


def summary(results: list[Result], expected: Container[int] = HEALTHY) -> str:
    """Healthy count, and latency over the attempts that got an answer."""
    healthy = sum(result.healthy(expected) for result in results)
    head = f"{redact(results[0].url)}  {healthy}/{len(results)} healthy"
    times = [result.elapsed_ms for result in results if result.status is not None]
    if not times:
        return f"{head}  no responses"
    median = round(statistics.median(times))
    return f"{head}  min {min(times)} ms  median {median} ms  max {max(times)} ms"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="api-health",
        description="Check that HTTP(S) endpoints answer without an error status.",
        epilog="Exit status: 0 if every endpoint answered an expected status (any 2xx or 3xx "
        "unless --expect is given), 1 otherwise, 2 on usage errors.",
    )
    parser.add_argument("urls", nargs="+", metavar="URL", type=validate_url)
    parser.add_argument(
        "--timeout",
        type=positive_seconds,
        default=10.0,
        metavar="SECONDS",
        help="how long to wait for each endpoint (default: 10)",
    )
    parser.add_argument(
        "--count",
        type=positive_count,
        default=1,
        metavar="N",
        help="check each endpoint N times and print a summary (default: 1)",
    )
    parser.add_argument(
        "--interval",
        type=positive_seconds,
        default=1.0,
        metavar="SECONDS",
        help="pause between repeated checks (default: 1)",
    )
    parser.add_argument(
        "--expect",
        type=status_codes,
        default=HEALTHY,
        metavar="CODES",
        help="comma-separated status codes that count as healthy (default: any 2xx or 3xx)",
    )
    parser.add_argument("--json", action="store_true", help="print every attempt as JSON")
    parser.add_argument("--version", action="version", version=VERSION)
    args = parser.parse_args(argv)
    healthy, records = True, []
    for url in args.urls:
        results = []
        for attempt in range(args.count):
            if attempt:
                time.sleep(args.interval)
            results.append(check(url, args.timeout))
            if not args.json:
                print(line(results[-1]), flush=True)
        if args.count > 1 and not args.json:
            print(summary(results, args.expect), flush=True)
        records += [record(result, args.expect) for result in results]
        healthy = healthy and all(result.healthy(args.expect) for result in results)
    if args.json:
        print(json.dumps(records, indent=2))
    return 0 if healthy else 1


if __name__ == "__main__":
    raise SystemExit(main())
