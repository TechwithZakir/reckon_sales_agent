import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.conversations.errors import ChannelError
from reckon_sales_agent.conversations.widget import config as widget_config
from reckon_sales_agent.providers import captcha


class ConvWidgetConfig(Document):
    """The look and rules of one website chat. The public key is publishable; the allowed websites decide where it works."""

    def validate(self):
        if not widget_config.PUBLIC_KEY.match(self.public_key or ""):
            frappe.throw(_("The chat key is not valid. Make a new one from Chat and channels."), frappe.ValidationError)
        if frappe.db.exists("Conv Widget Config", {"public_key": self.public_key, "name": ["!=", self.name]}):
            frappe.throw(_("Another chat already uses this key. Make a new one."), frappe.ValidationError)
        if not self.is_new() and self.has_value_changed("public_key"):
            frappe.throw(_("The chat key cannot be edited by hand. Use “Make a new key” in Chat and channels."),
                         frappe.ValidationError)
        try:
            self.allowed_origins = "\n".join(widget_config.validate_origins(self.allowed_origins or ""))
        except ChannelError as exc:
            frappe.throw(_(exc.message_for_user), frappe.ValidationError)
        self.turnstile_site_key = (self.turnstile_site_key or "").strip() or None
        if self.turnstile_site_key and not captcha.SITE_KEY.match(self.turnstile_site_key):
            frappe.throw(_("The Turnstile site key does not look right. Copy it again from Cloudflare."), frappe.ValidationError)
        if self.captcha_mode in ("On suspicion", "Always") and not (self.turnstile_site_key and self._secret_is_set()):
            frappe.throw(_("Add your Turnstile site key and secret key before turning the human check on."),
                         frappe.ValidationError)

    def _secret_is_set(self) -> bool:
        """A secret typed just now, or one saved earlier (the saved one is never read into the form)."""
        typed = self.get("turnstile_secret")
        if typed and set(typed) != {"*"}:
            return bool(captcha.SECRET_KEY.match(typed))
        return bool(self.get_password("turnstile_secret", raise_exception=False)) if not self.is_new() else False

    def on_update(self):
        widget_config.forget_cached(self.public_key)

    def on_trash(self):
        widget_config.forget_cached(self.public_key)
