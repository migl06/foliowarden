// Long lists on the phone: the first rows and a button for the rest. On the PC (0) everything is shown.
import { createContext, useContext, useState } from 'react';
import { shorten } from './shortList.js';
import { t } from './i18n';

export const Short = createContext(0);

/** [rows to show, button or null, on the phone?]; rows that `keep` accepts are never hidden. */
export function useShort(rows, keep) {
  const max = useContext(Short);
  const [all, setAll] = useState(false);
  const some = shorten(rows, max, keep);
  const button = some.length < rows.length && (
    <button type="button" data-all aria-expanded={all} onClick={() => setAll(!all)} className="mt-2 w-full min-h-11 rounded-xl bg-slate-800/50 text-sm text-sky-300">
      {all ? t('common.show_less') : t('phone.show_all', { n: rows.length })}
    </button>
  );
  return [all ? rows : some, button || null, max > 0];
}
