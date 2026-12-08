#!/usr/bin/env python3
"""FreeMCHost (freeminecrafthost.net) 免费服务器每 3 天续期。

机制（2026-12-08 实测）：
  - 登录 = Nette 表单 + RoyalShield 双重防护：
      rs_n：PoW nonce，SHA-256("{challenge}:{n}") 前导零 >= 14 位
      rs_a：服务器出的英文算术题（"How much is 14 minus eight?"）→ 首次提交后下发
  - 登录后 GET /panel/server/{uuid}/billing：
      续期表单 frm-renewFreeForm → POST /panel/server/{uuid}/billing，
      字段 _do=renewFreeForm-submit + _token_(CSRF)
  - 免费规则：每 3 天续一次；错过有 72h 宽限 + 邮件；"The next renewal opens on …"
    为未来时间时本次跳过
  - 全 HTTP 纯协议，无浏览器
"""
import hashlib
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE = "https://freeminecrafthost.net"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36")
EMAIL = os.environ.get("FMH_EMAIL", "")
PASSWORD = os.environ.get("FMH_PASSWORD", "")

WORD_NUM = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
            "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
            "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
            "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
            "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}


def log(*a):
    print(*a, flush=True)


def zeros(b):
    n = 0
    for x in b:
        if x == 0:
            n += 8
            continue
        n += 8 - x.bit_length()
        break
    return n


def solve_pow(challenge, bits):
    prefix = f"{challenge}:".encode()
    for n in range(0, 1 << 24):
        if zeros(hashlib.sha256(prefix + str(n).encode()).digest()) >= bits:
            return n
    raise RuntimeError("PoW 解不出")


def fingerprint():
    parts = [UA, "en-US", "UTC", "1920x1080", "24", "8", "0"]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def parse_question(label_text):
    t = re.sub(r"<[^>]+>", " ", label_text).lower()
    m = re.search(r"how much is\s+(.+?)\?", t)
    if not m:
        return None
    expr = m.group(1).replace("multiplied by", "times").replace("divided by", "over").strip()

    def tok(x):
        x = x.strip()
        if x.isdigit():
            return int(x)
        parts = re.split(r"[\s-]+", x)
        total = 0
        for p in parts:
            if p in WORD_NUM:
                total += WORD_NUM[p]
        return total if parts and total else None

    pieces = re.split(r"\s*(plus|minus|times|over)\s*", expr)
    vals = [tok(p) for p in pieces[0::2]]
    ops = [p for p in pieces[1::2] if p]
    if any(v is None for v in vals) or (ops and len(vals) != len(ops) + 1):
        return None
    if not ops:
        return vals[0]
    acc = vals[0]
    for op, v in zip(ops, vals[1:]):
        acc = {"plus": acc + v, "minus": acc - v, "times": acc * v,
               "over": acc // v if v else 0}[op]
    return acc


class Sess:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def get(self, path):
        r = urllib.request.Request(BASE + path, headers={"User-Agent": UA})
        with self.op.open(r, timeout=30) as resp:
            return resp.geturl(), resp.read().decode("utf-8", "replace")

    def post(self, path, data):
        r = urllib.request.Request(BASE + path, data=urllib.parse.urlencode(data).encode(),
                                   headers={"User-Agent": UA,
                                            "Content-Type": "application/x-www-form-urlencoded",
                                            "Origin": BASE, "Referer": BASE + "/login"})
        try:
            with self.op.open(r, timeout=30) as resp:
                return resp.status, resp.geturl(), resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.url, e.read().decode("utf-8", "replace")


def login(s):
    _, html = s.get("/login")
    for attempt in range(4):
        c = re.search(r'data-shield="([0-9a-f]+)"', html)
        tok = re.search(r'name="_token_" value="([^"]+)"', html)
        if not (c and tok):
            raise RuntimeError("登录页缺 shield/_token_")
        challenge, csrf = c.group(1), tok.group(1)
        n = solve_pow(challenge, 14)
        status, url, body = s.post("/login", {
            "_token_": csrf, "_do": "signInForm-submit",
            "email": EMAIL, "password": PASSWORD, "remember": "on",
            "rs_n": str(n), "rs_fp": fingerprint(), "rs_a": answer_holder.get("v", ""),
            "send": "Sign in"})
        log(f"登录 POST #{attempt + 1} → {url}")
        if "/login" not in url:
            return body
        q = re.search(r'<label for="frm-signInForm-rs_a">(.*?)</label>', body, re.S)
        if not q:
            alert = re.findall(r'class="alert[^"]*"[^>]*>(.{0,200})', body, re.S)
            raise RuntimeError("登录失败且无新题: " + re.sub(r"<[^>]+>", " ", alert[0]).strip()[:120] if alert else "登录失败")
        ans = parse_question(q.group(1))
        if ans is None:
            raise RuntimeError("算术题解析失败: " + q.group(1)[:80])
        log(f"题: {re.sub(r'<[^>]+>', ' ', q.group(1)).strip()[:50]} → {ans}")
        answer_holder["v"] = str(ans)
        html = body
    raise RuntimeError("4 次尝试仍未登录")


answer_holder = {"v": ""}


def parse_open_date(text):
    """'The next renewal opens on 9 Dec 2026, 05:33.' → epoch 或 None"""
    m = re.search(r"renewal opens on (\d{1,2} [A-Za-z]{3} \d{4}), (\d{2}:\d{2})", text)
    if not m:
        return None
    try:
        dt = datetime.strptime(m.group(1) + " " + m.group(2), "%d %b %Y %H:%M")
        return dt.replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def main():
    if not (EMAIL and PASSWORD):
        log("::error::缺少 FMH_EMAIL/FMH_PASSWORD")
        return 1
    s = Sess()
    login(s)
    log("登录成功")

    _, panel = s.get("/panel/")
    uuids = re.findall(r'href="/panel/server/([0-9a-f-]{36})"', panel)
    if not uuids:
        log("::error::面板没有服务器（可能已被删除）")
        return 1
    uuid = uuids[0]
    log(f"服务器: {uuid[:8]}")

    _, bill = s.get(f"/panel/server/{uuid}/billing")
    opens = parse_open_date(bill)
    now = time.time()
    if opens and opens > now:
        log(f"::notice::续期窗口未开（{datetime.fromtimestamp(opens, timezone.utc):%Y-%m-%d %H:%M}Z 开）—— 本次跳过")
        return 0
    if "frm-renewFreeForm" not in bill:
        log("::notice::页面上没有续期表单（可能已是付费计划）—— 跳过")
        return 0

    tok = re.search(r'name="_token_" value="([^"]+)"', bill)
    if not tok:
        log("::error::billing 页缺 _token_")
        return 1
    status, url, body = s.post(f"/panel/server/{uuid}/billing", {
        "_token_": tok.group(1), "_do": "renewFreeForm-submit"})
    title = re.findall(r"<title>([^<]*)", body)[:1]
    log(f"renew POST → HTTP {status} {url} {title}")
    ok_hint = re.search(r"(renewed|success|thank|直到|until) [^<]{0,60}", body, re.I)
    if status == 200 and "/panel/" in url and "alert danger" not in body:
        m2 = parse_open_date(body)
        log(f"::notice::续期请求已提交 ✓（页面下次窗口提示: {m2 and datetime.fromtimestamp(m2, timezone.utc)}）")
        return 0
    alert = re.findall(r'class="alert[^"]*"[^>]*>(.{0,220})', body, re.S)
    log("::error::续期未确认:", re.sub(r"<[^>]+>", " ", alert[0]).strip()[:180] if alert else title)
    return 1


if __name__ == "__main__":
    sys.exit(main())
