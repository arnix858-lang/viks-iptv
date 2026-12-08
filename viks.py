#!/usr/bin/env python3
"""Viks.tv -> IPTV playlist resolver."""
import argparse
import base64
import http.server
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = "https://live.viks.tv"
CATALOG = BASE + "/tv3/"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

DECOY_KEYS = ["556GG", "D4FG5F", "R4RGR3V", "3SFVFF1O", "2TF5D8X2NQ"]
SEP = "F"

GENRE_CATEGORIES = [
    ("Футбольные", "/futbolnye_kanalyze"),
    ("Спортивные", "/sportivnye_kanalyze"),
    ("Детские", "/tv_detskie_kanalyze"),
    ("Новостные", "/tv_novostnye_kanalyze"),
    ("Фильмы и сериалы", "/kanal_filmov_serialov_online"),
    ("Музыкальные", "/tv_muzykalnye_kanalyze"),
    ("Образовательные", "/obrazovatelnye_kanalyze_online"),
    ("Развлекательные", "/razvlekatelnye_kanalyze"),
]
DEFAULT_GENRE = "Прочее"


def fetch(url, referer=None, timeout=20):
    headers = {"User-Agent": UA}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(req, timeout=timeout)


def fetch_text(url, referer=None, timeout=25):
    try:
        return fetch(url, referer=referer, timeout=timeout).read().decode("utf-8", "replace")
    except Exception:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(url, headers={"User-Agent": UA, **({"Referer": referer} if referer else {})})
        return urllib.request.urlopen(req, timeout=timeout, context=ctx).read().decode("utf-8", "replace")


def _b1(key):
    return base64.b64encode(key.encode("utf-8")).decode("ascii")


def decode_file(token):
    cur = token
    for _ in range(8):
        if not cur.startswith("#2"):
            break
        a = cur[2:]
        for key in reversed(DECOY_KEYS):
            a = a.replace(SEP + _b1(key), "", 1)
        pad = (-len(a)) % 4
        raw = base64.b64decode(a + "=" * pad)
        cur = raw.decode("utf-8", "replace")
    return cur


def parse_channel_html(html):
    kodk = re.search(r'var kodk="([^"]+)"', html)
    kos = re.search(r'var kos="([^"]+)"', html)
    fil = re.search(r'file:"([^"]+)"', html)
    if not (kodk and kos and fil):
        raise ValueError("token fields not found")
    payload = decode_file(fil.group(1))
    m = re.search(r"\{v1\}(.*?)\{v2\}([A-Za-z0-9]*)", payload)
    if not m:
        raise ValueError("v1/v2 markers not found in payload")
    return payload, kodk.group(1) + m.group(1) + kos.group(1) + m.group(2)


def resolve_slug(slug):
    url = f"{BASE}/{slug}.html"
    html = fetch_text(url)
    return parse_channel_html(html)


def list_channels():
    html = fetch_text(CATALOG)
    out = []
    pat = re.compile(r'class="all_tv"><a href="([^"]+)" title="([^"]*)"[^>]*><img[^>]*src="([^"]*)"')
    for slug_path, title, logo in pat.findall(html):
        slug = slug_path.strip("/")
        if slug.endswith(".html"):
            slug = slug[:-5]
        if not slug:
            continue
        if logo.startswith("/"):
            logo = BASE + logo
        out.append({"slug": slug, "name": title, "logo": logo})
    return out


def category_slugs(path):
    html = fetch_text(BASE + path)
    pat = re.compile(r'class="all_tv"><a href="([^"]+)" title="([^"]*)"[^>]*><img[^>]*src="([^"]*)"')
    out = []
    for slug_path, title, logo in pat.findall(html):
        slug = slug_path.strip("/")
        if slug.endswith(".html"):
            slug = slug[:-5]
        if not slug:
            continue
        if logo.startswith("/"):
            logo = BASE + logo
        out.append({"slug": slug, "name": title, "logo": logo})
    return out


GENRE_KEYWORDS = [
    ("Футбольные", ("футбол", "football", "soccer", "футбольные")),
    ("Спортивные", ("спорт", "sport", "боец", "бокс", "теннис", "mma", "ufc", "cricket", "basketball", "hockey", "фигур")),
    ("Детские", ("детск", "kids", "мульт", "cartoon", "nick", "disney", "карусель", "gulli", "tiji", "boomerang", "children", "мульти")),
    ("Новостные", ("новост", "news", "новости")),
    ("Фильмы и сериалы", ("кино", "фильм", "cinema", "сериал", "serial", "фильмы", "кино")),
    ("Музыкальные", ("муз", "music", "mtv", "vh1", "bridge", "hits", "pop", "rock")),
    ("Образовательные", ("наук", "science", "discovery", "nat geo", "путешествие", "эколог", "education", "edu", "viasat", "animal", "history")),
    ("Развлекательные", ("развлек", "entertainment", "тнт", "стс", "пятниц", "ю tv", "tnt")),
]


def genre_map():
    m = {}
    allslugs = {c["slug"] for c in list_channels()}
    for g, p in GENRE_CATEGORIES:
        try:
            cats = category_slugs(p)
        except Exception:
            continue
        if not cats or len(cats) >= len(allslugs):
            continue
        for c in cats:
            if c["slug"] in allslugs and c["slug"] not in m:
                m[c["slug"]] = g
    return m


