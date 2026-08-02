import logging

from wenveil.utils.secure_logging import PrivacyFilter


def test_privacy_filter_redacts_common_secrets_and_identifiers():
    dummy_key = "sk-" + "testvalue123"
    dummy_phone = "1" + "0" * 10
    dummy_id = "0" * 18
    record = logging.LogRecord(
        "test",
        logging.ERROR,
        __file__,
        1,
        "key=%s phone=%s id=%s email=%s",
        (dummy_key, dummy_phone, dummy_id, "a@example.com"),
        None,
    )
    assert PrivacyFilter().filter(record)
    rendered = record.getMessage()
    assert dummy_key not in rendered
    assert dummy_phone not in rendered
    assert dummy_id not in rendered
    assert "a@example.com" not in rendered
