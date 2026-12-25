// Where the leaderboards are kept: the address of the score service (see server/README.md),
// without a slash at the end. While it is empty, and always on a copy of the site on localhost,
// runs are kept in the visitor's own browser and the page says so.
export const SCORES = 'https://pterion-scores.pterion.workers.dev';

// Accounts: the publishable keys of the Clerk application (see server/README.md). CLERK is the
// production one (pk_live_…), used on pterion.online; CLERK_TEST the development one (pk_test_…),
// used on localhost. While the one for this address is empty, there are no accounts and everyone
// types a username, as before.
export const CLERK = 'pk_live_Y2xlcmsucHRlcmlvbi5vbmxpbmUk';
export const CLERK_TEST = 'pk_test_Y2xvc2UtZmxvdW5kZXItMzUyNi5jbGVyay5hY2NvdW50cy5kZXYk';
