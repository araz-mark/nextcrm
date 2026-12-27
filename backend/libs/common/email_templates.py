"""Branded HTML email templates for Next CRM.

Email-client-safe markup: table layout, inline CSS, no external stylesheets.
Colours mirror ``frontend/src/theme/tokens.ts`` (cream canvas #F7F5EE, brand
yellow #FFD400, ink #0D0D0D) so the mail reads as the same product. The logo
is a hosted PNG — SVG is not rendered by Gmail/Outlook — resolved from
``EMAIL_LOGO_URL`` (or ``{EMAIL_CRM_BASE_URL}/nextcrm-logo-email.png``).

Every template returns ``(subject, html, text)`` so callers can hand both
bodies to :func:`backend.libs.common.email_service.send_email`.
"""

from html import escape
from typing import Optional, Tuple

from backend.libs.common.config import get_config

# Palette mirrored from frontend/src/theme/tokens.ts + brand.ts.
_CANVAS = "#F7F5EE"
_SURFACE = "#FFFFFF"
_INK = "#0D0D0D"
_BRAND = "#FFD400"
_BORDER = "#E7E3D5"
_MUTED = "#667085"
_ACCENT_TEXT = "#7A5F00"

_FONT = "'Inter', 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"


def _logo_url() -> str:
    config = get_config().email
    if config.logo_url:
        return config.logo_url
    return f"{config.crm_base_url.rstrip('/')}/nextcrm-logo-email.png"


def _base_layout(*, heading: str, body_html: str, preheader: str) -> str:
    """Shared chrome: logo header, white card, Aerosolz footer."""
    logo = escape(_logo_url(), quote=True)
    return f"""\
<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/xhtml">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="color-scheme" content="light" />
  <title>{escape(heading)}</title>
</head>
<body style="margin:0; padding:0; background-color:{_CANVAS}; font-family:{_FONT};">
  <div style="display:none; max-height:0; overflow:hidden;">{escape(preheader)}</div>
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:{_CANVAS};">
    <tr>
      <td align="center" style="padding:32px 16px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;">
          <tr>
            <td align="center" style="padding:0 0 24px 0;">
              <img src="{logo}" alt="Next CRM" width="200" style="display:block; width:200px; max-width:200px; height:auto; border:0;" />
            </td>
          </tr>
          <tr>
            <td style="background-color:{_SURFACE}; border:1px solid {_BORDER}; border-radius:14px; padding:36px 32px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                <tr>
                  <td style="padding:0 0 4px 0;">
                    <div style="width:44px; height:4px; background-color:{_BRAND}; border-radius:2px; font-size:0; line-height:0;">&nbsp;</div>
                  </td>
                </tr>
                <tr>
                  <td style="font-family:{_FONT}; font-size:20px; font-weight:600; color:{_INK}; padding:16px 0 8px 0;">
                    {escape(heading)}
                  </td>
                </tr>
                <tr>
                  <td style="font-family:{_FONT}; font-size:14px; line-height:22px; color:{_INK};">
                    {body_html}
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td align="center" style="padding:24px 8px 0 8px; font-family:{_FONT}; font-size:12px; line-height:18px; color:{_MUTED};">
              <strong style="color:{_INK};">Next CRM</strong> is a project of
              <strong style="color:{_INK};">Aerosolz</strong>.<br />
              You received this email because an account was created for you on Next CRM.<br />
              &copy; Aerosolz. All rights reserved.
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


def _button(url: str, label: str) -> str:
    """Yellow CTA with dark ink label (13.6:1 contrast, mirrors the app)."""
    safe_url = escape(url, quote=True)
    return f"""\
<table role="presentation" cellpadding="0" cellspacing="0" style="margin:24px 0;">
  <tr>
    <td align="center" bgcolor="{_BRAND}" style="border-radius:10px;">
      <a href="{safe_url}" target="_blank"
         style="display:inline-block; padding:12px 28px; font-family:{_FONT}; font-size:14px; font-weight:600; color:{_INK}; text-decoration:none; border-radius:10px;">
        {escape(label)}
      </a>
    </td>
  </tr>
</table>"""


def render_verification_email(
    *,
    name: Optional[str],
    email: str,
    verify_url: str,
    expires_hours: int,
    tenant_name: Optional[str] = None,
    is_admin: bool = False,
) -> Tuple[str, str, str]:
    """Verification mail for a new tenant admin or a new staff user."""
    display_name = (name or "").strip() or email
    safe_name = escape(display_name)
    safe_tenant = escape((tenant_name or "").strip())
    safe_url = escape(verify_url, quote=True)

    if is_admin and safe_tenant:
        subject = "Verify your email — your Next CRM workspace is ready"
        intro = (
            f"Hi {safe_name},<br /><br />"
            f"Your Next CRM workspace for <strong>{safe_tenant}</strong> has been created "
            f"and your administrator account is ready. Confirm this email address to "
            f"secure your account."
        )
        text_intro = (
            f"Hi {display_name},\n\n"
            f"Your Next CRM workspace for {tenant_name} has been created and your "
            f"administrator account is ready. Confirm this email address to secure "
            f"your account."
        )
    elif safe_tenant:
        subject = "Verify your email — you've been added to Next CRM"
        intro = (
            f"Hi {safe_name},<br /><br />"
            f"You've been added to the <strong>{safe_tenant}</strong> workspace on "
            f"Next CRM. Confirm this email address to secure your account."
        )
        text_intro = (
            f"Hi {display_name},\n\n"
            f"You've been added to the {tenant_name} workspace on Next CRM. "
            f"Confirm this email address to secure your account."
        )
    else:
        subject = "Verify your email — Next CRM"
        intro = (
            f"Hi {safe_name},<br /><br />"
            f"An account was created for you on Next CRM. Confirm this email "
            f"address to secure your account."
        )
        text_intro = (
            f"Hi {display_name},\n\n"
            f"An account was created for you on Next CRM. Confirm this email "
            f"address to secure your account."
        )

    body_html = f"""\
<p style="margin:0 0 8px 0;">{intro}</p>
{_button(verify_url, "Verify email address")}
<p style="margin:0 0 16px 0; font-size:13px; color:{_MUTED};">
  This link expires in <strong>{expires_hours} hours</strong> and can only be used once.
  If the button doesn't work, copy this link into your browser:<br />
  <a href="{safe_url}" style="color:{_ACCENT_TEXT}; word-break:break-all;">{safe_url}</a>
</p>
<p style="margin:0; font-size:13px; color:{_MUTED};">
  You can sign in with the password your administrator shared with you and
  change it anytime from your profile. If you weren't expecting this account,
  you can safely ignore this email.
</p>"""

    html = _base_layout(
        heading="Confirm your email address",
        body_html=body_html,
        preheader="One click to verify your Next CRM account.",
    )
    text = (
        f"{text_intro}\n\n"
        f"Verify your email address: {verify_url}\n\n"
        f"This link expires in {expires_hours} hours and can only be used once.\n"
        f"You can sign in with the password your administrator shared with you "
        f"and change it anytime from your profile.\n"
        f"If you weren't expecting this account, you can safely ignore this email.\n\n"
        f"— Next CRM, a project of Aerosolz"
    )
    return subject, html, text