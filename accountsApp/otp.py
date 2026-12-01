"""Email OTP for parent and student signup."""
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

OTP_LIFETIME = timedelta(minutes=10)
RESEND_COOLDOWN = timedelta(seconds=60)
PENDING_LIFETIME = timedelta(hours=1)
MAX_ATTEMPTS = 5
MAX_SENDS = 5


def _hash(code):
    return salted_hmac("accountsApp.otp", code, algorithm="sha256").hexdigest()


def send_otp(pending):
    """Email a fresh code. Raises if the mail server rejects it; the old code then stays valid."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    send_mail(
        subject="Your Scholaroid verification code",
        message=(
            f"Hello {pending.username},\n\n"
            f"Your verification code is {code}\n\n"
            f"It expires in {int(OTP_LIFETIME.total_seconds() // 60)} minutes. "
            "If you did not sign up for Scholaroid, ignore this email."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[pending.email],
        fail_silently=False,
    )
    pending.otp_hash = _hash(code)
    pending.attempts = 0
    pending.sent_count += 1
    pending.sent_at = timezone.now()
    pending.save()


def is_expired(pending):
    return timezone.now() - pending.sent_at > OTP_LIFETIME


def resend_wait_seconds(pending):
    remaining = pending.sent_at + RESEND_COOLDOWN - timezone.now()
    return max(0, int(remaining.total_seconds()))


def code_matches(pending, code):
    return constant_time_compare(pending.otp_hash, _hash(code))
