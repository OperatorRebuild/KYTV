#!/usr/bin/env python3
"""KYTV line refresher — built to run on GitHub Actions, so no PC is needed.

Each run:
  1. logs into the KY IPTV shop (my.kyiptv.org) with the throwaway account below
  2. orders one $0 '36-hours-trial' line when the current line is nearly expired
  3. reads every active line's credentials from the client area
  4. rebuilds kytv.m3u (UK channels) and kytv-live.m3u (all live channels)
  5. writes lines.json with what is live

The workflow force-pushes those files, so the raw URLs never change.

Transport is curl (present on GitHub runners and Windows) because Cloudflare
403/400s Python's own HTTP client while accepting curl's headers. DNS is bypassed
with --resolve when the local resolver has the shop blocked.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time

HOST = "my.kyiptv.org"
EMAIL = "ky5gy4fws@guerrillamailblock.com"
PASSWORD = "Kx9!hczKcSKSzs3m"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/140.0.0.0 Safari/537.36")
KEEP = 1              # live lines to hold
MIN_HOURS = 3         # replace when the line has less than this left
PIN_USER = "samtv"    # fixed credentials — re-applied to every new line
PIN_PASS = "kytv2027"
OUT_UK, OUT_LIVE, OUT_STATE = "kytv.m3u", "kytv-live.m3u", "lines.json"
OUT_MOVIES, OUT_SERIES = "kytv-movies.m3u", "kytv-series.m3u"
JAR = os.path.join(tempfile.gettempdir(), "kytv-cookies.txt")
TMP = os.path.join(tempfile.gettempdir(), "kytv-body.html")
_ips = {}


def resolve(host):
    if host in _ips:
        return _ips[host]
    try:
        out = subprocess.run(["curl", "-s", "--max-time", "20",
                              f"https://dns.google/resolve?name={host}&type=A"],
                             capture_output=True, text=True).stdout
        for a in json.loads(out).get("Answer", []):
            if a.get("type") == 1:
                _ips[host] = a["data"]
                return _ips[host]
    except Exception:
        pass
    _ips[host] = None
    return None


def fetch(host, path, fields=None, follow=True):
    ip = resolve(host)
    cmd = ["curl", "-s", "-A", UA, "-b", JAR, "-c", JAR, "--max-time", "90",
           "-o", TMP, "-w", "%{http_code}", "-e", f"https://{host}/login"]
    if ip:
        cmd += ["--resolve", f"{host}:443:{ip}"]
    if follow:
        cmd += ["-L"]
    if fields:
        for k, v in fields.items():
            cmd += ["--data-urlencode", f"{k}={v}"]
    cmd.append(f"https://{host}{path}")
    subprocess.run(cmd, capture_output=True, text=True)
    try:
        return open(TMP, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""


def login():
    page = fetch(HOST, "/login")
    m = re.search(r'name="token"\s+value="([^"]+)"', page)
    token = m.group(1) if m else ""
    page = fetch(HOST, "/dologin.php", {"token": token, "username": EMAIL,
                                        "password": PASSWORD, "rememberme": "1"})
    return "logout" in page.lower()


def order_one():
    page = fetch(HOST, "/store/free-trial-subscription/36-hours-trial")
    m = re.search(r'name="token"\s+value="([^"]+)"', page)
    token = m.group(1) if m else ""
    fetch(HOST, "/cart.php?a=checkout&e=false", {
        "token": token, "custtype": "existing", "firstname": "Alex", "lastname": "Mercer",
        "email": EMAIL, "address1": "12 Test Street", "city": "London",
        "state": "Greater London", "postcode": "E1 6AN", "country": "GB",
        "phonenumber": "7700091234", "paymentmethod": "banktransfer", "notes": "",
        "checkout": "Complete Order"})


def harvest():
    listing = fetch(HOST, "/clientarea.php?action=products")
    out = {}
    for sid in sorted(set(re.findall(r'productdetails&(?:amp;)?id=(\d+)', listing))):
        page = fetch(HOST, f"/clientarea.php?action=productdetails&id={sid}")
        user = re.search(r'id="iptv_username"[^>]*value="([^"]*)"', page)
        pwd = re.search(r'id="iptv_password"[^>]*value="([^"]*)"', page)
        exp = re.search(r"Expires\s*([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9:]{8})",
                        re.sub(r"<[^>]+>", " ", page))
        if not (user and pwd):
            continue
        stamp = 0
        if exp:
            try:
                stamp = int(time.mktime(time.strptime(exp.group(1), "%Y-%m-%d %H:%M:%S")))
            except ValueError:
                stamp = 0
        out[sid] = {"username": user.group(1), "password": pwd.group(1),
                    "expires": exp.group(1) if exp else "", "epoch": stamp}
    return out


def split_series(text, min_entries=500, slug=lambda s: re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")):
    """Series are ~350k episodes; one flat file is unusable in a player. Split by group-title."""
    groups = {}
    extinf = None
    for line in text.splitlines():
        if line.startswith("#EXTINF"):
            extinf = line
        elif line.startswith("http") and extinf and "/series/" in line:
            grp = "other"
            if 'group-title="' in extinf:
                grp = extinf.split('group-title="', 1)[1].split('"', 1)[0] or "other"
            groups.setdefault(grp, []).append((extinf, line))
            extinf = None
    written = {}
    for grp, rows in groups.items():
        if len(rows) < min_entries:
            continue
        name = f"kytv-series-{slug(grp)}.m3u"
        body = ["#EXTM3U"]
        for e, u in rows:
            body += [e, u]
        open(name, "w", encoding="utf-8").write("\n".join(body) + "\n")
        written[name] = len(rows)
    return written


def pin_credentials(sid, user, pwd):
    """The shop gives each new line random 8-digit credentials. These two client actions
    (customAction=update_user / update_pass) rename it in place, so one login survives refreshes."""
    path = f"/clientarea.php?action=productdetails&id={sid}"
    page = fetch(HOST, path)
    tok = (re.search(r'name="token"\s+value="([^"]+)"', page) or [None, ""])[1]
    for action, field, value in (("update_user", "user_name", user),
                                 ("update_pass", "pass_word", pwd)):
        fetch(HOST, path, {"token": tok, "customAction": action,
                           "serviceid": sid, field: value})


def trim(text, kind):
    """kind: 'live' | 'uk' | 'movie' | 'series' — keeps only that part of the playlist."""
    out, extinf, n = ["#EXTM3U"], None, 0
    want = {"/live/"} if kind in ("live", "uk") else {f"/{kind}/"}
    for line in text.splitlines():
        if line.startswith("#EXTINF"):
            extinf = line
        elif line.startswith("http"):
            if extinf and any(w in line for w in want):
                keep = True
                if kind == "uk":
                    grp = ""
                    if 'group-title="' in extinf:
                        grp = extinf.split('group-title="', 1)[1].split('"', 1)[0].upper()
                    keep = grp.startswith("UK:") or "UNITED KINGDOM" in grp
                if keep:
                    out += [extinf, line]
                    n += 1
            extinf = None
    return "\n".join(out) + "\n", n


def main():
    if not login():
        sys.exit("login failed")
    print("logged in")

    lines = harvest()
    now = time.time()
    healthy = [k for k, v in lines.items() if v["epoch"] - now > MIN_HOURS * 3600]
    print(f"{len(lines)} lines, {len(healthy)} healthy")
    if len(healthy) < KEEP:
        print(f"ordering {KEEP - len(healthy)} line(s)")
        for _ in range(KEEP - len(healthy)):
            order_one()
            time.sleep(4)
        lines = harvest()
    if not lines:
        sys.exit("no lines on the account")

    best = max(lines, key=lambda k: lines[k]["epoch"])
    v = lines[best]
    if v["username"] != PIN_USER or v["password"] != PIN_PASS:
        print(f"pinning {best} to {PIN_USER}/{PIN_PASS}")
        pin_credentials(best, PIN_USER, PIN_PASS)
        lines = harvest()
        best = max(lines, key=lambda k: lines[k]["epoch"])
        v = lines[best]
    print(f"using {best}: {v['username']} exp {v['expires']}")
    full = fetch("serversx.net",
                 f"/get.php?username={v['username']}&password={v['password']}"
                 "&type=m3u_plus&output=ts")
    if not full.startswith("#EXTM3U"):
        sys.exit("playlist download failed")

    uk, n_uk = trim(full, "uk")
    live, n_live = trim(full, "live")
    movies, n_movies = trim(full, "movie")
    open(OUT_UK, "w", encoding="utf-8").write(uk)
    open(OUT_LIVE, "w", encoding="utf-8").write(live)
    open(OUT_MOVIES, "w", encoding="utf-8").write(movies)
    series_files = split_series(full)
    json.dump({"generated": int(now), "line": best, "lines": lines},
              open(OUT_STATE, "w"), indent=1)
    print(f"{OUT_UK}: {n_uk} UK channels | {OUT_LIVE}: {n_live} live | "
          f"{OUT_MOVIES}: {n_movies} movies")
    print(f"series split into {len(series_files)} playlists:")
    for name, count in sorted(series_files.items()):
        print(f"  {name}: {count} episodes")


if __name__ == "__main__":
    main()
