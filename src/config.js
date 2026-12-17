// Where the leaderboards and GitHub auth service live, without a trailing slash.
//
// While SCORES is empty, and always on a copy of the site on localhost, runs are kept in the
// visitor's own browser and the page says so. For same-origin HttpOnly session cookies
// (__Host-pterion_session), deploy the API behind the same HTTPS origin as the static site
// (forwarding /auth/* and /api/*) and set AUTH = '' and SCORES = '/api'.
export const SCORES = 'https://pterion-scores.pterion.workers.dev';
export const AUTH = '';
