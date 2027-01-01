// How regions write numbers, amounts, dates and times. Made by tools/regions.mjs; the server and the tests read the same file.
import DATA from './regions.json' with { type: 'json' };

export const REGIONS = DATA.regions;
