## rss-reader

**Author:** remywwo
**Version:** 0.0.1
**Type:** tool

### Description

RSS Reader is a Dify tool plugin that fetches RSS or Atom feeds and returns a normalized article list.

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
