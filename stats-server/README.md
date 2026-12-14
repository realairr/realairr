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

On Oracle ARM the SOCKS proxy listens on host loopback port 1080. Create the
dedicated `profile-stats-proxy` system group, install the two systemd units
from `ops/` and enable and start `profile-stats-lastfm-proxy.socket`. Set
`LASTFM_PROXY_GID` to that group's numeric ID in the Compose environment. Use
`docker compose -f docker-compose.yml -f ops/compose.loopback-proxy.yml up -d --build`.
Only the Last.fm worker mounts the socket. Chromium connects to a temporary
loopback listener inside that worker, and the host proxy keeps its loopback
binding.
