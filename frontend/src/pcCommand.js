import { WINDOWS } from './i18n.js';

const LINUX_COMMANDS = {
  check: './foliowarden.sh check',
  reset: './foliowarden.sh password reset',
};
const WINDOWS_COMMANDS = {
  check: '.venv\\Scripts\\python backend\\safety.py check',      // i18n-ok
  reset: '.venv\\Scripts\\python backend\\applock.py reset',      // i18n-ok
};

/** What to type in the folder of the app on the PC. */
export const pcCommand = (name) => (WINDOWS ? WINDOWS_COMMANDS : LINUX_COMMANDS)[name];
