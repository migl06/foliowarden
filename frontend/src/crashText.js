// What a crash may say about itself: the error text and the names of the components. Never values, so amounts and quoted
// content are masked (an engine likes to quote the data it choked on).
const LONG = 300, DEEP = 20;

export function crashText(error, stack = '') {
  let message = String(error?.message ?? error)
    .replace(/(["`])[^]*\1/g, '$1…$1')
    .replace(/(?<![#\d])\d(?:[\d.,'’\s]*\d)?/g, '#');   // "#418" is React's own number of an error
  if (message.length > LONG) message = `${message.slice(0, LONG)}…`;
  const names = [...String(stack || '').matchAll(/^\s*(?:at ([A-Z][\w$.]*)(?: \(|$)|([A-Z][\w$.]*)@)/gm)].map((m) => m[1] || m[2]);
  return [`${error?.name || 'Error'}: ${message}`, names.slice(0, DEEP).join(' < ')].filter(Boolean).join('\n'); // i18n-ok: technical
}
