"""Single-recipient MIME construction for an authorised self-hosted mail relay.

This module deliberately does not open network connections. A future delivery worker
must recheck consent and resolve tenant-scoped recipient/payload references, then use
the organisation's approved relay and verified sender identity.
"""
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate


def mailbox(value):
    if not isinstance(value, str) or len(value) > 254 or any(ord(c) < 33 or ord(c) > 126 for c in value):
        raise ValueError("Expected one ASCII mailbox")
    addr = Address(addr_spec=value)
    if not addr.username or not addr.domain or addr.addr_spec != value:
        raise ValueError("Expected one canonical mailbox")
    return addr


def build_message(sender, recipient, subject, body, message_id):
    if not isinstance(subject, str) or not subject.strip() or len(subject) > 200 or "\r" in subject or "\n" in subject:
        raise ValueError("Invalid subject")
    if not isinstance(body, str) or not body.strip() or len(body.encode("utf-8")) > 262144:
        raise ValueError("Invalid body")
    from uuid import UUID
    ident = str(UUID(str(message_id)))
    source, target = mailbox(sender), mailbox(recipient)
    message = EmailMessage()
    message["From"] = source
    message["To"] = target
    message["Subject"] = subject
    message["Date"] = formatdate(usegmt=True)
    message["Message-ID"] = "<" + ident + "@" + source.domain + ">"
    message.set_content(body)
    return message
