#!/usr/bin/env python3
"""从 VLESS 直链 / 订阅 URL（家宽节点）构建本地 xray 配置。

输入（env）：
  PROXY_SOURCES  逗号分隔的来源，可为 vless:// 直链或 http(s) 订阅（base64 或明文）
  PROXY_PICK     节点名正则（如 'PL|Poland|波兰'、'DE|Germany|德国'）；不匹配则取第一个
  PROXY_INDEX    可选的零基节点索引；越界时报错，不回退第一个
  PROXY_PORT     本地 http 入站端口（socks5 = PROXY_PORT+1），默认 17890
  PROXY_OUT      配置输出路径，默认 /tmp/home-proxy.json
输出：
  打印选中的节点名/出口信息；配置含 http:PORT 与 socks5:PORT+1 两个本地入站。
只支持 VLESS + WebSocket + TLS 节点（与 bothoster_proxy.py 同一约定）。
"""
import base64
import json
import os
import re
import sys
import urllib.parse
import urllib.request


def fail(msg):
    print(f"proxy-builder error: {msg}", file=sys.stderr)
    raise SystemExit(1)


def fetch(url):
    if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
        fail("invalid source url")
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=25) as r:
        return r.read(4 * 1024 * 1024).decode("utf-8", "replace").strip()


def entries_from(data):
    """vless:// 直链或订阅（明文/base64）→ [vless://...] 列表"""
    out = []
    if "vless://" in data:
        for line in data.splitlines():
            line = line.strip()
            if line.startswith("vless://"):
                out.append(line)
        if out:
            return out
    if "://" not in data:
        try:
            data = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")
        except Exception:
            fail("unsupported encoding")
    for line in data.splitlines():
        line = line.strip()
        if line.startswith("vless://"):
            out.append(line)
    return out


def parse(entry):
    u = urllib.parse.urlsplit(entry)
    q = urllib.parse.parse_qs(u.query)

    def param(key, default=""):
        return q.get(key, [default])[0]

    if not u.username or not u.hostname or not u.port:
        return None
    if param("type", "tcp") != "ws" or param("security", "none") != "tls":
        return None
    stream = {
        "network": "ws",
        "security": "tls",
        "tlsSettings": {"serverName": param("sni", u.hostname), "fingerprint": param("fp", "chrome")},
        "wsSettings": {"path": param("path", "/")},
    }
    if param("host"):
        stream["wsSettings"]["headers"] = {"Host": param("host")}
    name = urllib.parse.unquote(u.fragment) if u.fragment else f"{u.hostname}:{u.port}"
    return {
        "name": name,
        "host": u.hostname,
        "port": u.port,
        "uuid": urllib.parse.unquote(u.username),
        "stream": stream,
    }


def select_node(nodes, pick='', index=''):
    if not nodes:
        raise ValueError('no nodes')
    if index != '':
        if not index.isdigit() or int(index) >= len(nodes):
            raise ValueError('proxy index unavailable')
        return nodes[int(index)]
    if pick:
        for node in nodes:
            if re.search(pick, node['name'], re.I):
                return node
    return nodes[0]


def main():
    sources = [s.strip() for s in os.environ.get("PROXY_SOURCES", "").split(",") if s.strip()]
    if not sources:
        fail("PROXY_SOURCES 为空")
    pick = os.environ.get("PROXY_PICK", "").strip()
    port = int(os.environ.get("PROXY_PORT", "17890"))
    out = os.environ.get("PROXY_OUT", "/tmp/home-proxy.json")

    nodes = []
    for src in sources:
        if src.startswith("vless://"):
            raw = src
        else:
            try:
                raw = fetch(src)
            except Exception as e:
                print(f"  来源下载失败（跳过）: {type(e).__name__}: {str(e)[:80]}")
                continue
        for e in entries_from(raw):
            n = parse(e)
            if n:
                nodes.append(n)
            else:
                print(f"  跳过不支持的节点: {urllib.parse.unquote(urllib.parse.urlsplit(e).fragment or e[:40])[:60]}")
    if not nodes:
        fail("没有任何可用的 VLESS+WS+TLS 节点")

    print(f"  订阅共 {len(nodes)} 个可用节点:")
    for n in nodes:
        print(f"    - {n['name'][:60]} ({n['host']})")
    try:
        chosen = select_node(nodes, pick, os.environ.get('PROXY_INDEX', '').strip())
    except (ValueError, re.error) as e:
        fail(str(e))

    config = {
        "log": {"loglevel": "warning"},
        "inbounds": [
            {"listen": "127.0.0.1", "port": port, "protocol": "http", "settings": {}},
            {"listen": "127.0.0.1", "port": port + 1, "protocol": "socks",
             "settings": {"auth": "noauth", "udp": False}},
        ],
        "outbounds": [{
            "protocol": "vless",
            "settings": {"vnext": [{"address": chosen["host"], "port": chosen["port"],
                                    "users": [{"id": chosen["uuid"], "encryption": "none"}]}]},
            "streamSettings": chosen["stream"],
        }],
    }
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(config, f)
    print(f"✓ 选中节点: {chosen['name'][:60]} → http:{port} / socks5:{port + 1}（{out}）")


if __name__ == "__main__":
    main()
