import argparse
import json
from email.message import Message
from http.client import BadStatusLine, InvalidURL
from urllib.error import HTTPError, URLError

import pytest

from api_health import cli
from api_health.cli import (
    NoRedirects,
    Result,
    check,
    line,
    positive_count,
    positive_seconds,
    redact,
    status_codes,
    summary,
    validate_url,
)

TOKEN = "s3cr3tToken"


class Response:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def raising(exc):
    def opener(*args, **kwargs):
        raise exc

    return opener


def test_success_sends_a_user_agent_and_reads_no_body():
    seen = {}

    def opener(request, timeout):
        seen["agent"], seen["timeout"] = request.get_header("User-agent"), timeout
        return Response(204)

    result = check("https://example.org/health", 3, opener=opener)
    assert result.status == 204 and result.healthy() and result.elapsed_ms >= 0
    assert seen == {"agent": f"api-health/{cli.VERSION}", "timeout": 3}


def test_redirects_are_reported_not_followed():
    assert NoRedirects().redirect_request(None, None, 301, "Moved", {}, "https://x") is None
    assert check.__defaults__ == (cli.OPENER.open,)  # the default opener never redirects
    moved = HTTPError("https://x", 301, "Moved Permanently", Message(), None)
    assert check("http://example.org", 1, opener=raising(moved)).healthy()


@pytest.mark.parametrize(
    ("exc", "status", "error"),
    [
        (HTTPError("https://x", 503, "Service Unavailable", Message(), None), 503, None),
        (TimeoutError(), None, "timed out"),
        (URLError("nodename nor servname provided"), None, "nodename nor servname provided"),
        (ConnectionResetError("connection reset"), None, "connection reset"),
        (
            InvalidURL(f"URL can't contain control characters. '/h?token={TOKEN} x'"),
            None,
            "InvalidURL",
        ),
        (BadStatusLine("\x1b[31mevil"), None, "BadStatusLine"),
        (ConnectionResetError("reset \x1b[2J by peer"), None, "reset ?[2J by peer"),
    ],
)
def test_failures(exc, status, error):
    result = check("https://example.org", 1, opener=raising(exc))
    assert (result.status, result.error, result.healthy()) == (status, error, False)


@pytest.mark.parametrize(
    "url",
    ["file:///etc/passwd", "ftp://example.org", "example.org", "https://", "https://user:pw@x.org"],
)
def test_url_validation_rejects(url):
    with pytest.raises(argparse.ArgumentTypeError):
        validate_url(url)


def test_url_validation_accepts_http_and_https():
    for url in ("http://localhost:8000/health", "https://example.org/a?b=c"):
        assert validate_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        f"https://[bad/?token={TOKEN}",
        f"htps://user:{TOKEN}@example.org/",
        f"gopher://example.org/?token={TOKEN}",
    ],
)
def test_invalid_urls_are_never_echoed_with_secrets(url):
    with pytest.raises(argparse.ArgumentTypeError) as exc:
        validate_url(url)
    assert TOKEN not in str(exc.value)


def test_redact():
    assert redact(f"https://api.example.org/v1/status?token={TOKEN}#frag") == (
        "https://api.example.org/v1/status?…"
    )
    assert redact(f"http://user:{TOKEN}@[::1]:8080/x") == "http://[::1]:8080/x"
    assert redact("https://[bad") == "<invalid URL>"
    assert TOKEN not in line(Result(f"https://x.org/?token={TOKEN}", 200, 12))


@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "soon"])
def test_timeout_must_be_positive(value):
    with pytest.raises(argparse.ArgumentTypeError):
        positive_seconds(value)


def test_main_checks_every_url_and_fails_if_any_is_unhealthy(monkeypatch, capsys):
    statuses = {"https://a.example": 200, "https://b.example": 500, "https://c.example": 302}
    monkeypatch.setattr(cli, "check", lambda url, timeout: Result(url, statuses[url], 5))
    assert cli.main(["https://a.example", "https://c.example"]) == 0
    assert cli.main(["https://b.example", "https://a.example"]) == 1
    output = capsys.readouterr().out.splitlines()
    assert output[-2:] == ["500      5 ms  https://b.example", "200      5 ms  https://a.example"]


