from uuid import uuid4

import pytest

from backend.mail_message import build_message


def test_single_recipient_mail_message():
    ident = uuid4()
    msg = build_message("sender@example.test", "recipient@example.test", "Notice", "Test only", ident)
    assert msg["To"].addresses[0].addr_spec == "recipient@example.test"
    assert msg["Message-ID"] == f"<{ident}@example.test>"
    assert msg.get_content().strip() == "Test only"
    assert msg["Bcc"] is None


@pytest.mark.parametrize("value", ["a@example.test,b@example.test", "a@example.test\\nBcc:b@example.test", "a@example.test\r\nBcc:b@example.test", "a"])
def test_invalid_recipient(value):
    with pytest.raises((ValueError, TypeError)):
        build_message("sender@example.test", value, "Notice", "Test only", uuid4())


def test_header_injection():
    with pytest.raises(ValueError):
        build_message("sender@example.test", "recipient@example.test", "Subject\r\nBcc: injected@example.test", "Test", uuid4())
