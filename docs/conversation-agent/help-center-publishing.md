# Help Center: publishing guide (CA4)

For the people who write and publish help articles. Plain language; the screens follow `docs/plain-language-ui.md`.

## Set up
1. Open **Help Center** in the Desk. Click **Create your help center** and give it a name and an address (letters, numbers, dashes). It is served at `/help/<address>` on your site.
2. Optional: a main language (English or Bangla), a second language, an accent colour, a contact link for visitors who find no answer, and your own domain.
3. Add **Topics** (categories). They group articles on the home page.
4. Write articles (**New article**). Use the editor in Markdown: `# heading`, `**bold**`, `- list`, `[link](https://…)`. Pictures are links only; the picture's website must be listed under *Websites your pictures come from*.
5. **Publish** an article. The help center itself can only be made public when at least one article is published.

## Article life
Draft → In review → Published → Archived. Publishing asks for confirmation. Changing a published article keeps the earlier versions (**History**). Changing an address keeps the old one working (301 redirect).

## Translations
Open an article and choose **Write a translation**. A translation is its own article in the other language, linked to the original. The public page offers a language switch only where both exist.

## Import
**Import from a web page or text** reads a public page (https only; private and internal addresses are refused) or pasted text and gives you Markdown to review. Nothing is saved until you save it.

## What the public sees
Home (topics, search), topic pages, article pages, search with live suggestions, a "Was this helpful?" vote, a sitemap and robots file. Pages are cleaned of anything unsafe before they are shown. An article can be hidden from search engines (*noindex*). Search words that find nothing are listed for you so you can write the missing article.

## The Support assistant
Published articles are used by the Support assistant automatically (see `skills/conversations-assistant.md`). Unpublishing or archiving an article removes it from the assistant's knowledge.
