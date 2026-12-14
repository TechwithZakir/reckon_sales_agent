// Message lookup from _locales (English and Bangla). Falls back to the key itself.
export function t(key, subs) {
  try {
    const m = chrome.i18n.getMessage(key, subs);
    return m || key;
  } catch (e) {
    return key;
  }
}

/** Fills every element with data-i18n (text), data-i18n-placeholder and data-i18n-label (aria-label). textContent only. */
export function applyI18n(root = document) {
  for (const node of root.querySelectorAll('[data-i18n]')) node.textContent = t(node.getAttribute('data-i18n'));
  for (const node of root.querySelectorAll('[data-i18n-placeholder]')) node.setAttribute('placeholder', t(node.getAttribute('data-i18n-placeholder')));
  for (const node of root.querySelectorAll('[data-i18n-label]')) node.setAttribute('aria-label', t(node.getAttribute('data-i18n-label')));
}
