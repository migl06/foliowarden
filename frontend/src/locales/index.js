// One file per language. A new one: copy en.json, translate the values, add two lines here (docs/uebersetzen.md).
import de from './de.json' with { type: 'json' };
import en from './en.json' with { type: 'json' };
import es from './es.json' with { type: 'json' };
import fr from './fr.json' with { type: 'json' };

export const LOCALES = { de, en, fr, es };
