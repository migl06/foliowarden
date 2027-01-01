import { Fragment, useSyncExternalStore } from 'react';
import { getShown, subscribe, t } from './i18n';

/** Re-renders the component when the language or the region changes. App uses it; below it only what App does not render again needs it. */
export const useLang = () => useSyncExternalStore(subscribe, getShown);

const TAGS = { b: 'b', code: 'code', i: 'em' };

/** A text with <b>, <i> or <code> in it, or own elements: <Rich k="x.y" link={(s) => <a …>{s}</a>} /> for "… <link>here</link> …". */
export function Rich({ k, vars, ...own }) {
  const out = [];
  let pos = 0;
  const text = t(k, vars);
  for (const m of text.matchAll(/<(\w+)>(.*?)<\/\1>/g)) {
    const Tag = TAGS[m[1]];
    out.push(text.slice(pos, m.index), <Fragment key={m.index}>{own[m[1]] ? own[m[1]](m[2]) : Tag ? <Tag>{m[2]}</Tag> : m[2]}</Fragment>);
    pos = m.index + m[0].length;
  }
  return <>{out}{text.slice(pos)}</>;
}
