// Which sayings of the library a reader of this language gets: each one once, translated where there is a translation.
export function sayingsFor(library, lang) {
  const inLang = library.filter((q) => q.sprache === lang && q.original);
  const translated = new Set(inLang.map((q) => q.original));
  // German readers also get the German originals, everyone else only the English ones
  const originals = library.filter((q) => !q.original && (q.sprache === 'en' || q.sprache === lang) && !translated.has(q.text));
  return [...inLang, ...originals];
}

/** Hiding a saying also hides it after a switch of the language. */
export const isHidden = (q, hidden) => hidden.includes(q.text) || hidden.includes(q.original);
