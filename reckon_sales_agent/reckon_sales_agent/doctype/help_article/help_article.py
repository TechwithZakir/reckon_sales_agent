import frappe
from frappe.model.document import Document


class HelpArticle(Document):
    """Help Article (CA4). The stored HTML and search text are always computed here from the Markdown, so an edit made
    anywhere (desk form, API, import) can never leave unsafe markup behind."""

    def validate(self):
        from reckon_sales_agent.conversations.helpcenter import articles

        portal = frappe.db.get_value("Help Portal", self.portal, ["company", "image_domains"], as_dict=True)
        if not portal or portal["company"] != self.company:
            frappe.throw("Choose one of your own help centers.")
        self.title = " ".join((self.title or "").split())
        if not self.title:
            frappe.throw("Give the article a title.")
        if self.slug and not articles.valid_slug(self.slug):
            frappe.throw("The article address can use letters, numbers and single dashes.")
        taken = articles.taken_slugs(self.company, self.portal, self.locale, exclude=self.name)
        if not self.slug:
            self.slug = articles.slugify(self.title, taken)
        elif self.slug in taken:
            frappe.throw("Another article in this language already uses that address.", frappe.DuplicateEntryError)
        derived = articles.derived_fields(self.body_markdown or "", articles.image_hosts_of(portal["image_domains"]))
        self.body_html, self.body_text = derived["body_html"], derived["body_text"]

    def on_update(self):
        from reckon_sales_agent.conversations.events import on_help_article_update

        on_help_article_update(self)

    def on_trash(self):
        from reckon_sales_agent.conversations.events import on_help_article_update

        self.status = "Archived"
        on_help_article_update(self)