def test_summary_measures_latency_over_answers_only():
    attempts = [(200, 30), (None, 1), (500, 10), (200, 20)]
    results = [Result("https://a.example/?k=v", status, ms) for status, ms in attempts]
    assert (
        summary(results) == "https://a.example/?…  2/4 healthy  min 10 ms  median 20 ms  max 30 ms"
    )
    assert (
        summary([Result("https://a.example", None, 5)])
        == "https://a.example  0/1 healthy  no responses"
    )


@pytest.mark.parametrize("value", ["0", "-2", "1.5", "many", "", "\u00b2"])
def test_count_must_be_a_positive_integer(value):
    with pytest.raises(argparse.ArgumentTypeError):
        positive_count(value)


def test_any_failed_attempt_fails_the_run(monkeypatch, capsys):
    statuses = iter([200, 502, 200])  # the failure is in the middle, not last
    pauses = []
    monkeypatch.setattr(cli, "check", lambda url, timeout: Result(url, next(statuses), 7))
    monkeypatch.setattr(cli.time, "sleep", pauses.append)
    assert cli.main(["https://a.example", "--count", "3", "--interval", "0.5"]) == 1
    assert pauses == [0.5, 0.5]
    assert capsys.readouterr().out.splitlines()[-1] == (
        "https://a.example  2/3 healthy  min 7 ms  median 7 ms  max 7 ms"
    )


def test_status_codes():
    assert status_codes("200,204") == {200, 204}
    assert status_codes("401") == {401}


@pytest.mark.parametrize("value", ["", "200,", "2xx", "99", "600", "200;204", "-200", "\u00b2"])
def test_status_codes_rejects(value):
    with pytest.raises(argparse.ArgumentTypeError):
        status_codes(value)


@pytest.mark.parametrize(
    ("args", "status", "code"),
    [
        ([], 302, 0),
        (["--expect", "200"], 302, 1),  # a redirect is not good enough here
        (["--expect", "401"], 401, 0),  # the endpoint must refuse anonymous requests
        (["--expect", "401"], 200, 1),
        (["--expect", "200,204"], 204, 0),
        (["--expect", "200,204"], None, 1),
    ],
)
def test_expect_decides_which_statuses_are_healthy(monkeypatch, args, status, code):
    monkeypatch.setattr(cli, "check", lambda url, timeout: Result(url, status, 5))
    assert cli.main(["https://a.example", *args]) == code


def test_summary_counts_healthy_attempts_against_expect(monkeypatch, capsys):
    statuses = iter([204, 200])
    monkeypatch.setattr(cli, "check", lambda url, timeout: Result(url, next(statuses), 7))
    monkeypatch.setattr(cli.time, "sleep", lambda seconds: None)
    assert cli.main(["https://a.example", "--count", "2", "--expect", "204"]) == 1
    assert capsys.readouterr().out.splitlines()[-1] == (
        "https://a.example  1/2 healthy  min 7 ms  median 7 ms  max 7 ms"
    )


def test_json_lists_every_attempt_without_secrets(monkeypatch, capsys):
    answers = iter([(200, None), (503, None), (None, "timed out"), (204, None)])

    def fake_check(url, timeout):
        status, error = next(answers)
        return Result(url, status, 9, error)

    monkeypatch.setattr(cli, "check", fake_check)
    monkeypatch.setattr(cli.time, "sleep", lambda seconds: None)
    secret = f"https://a.example/health?token={TOKEN}"
    assert cli.main(["--json", "--count", "2", secret, "https://b.example"]) == 1
    output = capsys.readouterr().out
    assert TOKEN not in output
    redacted = "https://a.example/health?…"
    assert json.loads(output) == [
        {"url": redacted, "status": 200, "elapsed_ms": 9, "error": None, "healthy": True},
        {"url": redacted, "status": 503, "elapsed_ms": 9, "error": None, "healthy": False},
        {
            "url": "https://b.example",
            "status": None,
            "elapsed_ms": 9,
            "error": "timed out",
            "healthy": False,
        },
        {
            "url": "https://b.example",
            "status": 204,
            "elapsed_ms": 9,
            "error": None,
            "healthy": True,
        },
    ]


def test_json_healthy_follows_expect(monkeypatch, capsys):
    monkeypatch.setattr(cli, "check", lambda url, timeout: Result(url, 401, 5))
    assert cli.main(["--json", "--expect", "401", "https://a.example"]) == 0
    assert [item["healthy"] for item in json.loads(capsys.readouterr().out)] == [True]
