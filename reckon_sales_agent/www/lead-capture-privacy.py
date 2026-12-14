"""The public privacy policy of the "Save to Reckon" Chrome extension (static page, served at /lead-capture-privacy)."""

no_cache = 0
sitemap = 1


def get_context(context):
    context.no_header = 1
    context.no_breadcrumbs = 1
    return context
