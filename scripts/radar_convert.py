#!/usr/bin/env python3
"""Convert NodesRadar US V2Ray subscription to Clash YAML proxies.

Input:  radarhub.top/by-country/united-states.txt — base64 blob, one V2Ray
         link per line (vmess / vless / trojan / ss / hysteria / hysteria2 /
         tuic / anytls / ssr).
Output: radar-us.yaml — {'proxies': [...]} in Clash/Mihomo format.

Notes:
- vmess nodes carry their name inside the JSON "ps" field; other protocols
  carry it in the URL #fragment. A node with no name anywhere falls back to
  "US-<proto>-<server>:<port>".
- ssr is dropped (Mihomo/Clash Verge does not support SSR) — currently 1 node.
- No endpoint dedup: the source repeats the same ~228 servers under 729
  different names, and the phone lists all 729; keeping every line preserves
  the phone's list and names 1:1 (only names are forced unique).
- Pure stdlib + pyyaml, same as aggregate.py.
"""

import base64
import json
import re
import sys
import urllib.parse

import yaml

SOURCE_URL = "https://radarhub.top/by-country/united-states.txt"


def b64d(s):
    s = s.strip()
    s += "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s).decode("utf-8", "ignore")


def parse_qs(query):
    return {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}


def split_link(link):
    """Return (scheme, body, fragment_name)."""
    scheme, rest = link.split("://", 1)
    if "#" in rest:
        rest, frag = rest.split("#", 1)
        name = urllib.parse.unquote(frag)
    else:
        name = ""
    return scheme.lower(), rest, name


def parse_userinfo_hostport(body):
    """userinfo@host:port[?query] -> (userinfo, host, port, query_dict)."""
    if "?" in body:
        body, query = body.split("?", 1)
        q = parse_qs(query)
    else:
        q = {}
    if "@" in body:
        userinfo, hostport = body.rsplit("@", 1)
    else:
        userinfo, hostport = "", body
    hostport = hostport.split("/")[0]  # some links carry a trailing "/" path
    if ":" in hostport:
        host, port = hostport.rsplit(":", 1)
    else:
        host, port = hostport, ""
    return urllib.parse.unquote(userinfo), host, int(port) if port else 0, q


def conv_vmess(link):
    _, body, _frag = split_link(link)
    j = json.loads(b64d(body))
    name = (j.get("ps") or "").strip()
    p = {
        "name": name,
        "type": "vmess",
        "server": j["add"],
        "port": int(j["port"]),
        "uuid": j["id"],
        "alterId": int(j.get("aid") or 0),
        "cipher": j.get("scy") or "auto",
    }
    if (j.get("tls") or "").lower() == "tls":
        p["tls"] = True
        if j.get("sni"):
            p["servername"] = j["sni"]
        elif j.get("host"):
            p["servername"] = j["host"]
    if j.get("alpn"):
        p["alpn"] = [x.strip() for x in str(j["alpn"]).split(",") if x.strip()]
    if j.get("fp"):
        p["fingerprint"] = j["fp"]
    net = (j.get("net") or "tcp").lower()
    p["network"] = net
    if net == "ws":
        p["ws-opts"] = {
            "path": j.get("path") or "/",
            "headers": {"Host": j.get("host") or j["add"]},
        }
    elif net == "grpc":
        p["grpc-opts"] = {"grpc-service-name": j.get("path") or ""}
    elif net == "h2":
        p["h2-opts"] = {
            "host": [j["host"]] if j.get("host") else [],
            "path": j.get("path") or "/",
        }
    elif net == "http":
        p["http-opts"] = {
            "path": [j.get("path") or "/"],
            "headers": {"Host": [j["host"]]} if j.get("host") else {},
        }
    if j.get("allowInsecure") or j.get("insecure"):
        p["skip-cert-verify"] = True
    return p


