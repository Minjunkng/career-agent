"""Optional SMTP delivery for the owner, with a durable dashboard inbox by default."""

import os
import smtplib
import ssl
from email.message import EmailMessage

from career_agent.review import inbox_delivery


def configured_sender():
    host = os.getenv("CAREER_AGENT_SMTP_HOST")
    if not host:
        return inbox_delivery
    recipient = os.getenv("CAREER_AGENT_NOTIFICATION_TO")
    sender = os.getenv("CAREER_AGENT_NOTIFICATION_FROM")
    if not recipient or not sender:
        raise ValueError("SMTP requires an explicit owner recipient and sender")
    port = int(os.getenv("CAREER_AGENT_SMTP_PORT", "465"))
    username = os.getenv("CAREER_AGENT_SMTP_USER")
    password = os.getenv("CAREER_AGENT_SMTP_PASSWORD")
    if bool(username) != bool(password):
        raise ValueError("SMTP credentials must be configured together")

    def deliver(notice):
        message = EmailMessage()
        message["To"] = recipient
        message["From"] = sender
        message["Subject"] = "Career Agent application activity"
        message.set_content(
            f"{notice['kind'].capitalize()}: {notice['title']} at {notice['employer']}\n"
            + (f"Application: {notice['application_id']}\n" if notice["application_id"] else "")
            + (f"Review deadline (UTC): {notice['deadline']}\n" if notice["deadline"] else "")
            + "Open your private Career Agent dashboard to review the materials.\n",
        )
        with smtplib.SMTP_SSL(host, port, timeout=12, context=ssl.create_default_context()) as smtp:
            if username:
                smtp.login(username, password)
            return not smtp.send_message(message, from_addr=sender, to_addrs=[recipient])

    return deliver
