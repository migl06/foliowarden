import { useState } from 'react';
import { readAs, readNumber, t, typedNumber } from './i18n';

/**
 * A field for a number as the region writes it; its text stays with the parent, who reads it with readNumber(). What could be read in two
 * ways shows below how it is read before anything is saved, and the field takes that over when it is left.
 * `box`: classes of the frame, for its place in the row; everything else goes to the <input>.
 */
export function NumberInput({ value, onChange, onBlur, box = '', className = '', ...props }) {
  const [inside, setInside] = useState(false);
  const read = readAs(value);
  return (
    <span className={`relative block ${box}`}>
      <input inputMode="decimal" autoComplete="off" {...props} type="text" className={`${className} w-full`} value={value ?? ''} aria-invalid={read === null || undefined}
        onChange={(e) => onChange(e.target.value)} onFocus={() => setInside(true)}
        onBlur={() => { setInside(false); if (read) onChange(read); onBlur?.(read || value); }} />
      {(read === null || (inside && read)) && (
        <span role="status" data-read-as className={`absolute left-0 top-full z-20 mt-0.5 whitespace-nowrap rounded bg-slate-800 border border-slate-700 px-1.5 py-0.5 text-[11px] ${read === null ? 'text-rose-300' : 'text-sky-200'}`}>
          {read === null ? t('common.no_number') : `= ${read}`}
        </span>
      )}
    </span>
  );
}

/**
 * Saves on leaving the field; follows the stored value while nothing is typed. What is no number stays there, marked, and is not saved.
 * `clearable`: an emptied field is saved as '', otherwise the stored value comes back.
 */
export function NumberField({ value, onSave, clearable = false, ...props }) {
  const [edited, setEdited] = useState(null);
  const save = async (typed) => {
    const empty = !typed.trim(), v = readNumber(typed), stored = value == null || value === '' ? null : Number(value);
    if (v === null && !empty) return;
    if (empty ? clearable && stored !== null : v >= 0 && v !== stored) await onSave(empty ? '' : v);
    setEdited((now) => (now === typed ? null : now));
  };
  return <NumberInput {...props} value={edited ?? typedNumber(value)} onChange={setEdited} onBlur={save} onKeyDown={(e) => e.key === 'Enter' && e.target.blur()} />;
}

/** The number of a field, or an error that can be shown. Empty: null. */
export function numberOf(text) {
  if (text == null || String(text).trim() === '') return null;
  const n = readNumber(text);
  if (n === null) throw new Error(t('common.no_number_of', { text: String(text) }));
  return n;
}