def conv_vless(link):
    _, body, name = split_link(link)
    uuid, host, port, q = parse_userinfo_hostport(body)
    p = {"name": name, "type": "vless", "server": host, "port": port, "uuid": uuid}
    if q.get("flow"):
        p["flow"] = q["flow"]
    sec = (q.get("security") or "").lower()
    if sec == "reality":
        p["tls"] = True
        p["reality-opts"] = {
            "public-key": q.get("pbk", ""),
            "short-id": q.get("sid", ""),
        }
    elif sec == "tls":
        p["tls"] = True
    if q.get("sni"):
        p["servername"] = q["sni"]
    if q.get("fp"):
        p["fingerprint"] = q["fp"]
    if q.get("alpn"):
        p["alpn"] = [x.strip() for x in q["alpn"].split(",") if x.strip()]
    net = (q.get("type") or "tcp").lower()
    p["network"] = net
    if net == "ws":
        p["ws-opts"] = {
            "path": q.get("path") or "/",
            "headers": {"Host": q.get("host") or host},
        }
    elif net == "grpc":
        p["grpc-opts"] = {"grpc-service-name": q.get("serviceName") or ""}
    return p


def conv_trojan(link):
    _, body, name = split_link(link)
    password, host, port, q = parse_userinfo_hostport(body)
    p = {
        "name": name,
        "type": "trojan",
        "server": host,
        "port": port,
        "password": password,
    }
    if q.get("sni"):
        p["sni"] = q["sni"]
    if q.get("allowInsecure") in ("1", "true"):
        p["skip-cert-verify"] = True
    if q.get("alpn"):
        p["alpn"] = [x.strip() for x in q["alpn"].split(",") if x.strip()]
    net = (q.get("type") or "tcp").lower()
    if net == "ws":
        p["network"] = "ws"
        p["ws-opts"] = {
            "path": q.get("path") or "/",
            "headers": {"Host": q.get("host") or host},
        }
    return p


def conv_ss(link):
    _, body, name = split_link(link)
    if "?" in body:
        body, query = body.split("?", 1)
        q = parse_qs(query)
    else:
        q = {}
    if "@" in body:
        left, right = body.rsplit("@", 1)
        try:
            left_dec = b64d(left)
        except Exception:
            left_dec = left
        if ":" not in left_dec:
            raise ValueError("ss: no cipher:password")
        method, password = left_dec.split(":", 1)
        host, port = right.rsplit(":", 1)
    else:
        dec = b64d(body)
        m = re.match(r"^(.+?):(.+?)@(.+):(\d+)$", dec)
        if not m:
            raise ValueError("ss: unparsable whole-base64 form")
        method, password, host, port = m.groups()
    p = {
        "name": name,
        "type": "ss",
        "server": host,
        "port": int(port),
        "cipher": method,
        "password": password,
    }
    if q.get("plugin"):
        parts = q["plugin"].split(";")
        p["plugin"] = parts[0]
        opts = {}
        for kv in parts[1:]:
            if "=" in kv:
                k, v = kv.split("=", 1)
                opts[k] = v
        if opts:
            p["plugin-opts"] = opts
    return p


def conv_hysteria(link):
    _, body, name = split_link(link)
    auth, host, port, q = parse_userinfo_hostport(body)
    p = {"name": name, "type": "hysteria", "server": host, "port": port}
    if auth:
        p["auth_str"] = auth
    elif q.get("auth"):
        p["auth_str"] = q["auth"]
    if q.get("alpn"):
        p["alpn"] = [x.strip() for x in q["alpn"].split(",") if x.strip()]
    if q.get("upmbps"):
        p["up"] = f"{q['upmbps']} Mbps"
    if q.get("downmbps"):
        p["down"] = f"{q['downmbps']} Mbps"
    if q.get("sni"):
        p["sni"] = q["sni"]
    if q.get("insecure") in ("1", "true"):
        p["skip-cert-verify"] = True
    return p


def conv_hysteria2(link):
    _, body, name = split_link(link)
    password, host, port, q = parse_userinfo_hostport(body)
    p = {
        "name": name,
        "type": "hysteria2",
        "server": host,
        "port": port,
        "password": password,
    }
    if q.get("sni"):
        p["sni"] = q["sni"]
    if q.get("alpn"):
        p["alpn"] = [x.strip() for x in q["alpn"].split(",") if x.strip()]
    if q.get("insecure") in ("1", "true"):
        p["skip-cert-verify"] = True
    if q.get("upmbps"):
        p["up"] = f"{q['upmbps']} Mbps"
    if q.get("downmbps"):
        p["down"] = f"{q['downmbps']} Mbps"
    return p


