# Viks.tv IPTV playlist

Live IPTV playlist sourced from https://live.viks.tv/tv3/.

## Как это работает

Channel stream URLs are obfuscated server-side with a short-lived token. The real
HLS URL is derived by decoding the per-channel token (Playerjs `#2` scheme) and is
valid ~5 hours, after which the player must re-resolve.

## Playlist

`playlist.m3u` is regenerated hourly by GitHub Actions and contains channels
grouped by genre (`group-title`).

Playlist URL (GitHub Pages):

    https://arnix858-lang.github.io/viks-iptv/playlist.m3u

Raw URL:

    https://raw.githubusercontent.com/arnix858-lang/viks-iptv/main/playlist.m3u

## Local generation

    python3 viks.py list
    python3 viks.py build playlist.m3u
    python3 viks.py serve --host 127.0.0.1 --port 8800