def genre_for(slug, name, cmap):
    n = (name or "").lower()
    for g, kws in GENRE_KEYWORDS:
        for kw in kws:
            if kw in n:
                return g
    g = cmap.get(slug)
    if g:
        return g
    return DEFAULT_GENRE


def follow_m3u8(stream_url):
    r = fetch(stream_url, referer=BASE + "/")
    return r.geturl(), r.read().decode("utf-8", "replace")


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "ViksIPTV/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _base_url(self):
        host = self.headers.get("Host") or f"{self.server.server_address[0]}:{self.server.server_address[1]}"
        return f"http://{host}"

    def _send(self, code, body=b"", ctype="text/plain; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/playlist.m3u", "/playlist.m3u8"):
            return self._playlist()
        if path.startswith("/s/"):
            return self._stream(urllib.parse.unquote(path[3:]))
        if path == "/health":
            return self._send(200, b"ok")
        return self._send(404, b"not found")

    def _playlist(self):
        base = self._base_url()
        try:
            channels = list_channels()
        except Exception as e:
            return self._send(502, f"catalog error: {e}")
        lines = ["#EXTM3U"]
        for ch in channels:
            lines.append(
                f'#EXTINF:-1 tvg-id="{ch["slug"]}" tvg-name="{ch["name"]}" '
                f'tvg-logo="{ch["logo"]}" group-title="Viks.tv",{ch["name"]}'
            )
            lines.append(f'{base}/s/{ch["slug"]}')
        return self._send(200, "\n".join(lines) + "\n", "application/vnd.apple.mpegurl")

    def _stream(self, slug):
        candidate = slug if slug.endswith(".html") else slug + ".html"
        try:
            _payload, stream_url = resolve_slug(slug)
        except Exception as e:
            try:
                html = fetch_text(f"{BASE}/{candidate}")
                _payload, stream_url = parse_channel_html(html)
            except Exception as e2:
                self.log_message("resolve failed for %s: %s / %s", slug, e, e2)
                return self._send(502, f"resolve failed: {e2}")
        self.log_message("302 %s -> %s", slug, stream_url)
        return self._send(302, b"", "text/plain", {"Location": stream_url})


def cmd_list(_args):
    for ch in list_channels():
        print(f'{ch["slug"]:<40} {ch["name"]}')


def cmd_url(args):
    payload, stream_url = resolve_slug(args.slug.strip("/").replace(".html", ""))
    print("payload   :", payload)
    print("stream url:", stream_url)
    try:
        final, body = follow_m3u8(stream_url)
        segs = [l for l in body.splitlines() if l and not l.startswith("#")]
        print("m3u8 final:", final)
        print("segments  :", len(segs), "(e.g.", (segs[0] if segs else "-"), ")")
    except urllib.error.HTTPError as e:
        print("m3u8 error:", e.code)


def cmd_m3u(args):
    base = args.base.rstrip("/")
    channels = list_channels()
    lines = ["#EXTM3U"]
    for ch in channels:
        lines.append(
            f'#EXTINF:-1 tvg-id="{ch["slug"]}" tvg-name="{ch["name"]}" '
            f'tvg-logo="{ch["logo"]}" group-title="Viks.tv",{ch["name"]}'
        )
        lines.append(f'{base}/s/{ch["slug"]}')
    text = "\n".join(lines) + "\n"
    if args.out == "-":
        sys.stdout.write(text)
    else:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"wrote {len(channels)} channels to {args.out}")


def cmd_build(args):
    cmap = genre_map()
    channels = list_channels()
    lines = ["#EXTM3U"]
    count = 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(resolve_slug, ch["slug"]) for ch in channels]
        for ch, fut in zip(channels, futs):
            try:
                _payload, url = fut.result(timeout=40)
            except Exception:
                continue
            g = genre_for(ch["slug"], ch["name"], cmap)
            lines.append(
                f'#EXTINF:-1 tvg-id="{ch["slug"]}" tvg-name="{ch["name"]}" '
                f'tvg-logo="{ch["logo"]}" group-title="{g}",{ch["name"]}'
            )
            lines.append(url)
            count += 1
    text = "\n".join(lines) + "\n"
    if args.out == "-":
        sys.stdout.write(text)
    else:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    print(f"wrote {count} channels to {args.out}")


def cmd_serve(args):
    httpd = http.server.ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"playlist: http://{args.host}:{args.port}/playlist.m3u", flush=True)
    print("press Ctrl+C to stop", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


def main():
    ap = argparse.ArgumentParser(description="Viks.tv IPTV playlist resolver")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="list channel slugs").set_defaults(func=cmd_list)

    p = sub.add_parser("url", help="debug one channel")
    p.add_argument("slug")
    p.set_defaults(func=cmd_url)

    p = sub.add_parser("m3u", help="write a local-base playlist")
    p.add_argument("out", nargs="?", default="-")
    p.add_argument("--base", default="http://127.0.0.1:8800")
    p.set_defaults(func=cmd_m3u)

    p = sub.add_parser("build", help="write genre-grouped snapshot with direct s.viks URLs")
    p.add_argument("out", nargs="?", default="-")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("serve", help="run the live M3U server")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8800)
    p.set_defaults(func=cmd_serve)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
