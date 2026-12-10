# Tourism Works Here — the value-of-tourism hub

An industry and community website about the value of tourism. Staff edit it
in a browser at **/admin**. There's no code to touch, and the live site updates
about a minute after they publish.

## How it works

- **content/** holds all the words and numbers, one file per page, story,
  job, report, person and event. The /admin editor changes these files.
- **build.py** turns those files into the finished website (in `public/`).
  Vercel runs it after every change, so the live site is always plain,
  fast HTML that search engines and AI assistants can read.
- **admin/** is the editor. **api/** handles "Log in with GitHub".
- **assets/** has the design (`site.css`; colors are at the top) and
  anything uploaded through the editor.

Preview it on this Mac:

```bash
python3 build.py && python3 -m http.server 8123 --directory public
```

then open http://localhost:8123.

## Going live (one time, about 20 minutes)

1. **Put the code on GitHub.** Create a new repository (for example
   `tourism-hub`) and push this folder to it.
2. **Connect Vercel.** In Vercel, choose *Add New → Project*, import the
   repository and click Deploy. Vercel reads `vercel.json`, so there are no
   settings to change.
3. **Create the sign-in app on GitHub.** Go to *GitHub → Settings → Developer
   settings → OAuth Apps → New OAuth App*:
   - Homepage URL: your site address, for example `https://tourism-hub.vercel.app`
   - Authorization callback URL: the same address followed by `/api/callback`

   Then copy the **Client ID** and generate a **Client secret**.
4. **Give them to Vercel.** In the Vercel project, open *Settings →
   Environment Variables* and add:
   - `OAUTH_GITHUB_CLIENT_ID`: the Client ID
   - `OAUTH_GITHUB_CLIENT_SECRET`: the Client secret

   Then redeploy (*Deployments → ⋯ → Redeploy*).
5. **Try it.** Open `your-site/admin`, click *Login with GitHub*, and approve
   the sign-in.

**Custom domain later?** Add it in Vercel (*Settings → Domains*), put it in
*Site settings → Site address* in the editor, and update both URLs in the
GitHub OAuth app to the new domain.

## Adding editors

Each editor needs a free GitHub account. Add them to the repository on GitHub
(*Settings → Collaborators → Add people*) with **Write** access. Once they
accept, they can log in at /admin.

## Editing guide for staff

- **Live preview:** the right side of the editor shows the page as you type, in the
  site's own design. Lists of news, jobs and so on show as a yellow stand-in box
  there, and fill in on the live site. Click the eye icon to hide or show the preview.
- **Pages:** each page is a stack of *blocks* (text, stat tiles, charts, cards,
  FAQs, forms, downloads, video, lists). Open a page, change a block, or use
  *Add block* to add one, then drag to reorder. Click **Publish** when done.
- **News & stories, Job board, Research library, People, Events:** add one
  item at a time. They appear on the right pages automatically. Jobs drop off
  after their closing date, and events drop off once they've ended.
- **Sample tags:** every number and placeholder starts with a yellow
  **SAMPLE** tag. When you enter real data, untick *Sample* on that item.
- **Forms** (data requests, job posts, event or deal submissions, speaker
  requests, contact): build the form in Microsoft Forms or Google Forms,
  copy its share link, and paste it into the form block. Tick *Show the form
  on the page* to show it in the page instead of as a button.
- **Newsletter:** paste your signup link into *Site settings → Newsletter
  signup link*.
- **Links:** to link to another page, use its address, such as `/careers/`.
  For other sites, use the full `https://…` address.
- **Menu, footer, contact details and social links:** these are in *Site settings*.
