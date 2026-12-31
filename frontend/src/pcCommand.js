import { WINDOWS } from './i18n.js';

const LINUX_COMMANDS = {
  check: './foliowarden.sh check',
  reset: './foliowarden.sh password reset',
};
// this form works also where Windows does not run scripts by default
const PS1 = 'powershell -ExecutionPolicy Bypass -File foliowarden.ps1';      // i18n-ok
const WINDOWS_COMMANDS = {
  check: `${PS1} check`,      // i18n-ok
  reset: `${PS1} password reset`,      // i18n-ok
};

/** What to type in the folder of the app on the PC. */
export const pcCommand = (name) => (WINDOWS ? WINDOWS_COMMANDS : LINUX_COMMANDS)[name];
