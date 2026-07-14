## rss-reader

**Author:** remywwo
**Version:** 0.0.1
**Type:** tool

### Description

RSS Reader is a Dify tool plugin that fetches RSS or Atom feeds and returns a normalized article list.

### Source Repository

https://github.com/Remywwo/rss-reader

### Setup

1. Install the plugin in Dify from the packaged `.difypkg` file or from the Dify Marketplace after approval.
2. Add the RSS Reader tool to an application or workflow.
3. Provide a public RSS or Atom feed URL when invoking the tool.

No API key, account, or plugin credential is required.

### Connection Requirements

The Dify runtime must be able to make outbound `http` or `https` requests to the RSS or Atom feed URL supplied by the user.

Private, loopback, link-local, reserved, multicast, and unspecified IP addresses are rejected to reduce SSRF risk.

### Parameters

- `feed_url`: Required public RSS or Atom feed URL.
- `limit`: Optional maximum number of articles to return. Defaults to `30`, capped at `50`.
- `include_summary`: Optional boolean that controls whether article summaries are returned. Defaults to `true`.

### Output

The tool returns JSON with:

- `articles`: normalized article objects containing title, link, published time, author, id, categories, and optional summary.

The tool also declares `articles` in `output_schema`, so Dify workflows can use `articles` directly as the custom output variable.

### Security

Only `http` and `https` URLs are accepted. URLs resolving to private, loopback, link-local, reserved, multicast, or unspecified IP addresses are blocked to reduce SSRF risk.

### Compatibility and Limitations

- Designed for Dify Community Edition and Dify Cloud plugin runtimes.
- No platform-specific limitation is known.
- Feed availability, response time, and returned article metadata depend on the remote feed server.
- Redirects are not followed.
- Feed responses larger than 2 MB are rejected.

### Debugging

If you see `handshake failed, invalid key` while running the plugin, the plugin connected to the remote debug server but `REMOTE_INSTALL_KEY` is invalid or expired.

Update [`.env`](.env) with the current key from Dify's plugin debug page:

```env
INSTALL_METHOD=remote
REMOTE_INSTALL_URL=debug.dify.ai:5003
REMOTE_INSTALL_KEY=your-current-debug-key
```

Then restart the plugin process from this directory:

```bash
python -m main
```
