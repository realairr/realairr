# Profile cards

Run `docker compose up -d --build` from this directory. The API listens on host
loopback port 8791 for the reverse proxy and reads the GitHub token from
`../github-stats/.env`.

The API refreshes all three GitHub cards in one background job every 30 minutes
(`CACHE_TTL` in seconds). Requests serve the last rendered cards while GitHub is
slow or unavailable. The job retries failures after 60 seconds. Keep
`/data/last-good` across restarts so the cards are available before the first
successful refresh. With an empty cache, card requests return HTTP 503 until
the first snapshot is ready.

The music card counts Spotify plays seen through Lanyard (Discord presence),
polled every 30 seconds, over a rolling 30 days. History lives in
`/data/music.json`; keep it across upgrades.
