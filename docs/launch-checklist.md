# Publishing

For the maintainer. Directory rules were read on 24 December 2026; read them again before submitting.

## Before the repository goes public

- [ ] Check the name in the trademark registers (DPMA, EUIPO). To change it: `python3 tools/rename_app.py NAME`.
- [ ] Look at the pictures in `site/img/` (`python tools/site_images.py` makes them again).
- [ ] Have the [rights to contributions](../CONTRIBUTING.md#rights-to-contributions) checked by a lawyer and approve them.
      Only then remove the "not in force" notes (`CONTRIBUTING.md`, both READMEs, pull request template, `plugins.md`, the
      plugin repository). This can also wait: until then, nothing from others is accepted.
- [ ] Publish a first release with a version tag ([steps](github-settings.md#releases)). Several lists count from it.
      The number is in `VERSION`; for a later one change it there, in `server.json` and in `CHANGELOG.md`, and raise
      `versionCode` in `android/app/build.gradle`.

## Right after

- [ ] [Repository description, topics and project page](github-settings.md#description-homepage-and-topics).
- [ ] [Settings of the plugin repository](github-settings.md#plugin-repository).
- [ ] Google Search Console: add `https://migl06.github.io/foliowarden/` as a URL-prefix property and submit
      `sitemap.xml`. Crawlers only read `robots.txt` at the root of a host, so on `migl06.github.io/foliowarden/` it has no
      effect; the file matters if the page gets its own domain.
- [ ] Bing Webmaster Tools: the same (some AI searches use Bing's index).

## Directories

| Where | Rules, as far as checked | When |
|---|---|---|
| [Official MCP registry](https://registry.modelcontextprotocol.io) | `server.json` is prepared. A server without a published package needs an HTTPS `websiteUrl` ([requirements](https://github.com/modelcontextprotocol/registry/blob/main/docs/reference/server-json/official-registry-requirements.md)). The namespace `io.github.migl06/*` needs a GitHub login with `mcp-publisher`. Set `version` to the release first. | after the first release |
| [awesome-mcp-servers](https://github.com/punkpeye/awesome-mcp-servers/blob/main/CONTRIBUTING.md) | Public repository, one line in alphabetical order, and a link back to the server's listing on Glama (so list it there first). | after the first release |
| [awesome-selfhosted](https://github.com/awesome-selfhosted/awesome-selfhosted-data/blob/master/CONTRIBUTING.md) | Free license, tagged release, **first released more than 4 months ago**, actively maintained, working install instructions. Apps that need a separate server program are excluded, so check that the web app qualifies. **Entries written by an AI are not allowed and lead to a ban: write and submit this one yourself**, including the check box. | 4 months after the first release |
| AlternativeTo, as an alternative to Portfolio Performance, Ghostfolio and Wealthfolio | not checked | any time |
| A post where the users are (for example r/selfhosted, German finance forums) | rules of each place not checked; many restrict promoting your own project | when you can answer questions |

## Keep it honest

No bought links, no invented numbers, ratings or quotes. What helps most is that people use the project and link to it.
