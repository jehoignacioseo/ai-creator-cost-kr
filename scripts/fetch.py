#!/usr/bin/env python3
"""일일 수집기 — 환율 + 각 툴 공식 가격 페이지 상태 확인.

- USD/KRW 환율을 무료 오픈 API에서 가져온다(실패 시 어제 값 → meta 폴백).
- data/tools/*.json 의 check 설정(url, keywords)으로 공식 페이지를 확인한다.
- 결과를 data/history/YYYY-MM-DD.json 에 남기고 data/meta.json 의 환율을 갱신한다.

표준 라이브러리만 사용한다. 네트워크가 없어도 죽지 않고 상태를 기록한다.
"""
import datetime as dt
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
TOOLS_DIR = os.path.join(DATA, "tools")
HISTORY_DIR = os.path.join(DATA, "history")
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
KST = dt.timezone(dt.timedelta(hours=9))


def now_kst():
    return dt.datetime.now(KST)


def http_get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()


def html_to_text(raw):
    s = raw.decode("utf-8", "ignore")
    s = re.sub(r"(?is)<script.*?</script>", " ", s)
    s = re.sub(r"(?is)<style.*?</style>", " ", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&#39;", "'")
    return re.sub(r"\s+", " ", s)


MONEY_RE = re.compile(r"(?:\$|₩|USD ?)\s?[0-9][0-9,.]*|[0-9][0-9,]{2,}\s?(?:credits|크레딧)")


def price_signature(text):
    """가격·크레딧 숫자만 모아 서명을 만든다 — 페이지 장식(해시값·광고문구)이 바뀌어도
    가격이 그대로면 '변경 없음'으로 남기기 위해서."""
    tokens = sorted({m.group(0).replace(" ", "") for m in MONEY_RE.finditer(text)})
    sig = hashlib.sha256("|".join(tokens).encode()).hexdigest()[:16]
    return sig, tokens[:400]


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def previous_history(today):
    if not os.path.isdir(HISTORY_DIR):
        return None
    files = sorted(f[:-5] for f in os.listdir(HISTORY_DIR) if f.endswith(".json") and f[:-5] < today)
    return load(os.path.join(HISTORY_DIR, files[-1] + ".json")) if files else None


CURRENCIES = ("USD", "EUR", "JPY", "CNY")


def get_fx(meta, prev):
    """({"usd_krw", "rates", "source", "as_of", "live"}) — USD 1개 기준.

    rates 는 USD 1 = ? 통화 (KRW·EUR·JPY·CNY). 사이트의 통화 선택 버튼이 이 값을 쓴다.
    """
    try:
        status, raw = http_get("https://open.er-api.com/v6/latest/USD", timeout=15)
        j = json.loads(raw.decode("utf-8"))
        rates_all = j["rates"]
        rate = float(rates_all["KRW"])
        if rate <= 0:
            raise ValueError("bad rate")
        rates = {"USD": 1.0}
        for c in CURRENCIES:
            v = rates_all.get(c)
            if v:
                rates[c] = round(float(v), 4)
        return {"usd_krw": round(rate, 4), "rates": rates, "source": "open.er-api.com",
                "as_of": j.get("time_last_update_utc"), "live": True}
    except Exception as e:  # noqa: BLE001 - 네트워크·파싱 어떤 실패도 폴백
        print(f"[warn] 환율 조회 실패: {e}")
    if prev and prev.get("fx", {}).get("usd_krw"):
        pf = prev["fx"]
        return {"usd_krw": pf["usd_krw"], "rates": pf.get("rates") or meta.get("fx", {}).get("rates") or {},
                "source": "어제 스냅샷(폴백)", "as_of": pf.get("fetched_at"), "live": False}
    mf = meta.get("fx", {})
    return {"usd_krw": mf.get("fallback"), "rates": mf.get("rates") or {},
            "source": "meta 고정값(폴백)", "as_of": None, "live": False}


def check_tool(tool):
    cfg = tool.get("check") or {}
    url = cfg.get("url")
    if not url:
        return {"status": "no_check", "url": None, "checked_at": now_kst().isoformat(timespec="seconds")}
    out = {"url": url, "checked_at": now_kst().isoformat(timespec="seconds")}
    try:
        status, raw = http_get(url)
        out["http"] = status
        text = html_to_text(raw)
        raw_text = raw.decode("utf-8", "ignore")
        out["sha256"] = hashlib.sha256(raw).hexdigest()[:16]
        out["bytes"] = len(raw)
        sig, tokens = price_signature(text + " " + raw_text)
        out["price_sig"] = sig
        out["price_tokens"] = tokens
        keywords = cfg.get("keywords") or []
        # 가격 문자열이 스크립트 안(JSON)에 들어 있는 페이지가 있어 원문도 함께 본다
        hits = [k for k in keywords if k in text or k in raw_text]
        out["keywords_expected"] = keywords
        out["keywords_found"] = hits
        if keywords:
            out["status"] = "ok" if len(hits) == len(keywords) else "keyword_missing"
        else:
            out["status"] = "ok"
            out["no_keyword_check"] = True
    except urllib.error.HTTPError as e:
        out["status"] = "http_error"
        out["http"] = e.code
    except Exception as e:  # noqa: BLE001
        out["status"] = "error"
        out["error"] = str(e)[:200]
    return out


def main():
    meta = load(os.path.join(DATA, "meta.json"), {})
    today = now_kst().date().isoformat()
    prev = previous_history(today)
    fx = get_fx(meta, prev)
    rate, src, as_of, fx_ok = fx["usd_krw"], fx["source"], fx["as_of"], fx["live"]

    tool_files = sorted(f for f in os.listdir(TOOLS_DIR) if f.endswith(".json"))
    tools = [load(os.path.join(TOOLS_DIR, f)) for f in tool_files]
    tools = [t for t in tools if t]

    results, changed = {}, []
    print(f"=== 오늘({today}) 수집 시작 · 1 USD = {rate} KRW ({src}) ===")
    for t in tools:
        slug = t["slug"]
        res = check_tool(t)
        if prev and prev.get("tools", {}).get(slug):
            before = prev["tools"][slug]
            if before.get("price_sig") and res.get("price_sig") and before["price_sig"] != res["price_sig"]:
                res["price_changed"] = True
                before_tokens = set(before.get("price_tokens") or [])
                after_tokens = set(res.get("price_tokens") or [])
                res["price_added"] = sorted(after_tokens - before_tokens)[:20]
                res["price_removed"] = sorted(before_tokens - after_tokens)[:20]
                changed.append(slug)
            elif before.get("keywords_found") != res.get("keywords_found"):
                res["keyword_changed"] = True
                changed.append(slug)
        results[slug] = res
        flag = {"ok": "✓", "keyword_missing": "!", "http_error": "×", "error": "×"}.get(res.get("status"), "·")
        print(f"  {flag} {slug:<18} {res.get('status')} http={res.get('http', '-')} "
              f"kw={len(res.get('keywords_found', []))}/{len(res.get('keywords_expected', []))}")

    snapshot = {
        "date": today,
        "generated_at": now_kst().isoformat(timespec="seconds"),
        "fx": {"usd_krw": rate, "rates": fx.get("rates") or {}, "source": src,
               "fetched_at": as_of, "live": fx_ok},
        "changed_tools": sorted(set(changed)),
        "tools": results,
    }
    save(os.path.join(HISTORY_DIR, f"{today}.json"), snapshot)

    meta.setdefault("fx", {})
    meta["fx"]["usd_krw"] = rate
    if fx.get("rates"):
        meta["fx"]["rates"] = fx["rates"]
    meta["fx"]["source"] = src
    meta["fx"]["fetched_at"] = as_of or meta["fx"].get("fetched_at")
    meta["updated_at"] = now_kst().isoformat(timespec="seconds")
    save(os.path.join(DATA, "meta.json"), meta)

    print(f"저장: data/history/{today}.json · 페이지 변경 감지 {len(set(changed))}건 {sorted(set(changed))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