def conv_tuic(link):
    _, body, name = split_link(link)
    userinfo, host, port, q = parse_userinfo_hostport(body)
    if ":" in userinfo:
        uuid, password = userinfo.split(":", 1)
    else:
        uuid, password = userinfo, ""
    p = {
        "name": name,
        "type": "tuic",
        "server": host,
        "port": port,
        "uuid": uuid,
        "password": password,
    }
    if q.get("alpn"):
        p["alpn"] = [x.strip() for x in q["alpn"].split(",") if x.strip()]
    if q.get("sni"):
        p["sni"] = q["sni"]
    if q.get("congestion_control"):
        p["congestion-controller"] = q["congestion_control"]
    if q.get("udp_relay_mode"):
        p["udp-relay-mode"] = q["udp_relay_mode"]
    if q.get("allow_insecure") in ("1", "true"):
        p["skip-cert-verify"] = True
    if q.get("reduce_rtt") in ("1", "true"):
        p["reduce-rtt"] = True
    return p


def conv_anytls(link):
    _, body, name = split_link(link)
    uuid, host, port, q = parse_userinfo_hostport(body)
    p = {
        "name": name,
        "type": "anytls",
        "server": host,
        "port": port,
        "password": uuid,
    }
    if q.get("sni"):
        p["sni"] = q["sni"]
    if q.get("insecure") in ("1", "true"):
        p["skip-cert-verify"] = True
    if q.get("udp") in ("1", "true"):
        p["udp"] = True
    return p


CONVERTERS = {
    "vmess": conv_vmess,
    "vless": conv_vless,
    "trojan": conv_trojan,
    "ss": conv_ss,
    "hysteria": conv_hysteria,
    "hysteria2": conv_hysteria2,
    "tuic": conv_tuic,
    "anytls": conv_anytls,
    # ssr: not supported by Mihomo — dropped
}


def fetch_source(url):
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def convert(blob):
    text = b64d(blob.decode("utf-8", "ignore"))
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    proxies, seen_name = [], set()
    skipped, errors = [], []
    for link in lines:
        scheme = link.split("://", 1)[0].lower()
        fn = CONVERTERS.get(scheme)
        if fn is None:
            skipped.append((scheme, link[:80]))
            continue
        try:
            p = fn(link)
        except Exception as e:
            errors.append((scheme, str(e), link[:80]))
            continue
        if not p.get("name"):
            p["name"] = f"US-{scheme}-{p['server']}:{p['port']}"
        # No endpoint dedup on purpose: the source repeats the same server
        # under many names (729 lines -> 228 unique endpoints) and the phone
        # lists all of them; keeping every line preserves the phone's list
        # and names 1:1. Only names are forced unique.
        base = p["name"]
        n = 2
        while p["name"] in seen_name:
            p["name"] = f"{base} ({n})"
            n += 1
        seen_name.add(p["name"])
        proxies.append(p)
    return proxies, len(lines), skipped, errors


def main():
    import os

    here = os.path.dirname(os.path.abspath(__file__))
    out_path = os.path.join(here, "..", "radar-us.yaml")
    blob = fetch_source(SOURCE_URL)
    proxies, total, skipped, errors = convert(blob)
    with open(out_path, "w", encoding="utf-8") as f:
        yaml.dump({"proxies": proxies}, f, allow_unicode=True, sort_keys=False)
    from collections import Counter

    print(f"source lines: {total}")
    print(f"converted: {len(proxies)}")
    print(f"by type: {dict(Counter(p['type'] for p in proxies))}")
    print(f"skipped (unsupported): {Counter(s[0] for s in skipped)}")
    print(f"errors: {len(errors)}")
    for e in errors[:5]:
        print("  error:", e)
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
