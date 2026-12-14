# Profile cards

Run `docker compose up -d --build` from this directory. The API listens on host
loopback port 8791 for the reverse proxy and reads the GitHub token from
`../github-stats/.env`.

The Last.fm worker runs on its own Docker network, without the API environment.
It publishes one validated-data input file to the shared cache volume. The API
mounts that volume read-only. Keep Chromium sandboxing enabled.

If Last.fm blocks direct requests from the host, set `LF_PROXY` in the Compose
environment to a proxy reachable from the worker network. A proxy bound only to
host loopback is unreachable from that network. Restrict any proxy listener to
the worker, and verify a successful refresh before switching public traffic.
Check for `Last.fm card refreshed` in the worker logs and for a valid SVG from
`http://127.0.0.1:8791/lastfm/card`. Preserve the cache volume across upgrades
so transient upstream failures do not remove the last successful card.
