# Security Policy

This repository contains no credentials, tokens, account IDs, or private paths.

- `web-publish` reads Cloudflare credentials strictly from process environment variables, `<workspace>/.local/cloudflare.env`, or `$XDG_CONFIG_HOME/web-publish/cloudflare.env` (`~/.config/web-publish/cloudflare.env`), and rejects inputs containing the configured token or `.env` files.
- `map-image` reads `AMAP_KEY` from the environment or an explicit/local MCP JSON file without modifying it, and never writes credentialed request URLs to output manifests or error messages.
- Never commit `.env`, `cloudflare.env`, API keys, or publication state directories containing private drafts.
