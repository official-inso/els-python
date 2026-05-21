from inso_els import ErrorEntry, fields_from_headers, normalize_language


def test_extracts_known_headers_case_insensitive():
    headers = {
        "User-Agent": "Mozilla/5.0 Chrome/124",
        "Accept-Language": "en-US",
        "Referer": "https://ref.example",
        "X-Other": "ignored",
    }
    fields = fields_from_headers(headers, url="/api/checkout")
    assert fields == {
        "url": "/api/checkout",
        "user_agent": "Mozilla/5.0 Chrome/124",
        "language": "en-US",
        "referrer": "https://ref.example",
    }


def test_language_is_normalized_to_first_tag():
    fields = fields_from_headers(
        {"accept-language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7"}
    )
    assert fields["language"] == "ru-RU"


def test_normalize_language_helper():
    assert normalize_language("ru-RU,ru;q=0.9") == "ru-RU"
    assert normalize_language("x" * 50) == "x" * 20


def test_long_user_agent_and_referrer_are_clamped():
    fields = fields_from_headers(
        {"user-agent": "U" * 5000, "referer": "https://r/" + "a" * 5000}
    )
    assert len(fields["user_agent"]) == 1000
    assert len(fields["referrer"]) == 2000


def test_lowercase_headers_and_referrer_alias():
    fields = fields_from_headers({"referrer": "https://r"})
    assert fields == {"referrer": "https://r"}


def test_omits_missing_and_empty():
    assert fields_from_headers({}) == {}
    assert fields_from_headers({"user-agent": ""}) == {}


def test_splat_into_error_entry():
    entry = ErrorEntry(
        message="boom",
        **fields_from_headers({"user-agent": "UA"}, url="/x"),
    )
    assert entry.message == "boom"
    assert entry.url == "/x"
    assert entry.user_agent == "UA"
