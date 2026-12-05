#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
美国节点库 — 聚合器
从多个公开免费订阅源抓取节点，只保留美国节点，去重后生成 Clash Meta 配置。
由 GitHub Actions 每天 08:00 / 18:00 (HKT) 自动运行，也可本地手动运行：
    python3 scripts/aggregate.py
只依赖标准库 + pyyaml。
"""

import datetime
import json
import re
import socket
import sys
import time
import urllib.request
import urllib.error

import yaml

# ---------------------------------------------------------------- 来源
# 全部是此前已验证可用的公开免费订阅。失效/超时的源会被跳过，不影响其他源。
SOURCES = [
    ("crazygeeky-us",    "https://crazygeeky.com/sub/us.yaml"),
    ("crazygeeky-all",   "https://crazygeeky.com/sub/all.yaml"),
    ("telegavpn",        "https://cdn.jsdelivr.net/gh/TelegaVPN/free-vpn-keys@main/sub/clash/all.yaml"),
    ("zhuhaiuk",         "https://raw.githubusercontent.com/zhuhaiuk/free-nodes/main/clash_config.yaml"),
    ("barabama",         "https://raw.githubusercontent.com/Barabama/FreeNodes/main/nodes/clashmeta.yaml"),
    ("automerge",        "https://raw.githubusercontent.com/chengaopan/AutoMergePublicNodes/main/list.meta.yml"),
    ("ss-aggregator",    "https://raw.githubusercontent.com/mahdibland/ShadowsocksAggregator/master/Eternity.yml"),
    ("ssaggregator",     "https://raw.githubusercontent.com/mahdibland/SSAggregator/master/sub/sub_merge_yaml.yml"),
    ("ssrsub",           "https://raw.githubusercontent.com/ssrsub/ssr/master/clash.yaml"),
    ("anaer-sub",        "https://raw.githubusercontent.com/anaer/Sub/main/clash.yaml"),
    ("v2ray-aggregator", "https://raw.githubusercontent.com/mahdibland/V2RayAggregator/master/Eternity.yml"),
    ("ember-aggregator", "https://raw.githubusercontent.com/ember-01/Clash-Aggregator/main/clash.yaml"),
    ("ripaojiedian",     "https://raw.githubusercontent.com/ripaojiedian/freenode/main/clash"),
    ("ermaozi",          "https://raw.githubusercontent.com/ermaozi/get_subscribe/main/subscribe/reachable/clash.yml"),
    ("clashfree",        "https://clashfree.cc/sub/clash.yaml"),
    ("nodesradar",       "https://radarhub.top/clash.yaml"),
    ("vxiaov",           "https://raw.githubusercontent.com/vxiaov/free_proxies/main/clash/clash.provider.yaml"),
    ("nomorewalls",      "https://raw.githubusercontent.com/peasoft/NoMoreWalls/master/list.meta.yml"),
    ("clashnodefree",    "https://clashnodefree.com/sub/clash.yml"),
    ("atomic",           "https://clash.theconsole.top/atomic/sub/clash"),
    ("greenhub",         "https://clash.theconsole.top/greenhub/sub/clash"),
]

# freestash 是按天生成的文件，URL 带当天日期
today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
SOURCES.append(
    ("freestash-%s" % today.strftime("%Y%m%d"),
     "https://node.freestash.org/uploads/%s/%s/0-%s.yaml"
     % (today.strftime("%Y"), today.strftime("%m"), today.strftime("%Y%m%d")))
)

MAX_PROXIES = 300          # 上限，保持文件和测速分组可用
MAX_PER_SOURCE = 60      # 每个源最多取 60 个，避免大池子独占名额、后面的源一个都进不来
TIMEOUT = 20               # 每个源最多等 20 秒

# ---------------------------------------------------------------- 美国判定
# 名字里带这些就认作美国节点
US_SUBSTRINGS = [
    "🇺🇸", "美国", "美利坚", "美西", "美东", "U.S.",
]

US_REGEXES = [
    r"(?<![A-Za-z])US(?![A-Za-z])",
    r"(?<![A-Za-z])USA(?![A-Za-z])",
    r"(?<![A-Za-z])Americ(a|an)(?![A-Za-z])",
    r"(?<![A-Za-z])United States(?![A-Za-z])",
]

# 美国城市 / 州名（节点名里常见写法）
US_PLACES = [
    "Los Angeles", "洛杉矶", "New York", "纽约", "San Jose", "Seattle", "西雅图",
    "Chicago", "芝加哥", "Dallas", "达拉斯", "Virginia", "弗吉尼亚",
    "Silicon Valley", "硅谷", "Oregon", "俄勒冈", "Phoenix", "凤凰城",
    "Miami", "迈阿密", "Atlanta", "亚特兰大", "Denver", "丹佛",
    "Houston", "休斯顿", "Las Vegas", "拉斯维加斯", "Portland", "波特兰",
    "Boston", "波士顿", "San Francisco", "旧金山", "California", "加州",
    "Texas", "德州", "Florida", "佛州", "Washington", "华盛顿",
    "Arizona", "亚利桑那", "Nevada", "内华达", "Ohio", "俄亥俄",
    "Michigan", "密歇根", "New Jersey", "新泽西", "Georgia", "佐治亚",
    "Illinois", "伊利诺伊", "Pennsylvania", "宾州", "Colorado", "科罗拉多",
    "Utah", "犹他", "Missouri", "密苏里", "Indiana", "印第安纳",
    "Tennessee", "田纳西", "Kentucky", "肯塔基", "North Carolina", "北卡",
    "South Carolina", "南卡", "Maryland", "马里兰", "Minnesota", "明尼苏达",
    "Wisconsin", "威斯康星", "Kansas", "堪萨斯", "Oklahoma", "俄克拉荷马",
    "Iowa", "爱荷华",
]

_COMPILED = [re.compile(p, re.IGNORECASE) for p in US_REGEXES]
_PLACES_LOWER = [p.lower() for p in US_PLACES]


def is_us(name):
    if not name:
        return False
    for s in US_SUBSTRINGS:
        if s in name:
            return True
    for rx in _COMPILED:
        if rx.search(name):
            return True
    low = name.lower()
    for p in _PLACES_LOWER:
        if p in low:
            return True
    return False


# ---------------------------------------------------------------- 抓取与清洗
def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "clash-meta"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def extract_proxies(text):
    """从一份 Clash 配置文本里取出 proxies 列表。"""
    try:
        doc = yaml.safe_load(text)
    except Exception:
        return []
    if isinstance(doc, dict) and isinstance(doc.get("proxies"), list):
        return doc["proxies"]
    if isinstance(doc, list):
        return doc
    return []


AD_RE = re.compile(r"\(购买账号:[^)]*\)")


# ---------------------------------------------------------------- IP 归属地核验
# 节点名字不可信：免费源常把非美国节点也标成“美国”（米贝源 26 个里只有 4 个
# 真在美国）。所以按服务器真实 IP 查归属地，只有 countryCode == US 的才保留，
# 查不到归属地的也不要。
GEO_API = "http://ip-api.com/batch"  # 免费版：每批最多 100 个，每分钟最多 45 次请求
GEO_BATCH = 100
GEO_SLEEP = 1.5  # 每次批量查询后停一下，别撞上限


def resolve_ip(server):
    try:
        socket.inet_aton(server)
        return server
    except Exception:
        pass
    try:
        return socket.getaddrinfo(server, None)[0][4][0]
    except Exception:
        return None


def geo_check_countries(ips):
    """批量查一批 IP 的归属地国家代码。返回 {ip: countryCode}，查不到的为 None。
    归属地服务整体不可用时返回 None（调用方据此决定不写文件）。"""
    out = {}
    ok_any = False
    for i in range(0, len(ips), GEO_BATCH):
        batch = ips[i:i + GEO_BATCH]
        try:
            req = urllib.request.Request(
                GEO_API, data=json.dumps(batch).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                res = json.load(resp)
            for r in res:
                if r.get("status") == "success" and r.get("countryCode"):
                    out[r["query"]] = r["countryCode"]
                    ok_any = True
                else:
                    out[r.get("query")] = None
        except Exception as e:
            print("归属地查询失败：%s" % e, file=sys.stderr)
            for ip in batch:
                out.setdefault(ip, None)
        time.sleep(GEO_SLEEP)
    return out if ok_any else None


def clean_name(name):
    name = AD_RE.sub("", str(name))
    name = re.sub(r"\s+", " ", name).strip()
    return name or "未命名节点"


def aggregate():
    merged = []
    seen_keys = set()
    seen_names = set()
    stats = {}
    for label, url in SOURCES:
        try:
            text = fetch(url)
        except Exception as e:
            print("跳过 %s：%s" % (label, e), file=sys.stderr)
            stats[label] = {"fetched": 0, "us": 0, "error": str(e)[:100]}
            continue
        proxies = extract_proxies(text)
        us_count = 0
        src_count = 0
        for p in proxies:
            if not isinstance(p, dict):
                continue
            name = str(p.get("name", ""))
            if not is_us(name):
                continue
            if str(p.get("type", "")).lower() in ("ssr", "http", "socks5"):
                continue  # ssr：Clash Meta 不支持；http/socks5：明文代理，不加密，只留加密协议
            if src_count >= MAX_PER_SOURCE:
                continue
            server = str(p.get("server", "")).strip().lower()
            try:
                port = int(p.get("port", 0))
            except (TypeError, ValueError):
                continue
            if not server or not port:
                continue
            key = (str(p.get("type", "")).lower(), server, port)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            new_name = clean_name(name)
            base = new_name
            n = 2
            while new_name in seen_names:
                new_name = "%s (%d)" % (base, n)
                n += 1
            seen_names.add(new_name)
            p = dict(p)
            p["name"] = new_name
            merged.append(p)
            us_count += 1
            src_count += 1
        stats[label] = {"fetched": len(proxies), "us": us_count}
        print("%-18s 抓到 %d 个节点，新增美国 %d 个" % (label, len(proxies), us_count))
    # 名字筛完再按真实 IP 核验归属地，只留真在美国的
    ip_of = {}
    for p in merged:
        ip_of[id(p)] = resolve_ip(str(p.get("server", "")))
    ips = sorted({ip for ip in ip_of.values() if ip})
    geo = geo_check_countries(ips)
    if geo is None:
        print("归属地服务不可用，本次不写文件", file=sys.stderr)
        return None, stats
    kept = []
    dropped = 0
    for p in merged:
        if geo.get(ip_of[id(p)]) == "US":
            kept.append(p)
        else:
            dropped += 1
    print("归属地核验：保留 %d 个真美国节点，剔除 %d 个" % (len(kept), dropped))
    return kept[:MAX_PROXIES], stats


# ---------------------------------------------------------------- 输出
def build_config(proxies, updated_hkt):
    names = [p["name"] for p in proxies]
    return {
        "port": 7890,
        "socks-port": 7891,
        "allow-lan": True,
        "mode": "rule",
        "log-level": "info",
        "external-controller": "127.0.0.1:9090",
        "proxies": proxies,
        "proxy-groups": [
            {
                "name": "🇺🇸 美国节点",
                "type": "select",
                "proxies": names,
            },
            {
                "name": "♻️ 美国自动选择",
                "type": "url-test",
                "url": "http://www.gstatic.com/generate_204",
                "interval": 300,
                "tolerance": 50,
                "proxies": names,
            },
        ],
        "rules": [
            "GEOIP,CN,DIRECT",
            "MATCH,♻️ 美国自动选择",
        ],
    }


def main():
    proxies, stats = aggregate()
    if proxies is None:
        sys.exit(1)
    now_hkt = datetime.datetime.now(
        datetime.timezone(datetime.timedelta(hours=8))
    ).strftime("%Y-%m-%d %H:%M")
    header = (
        "# 美国节点库 — 只含美国节点，由公开免费订阅聚合\n"
        "# 已按服务器真实 IP 核验归属地（名字标美国的不算数）\n"
        "# 更新时间（北京时间）：%s\n"
        "# 每天 08:00 / 18:00 自动更新\n"
        "# 来源：%s\n"
        "# 注意：免费共享节点只适合看视频、刷 X / YouTube / Instagram，别用来登银行、邮箱等敏感账号\n"
        % (now_hkt, ", ".join(s for s in stats))
    )
    config = build_config(proxies, now_hkt)
    with open("us.yaml", "w", encoding="utf-8") as f:
        f.write(header)
        yaml.safe_dump(config, f, allow_unicode=True, sort_keys=False)
    with open("us-proxies.yaml", "w", encoding="utf-8") as f:
        f.write(header)
        yaml.safe_dump({"proxies": proxies}, f, allow_unicode=True, sort_keys=False)
    print("完成：共 %d 个美国节点，已写入 us.yaml / us-proxies.yaml" % len(proxies))
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
