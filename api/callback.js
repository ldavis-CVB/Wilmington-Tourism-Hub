// Step 2 of signing in to /admin: GitHub sends the editor back here with a
// one-time code, which is swapped for an access token and handed to the editor
// window that opened this popup. Needs OAUTH_GITHUB_CLIENT_ID and
// OAUTH_GITHUB_CLIENT_SECRET in the Vercel project's environment variables.

function page(status, payload) {
  const message = `authorization:github:${status}:${JSON.stringify(payload)}`;
  // Escape "<" so nothing in the payload can close the script tag.
  const literal = JSON.stringify(message).replace(/</g, '\\u003c');
  return `<!DOCTYPE html><html><body><p>Signing in…</p><script>
(function () {
  var message = ${literal};
  function receive(e) {
    if (e.origin !== window.location.origin) return;
    window.opener.postMessage(message, e.origin);
    window.removeEventListener('message', receive);
  }
  window.addEventListener('message', receive);
  window.opener.postMessage('authorizing:github', window.location.origin);
})();
</script></body></html>`;
}

function readCookie(req, name) {
  const match = (req.headers.cookie || '').match(new RegExp(`(?:^|;\\s*)${name}=([^;]+)`));
  return match ? match[1] : null;
}

module.exports = async (req, res) => {
  const send = (status, payload) => {
    res.setHeader('Content-Type', 'text/html; charset=utf-8');
    res.setHeader('Set-Cookie', 'cms_oauth_state=; Path=/api; HttpOnly; Secure; SameSite=Lax; Max-Age=0');
    res.end(page(status, payload));
  };

  const url = new URL(req.url, `https://${req.headers.host}`);
  const code = url.searchParams.get('code');
  const state = url.searchParams.get('state');

  if (!code || !state || state !== readCookie(req, 'cms_oauth_state')) {
    send('error', { message: 'Sign-in expired or was not started here. Close this window and try again.' });
    return;
  }

  try {
    const response = await fetch('https://github.com/login/oauth/access_token', {
      method: 'POST',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: JSON.stringify({
        client_id: process.env.OAUTH_GITHUB_CLIENT_ID,
        client_secret: process.env.OAUTH_GITHUB_CLIENT_SECRET,
        code,
      }),
    });
    const data = await response.json();
    if (!data.access_token) {
      send('error', { message: data.error_description || 'GitHub did not approve the sign-in.' });
      return;
    }
    send('success', { token: data.access_token, provider: 'github' });
  } catch (err) {
    send('error', { message: 'Could not reach GitHub. Try again in a moment.' });
  }
};
