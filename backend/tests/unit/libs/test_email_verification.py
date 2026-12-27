"""Unit tests for the branded verification email and token hashing.

No database and no network: the template is pure rendering, and the token
helper is a pure hash. DB-bound flows (issue/verify/resend) are exercised
against the live dev database, not here.
"""

from backend.libs.auth.email_verification import _hash_token
from backend.libs.common.email_templates import render_verification_email


def _render(**overrides):
    params = dict(
        name="Ali Raza",
        email="ali@example.com",
        verify_url="http://localhost:5173/verify-email?token=abc123",
        expires_hours=24,
        tenant_name="Acme Traders",
        is_admin=False,
    )
    params.update(overrides)
    return render_verification_email(**params)


class TestVerificationTemplate:
    def test_branding_and_footer(self):
        subject, html, text = _render()
        assert "Next CRM" in subject
        # Brand palette + logo + Aerosolz attribution.
        assert "#FFD400" in html
        assert "#0D0D0D" in html
        assert "nextcrm-logo-email.png" in html
        assert "Aerosolz" in html
        assert "a project of Aerosolz" in text

    def test_admin_variant_mentions_workspace(self):
        subject, html, _ = _render(is_admin=True)
        assert "workspace is ready" in subject
        assert "Acme Traders" in html
        assert "administrator account" in html

    def test_staff_variant_mentions_workspace(self):
        subject, html, _ = _render(is_admin=False)
        assert "added to Next CRM" in subject
        assert "Acme Traders" in html

    def test_user_input_is_escaped(self):
        _, html, _ = _render(
            name="<script>alert(1)</script>",
            tenant_name="Acme & Co <b>x</b>",
        )
        assert "<script>alert(1)</script>" not in html
        assert "&lt;script&gt;" in html
        assert "Acme &amp; Co" in html

    def test_link_and_expiry_in_both_bodies(self):
        _, html, text = _render(expires_hours=48)
        assert "token=abc123" in html
        assert "token=abc123" in text
        assert "48 hours" in html
        assert "48 hours" in text

    def test_missing_name_falls_back_to_email(self):
        _, html, text = _render(name=None)
        assert "ali@example.com" in html
        assert "ali@example.com" in text


class TestTokenHash:
    def test_hash_is_sha256_hex(self):
        digest = _hash_token("abc123")
        assert len(digest) == 64
        int(digest, 16)  # hex-only

    def test_hash_is_deterministic_and_distinct(self):
        assert _hash_token("abc123") == _hash_token("abc123")
        assert _hash_token("abc123") != _hash_token("abc124")