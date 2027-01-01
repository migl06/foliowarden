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

// The library names its sources in German; names of persons and books stay.
const SOURCE = [
  ['Aktionärsbrief', 'src_letter'],   // i18n-ok
  ['Berkshire-Hauptversammlung', 'src_meeting'],   // i18n-ok
  ['zitiert in', 'src_quoted'],   // i18n-ok
  ['Rede am', 'src_speech'],   // i18n-ok
  ['Briefe an Lucilius', 'src_seneca'],   // i18n-ok
  ['Der Wohlstand der Nationen', 'src_smith'],   // i18n-ok
  ['(nach ', 'src_after'],   // i18n-ok
  ['zitiert bei', 'src_quoted_at'],   // i18n-ok
].map(([german, key]) => [german, `surprise.${key}`]);
/** Where a saying is from, without its address, in the language of the reader. t: the translation. */
export const sourceOf = (quelle, t) => SOURCE.reduce((text, [german, key]) => text.replace(german, () => (german.startsWith('(') ? `(${t(key)} ` : t(key))), (quelle || '').split(', https://')[0]);
