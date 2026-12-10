// Step 1 of signing in to /admin: send the editor to GitHub to approve access.
// Needs OAUTH_GITHUB_CLIENT_ID set in the Vercel project's environment variables.
const crypto = require('crypto');

module.exports = (req, res) => {
  const clientId = process.env.OAUTH_GITHUB_CLIENT_ID;
  if (!clientId) {
    res.statusCode = 500;
    res.end('Site editor sign-in is not set up yet: OAUTH_GITHUB_CLIENT_ID is missing.');
    return;
  }

  const host = req.headers['x-forwarded-host'] || req.headers.host;
  const state = crypto.randomBytes(16).toString('hex');
  const params = new URLSearchParams({
    client_id: clientId,
    redirect_uri: `https://${host}/api/callback`,
    scope: 'repo',
    state,
  });

  res.setHeader('Set-Cookie',
    `cms_oauth_state=${state}; Path=/api; HttpOnly; Secure; SameSite=Lax; Max-Age=600`);
  res.statusCode = 302;
  res.setHeader('Location', `https://github.com/login/oauth/authorize?${params}`);
  res.end();
};
