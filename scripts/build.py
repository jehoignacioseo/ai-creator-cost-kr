#!/usr/bin/env python3
"""정적 사이트 생성기 — data/ 를 읽어 dist/ 에 HTML 을 만든다.

계산 규칙
  · 원화 환산: USD 가격 × 환율(meta.json) × (1 + 부가세율)
  · 크레딧 단가: 플랜 가격 ÷ 월 크레딧
  · 단위 원가: 크레딧 단가 × 단위당 크레딧
  · 공식 초당 단가(초당 달러)를 공개한 툴은 그 값을 그대로 환산
  · 실측 원화만 있는 툴은 실측값을 그대로 사용(추정 금지)
  · 표의 대표값은 '월 결제'와 '연 결제' 중 싼 쪽 — 어느 쪽인지 함께 표시
"""
import datetime as dt
import json
import os
import shutil
import sys

from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
TOOLS_DIR = os.path.join(DATA, "tools")
HISTORY_DIR = os.path.join(DATA, "history")
TEMPLATES = os.path.join(ROOT, "templates")
STATIC = os.path.join(ROOT, "static")
DIST = os.path.join(ROOT, "dist")
KST = dt.timezone(dt.timedelta(hours=9))


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def latest_history():
    if not os.path.isdir(HISTORY_DIR):
        return None
    files = sorted(f for f in os.listdir(HISTORY_DIR) if f.endswith(".json"))
    return load(os.path.join(HISTORY_DIR, files[-1])) if files else None


def won(v, decimals=None):
    """원화 표기. 100원 이상은 반올림 정수, 그 아래는 소수 1자리."""
    if v is None:
        return "—"
    if decimals is None:
        decimals = 0 if abs(v) >= 100 else 1
    return f"{v:,.{decimals}f}"


def usd(v):
    if v is None:
        return "—"
    return f"${v:,.2f}" if v != int(v) else f"${int(v):,}"


def basis_price(plan, fx, vat, basis, krw_gross=True):
    """플랜의 기준 가격(원). basis: 'month' | 'annual'.

    krw_gross=False 면 원화 표시가가 부가세 별도라고 보고 10%를 더한다.
    (원화로 최종 결제되는 국내 서비스는 표시가가 곧 승인 금액이라 그대로 쓴다.)
    """
    k = 1.0 if krw_gross else (1 + vat)
    if plan.get("krw_month") is not None:
        return plan["krw_month"] * k
    if basis == "annual":
        if plan.get("usd_month_annual") is not None:
            return plan["usd_month_annual"] * fx * (1 + vat)
        if plan.get("usd_year_total") and plan.get("usd_month") is not None:
            return plan["usd_year_total"] / 12 * fx * (1 + vat)
    if plan.get("usd_month") is not None:
        return plan["usd_month"] * fx * (1 + vat)
    return None


def unit_cost(plan, metric, fx, vat, basis, krw_gross=True):
    """단위당 원가(원). 계산 불가면 None."""
    m = metric

    # 1) 공식 초당 달러 표기
    if m.get("published_key"):
        table = plan.get("published_usd_per_second_year" if basis == "annual" else "published_usd_per_second")
        per = (table or {}).get(m["published_key"])
        if per is None:
            per = (plan.get("published_usd_per_second") or {}).get(m["published_key"])
        return per * fx * (1 + vat) if per is not None else None

    # 2) 실측 원화(특정 플랜에서만 측정된 값)
    if m.get("krw_measured"):
        km = m["krw_measured"]
        if km.get("plan") and km["plan"] != plan.get("name"):
            return None
        return (km["low"] + km["high"]) / 2 / m.get("unit_divisor", 1)

    price = basis_price(plan, fx, vat, basis, krw_gross)

    # 3) 곡당 마스터 한도
    if m.get("masters_per_month_key"):
        n = plan.get(m["masters_per_month_key"])
        return price / n if (n and price) else None

    # 4) 무제한(구독료 고정 → 곡당 원가 미정)
    if m.get("unlimited"):
        return None

    # 5) 크레딧 기반 (1회성 충전 팩 포함)
    if not m.get("credits_per_unit"):
        return None
    if plan.get("credits_total") and plan.get("krw_total"):
        k = 1.0 if krw_gross else (1 + vat)
        per_credit = plan["krw_total"] * k / plan["credits_total"]
        return per_credit * m["credits_per_unit"]
    if price and plan.get("credits_month"):
        return price / plan["credits_month"] * m["credits_per_unit"]
    return None


def build_tool(tool, fx, vat):
    krw_gross = bool(tool.get("krw_vat_included"))
    plans = []
    for p in tool.get("plans", []):
        row = dict(p)
        row["month_krw"] = basis_price(p, fx, vat, "month", krw_gross)
        row["month_krw_ex"] = (row["month_krw"] / (1 + vat)) if row["month_krw"] else None
        annual = basis_price(p, fx, vat, "annual", krw_gross) if p.get("usd_month_annual") is not None or p.get("usd_year_total") else None
        row["month_annual_krw"] = annual
        row["krw_per_credit"] = (row["month_krw"] / p["credits_month"]) if (row["month_krw"] and p.get("credits_month")) else None
        if row["krw_per_credit"] is None and p.get("krw_total") and p.get("credits_total"):
            row["krw_per_credit"] = p["krw_total"] * (1.0 if krw_gross else (1 + vat)) / p["credits_total"]
        if p.get("first_month_usd") is not None:
            row["first_month_krw"] = p["first_month_usd"] * fx * (1 + vat)
        if p.get("krw_first_month") is not None:
            row["first_month_krw"] = p["krw_first_month"]
        # 대표 단가(월/연 중 싼 쪽)
        row["best_price_krw"] = min([v for v in (row["month_krw"], annual) if v]) if (row["month_krw"] or annual) else None
        row["best_basis"] = "연" if (annual and row["month_krw"] and annual < row["month_krw"]) else ("월" if row["month_krw"] else ("충전" if p.get("krw_total") else "-"))
        plans.append(row)

    metrics = []
    for m in tool.get("metrics", []):
        cells = []
        for p in plans:
            per_basis = {}
            for b in ("month", "annual"):
                c = unit_cost(p, m, fx, vat, b, krw_gross)
                if c is not None:
                    per_basis[b] = c
            if per_basis:
                best_b = min(per_basis, key=per_basis.get)
                if p.get("one_off"):
                    best_b = "month"
                cells.append({"plan": p["name"], "best": per_basis[best_b],
                              "basis": ("팩" if p.get("one_off") else {"month": "월", "annual": "연"}[best_b]),
                              "month": per_basis.get("month"), "annual": per_basis.get("annual")})
            else:
                cells.append({"plan": p["name"], "best": None, "basis": None, "month": None, "annual": None})
        finite = [c["best"] for c in cells if c["best"]]
        metrics.append({**m, "cells": cells,
                        "min": min(finite) if finite else None,
                        "max": max(finite) if finite else None})

    primary = None
    if tool.get("category") == "music":
        primary = next((m for m in metrics if m.get("unit") == "곡"), metrics[0] if metrics else None)
    if primary is None and metrics:
        primary = metrics[0]

    cheapest = None
    if primary:
        for c in primary["cells"]:
            plan = next((p for p in plans if p["name"] == c["plan"]), {})
            if plan.get("one_off"):
                continue  # 순위는 정기 구독 기준(충전 팩은 툴 페이지에서만)
            if c["best"] and (cheapest is None or c["best"] < cheapest["cost"]):
                cheapest = {"cost": c["best"], "plan": c["plan"], "basis": c["basis"],
                            "label": primary["label"], "unit": primary.get("unit", "초")}

    uses_credits = any(m.get("credits_per_unit") for m in metrics)

    # 입문 플랜(가장 작은 유료 플랜) 단가 — 최저가가 최상위 플랜에 몰리는 걸 보정해 보여준다
    entry = None
    if primary:
        for c in primary["cells"]:
            plan = next((p for p in plans if p["name"] == c["plan"]), {})
            if plan.get("one_off") or not c["best"] or (plan.get("usd_month") == 0):
                continue
            entry = {"cost": c["best"], "plan": c["plan"], "basis": c["basis"],
                     "label": primary["label"], "unit": primary.get("unit", "초")}
            if c["best"]:
                break

    return {**tool, "plans_computed": plans, "metrics_computed": metrics, "uses_credits": uses_credits,
            "entry": entry,
            "primary": primary, "cheapest": cheapest}


def main():
    meta = load(os.path.join(DATA, "meta.json"), {})
    fx = float(meta.get("fx", {}).get("usd_krw") or 1325.31)
    vat = float(meta.get("vat_rate", 0.1))
    today = dt.datetime.now(KST).date().isoformat()
    hist = latest_history()

    tool_files = sorted(f for f in os.listdir(TOOLS_DIR) if f.endswith(".json"))
    tools = [build_tool(t, fx, vat) for t in (load(os.path.join(TOOLS_DIR, f)) for f in tool_files) if t]

    def by_cost(ts):
        return sorted(ts, key=lambda t: (t["cheapest"]["cost"] if t.get("cheapest") else 9e9))

    per_second = by_cost([t for t in tools if t.get("primary") and t["primary"].get("unit") == "초"])
    per_song = by_cost([t for t in tools if t.get("category") == "music"])
    audio = by_cost([t for t in tools if t.get("primary") and t["primary"].get("unit") != "초" and t.get("category") != "music"])

    promos = []
    for t in tools:
        for p in t.get("promos", []):
            if p.get("status") in ("live", "stated"):
                promos.append({"tool": t["name"], "slug": t["slug"], **p})
    promos.sort(key=lambda p: (p["status"] != "live", p["tool"]))

    ctx = {
        "meta": meta, "today": today, "fx": fx, "vat": vat,
        "vat_pct": int(round(vat * 100)),
        "tools": tools, "per_second": per_second, "per_song": per_song, "audio": audio,
        "video": per_second + audio, "music": per_song,
        "promos": promos, "hist": hist,
        "updated": meta.get("updated_at", today), "year": today[:4],
    }

    env = Environment(loader=FileSystemLoader(TEMPLATES),
                      autoescape=select_autoescape(["html"]),
                      trim_blocks=True, lstrip_blocks=True)
    env.filters["won"] = won
    env.filters["usd"] = usd
    env.globals["won"] = won
    env.globals["usd"] = usd

    if os.path.isdir(DIST):
        shutil.rmtree(DIST)
    os.makedirs(os.path.join(DIST, "assets"), exist_ok=True)
    shutil.copy(os.path.join(STATIC, "style.css"), os.path.join(DIST, "assets", "style.css"))

    def render(tpl, out, **kw):
        path = os.path.join(DIST, out)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(env.get_template(tpl).render(**ctx, **kw))
        return path

    render("index.html", "index.html")
    for t in tools:
        render("tool.html", os.path.join("tools", t["slug"], "index.html"), tool=t)
    render("refunds.html", os.path.join("refunds", "index.html"))
    render("about.html", os.path.join("about", "index.html"))

    base = meta.get("site_url", "").rstrip("/")
    urls = ["", "refunds/", "about/"] + [f"tools/{t['slug']}/" for t in tools]
    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc in urls:
        sm.append(f"  <url><loc>{base}/{loc}</loc><lastmod>{today}</lastmod></url>")
    sm.append("</urlset>")
    with open(os.path.join(DIST, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write("\n".join(sm) + "\n")
    with open(os.path.join(DIST, "robots.txt"), "w", encoding="utf-8") as f:
        f.write(f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n")
    with open(os.path.join(DIST, "assets", "app.js"), "w", encoding="utf-8") as f:
        f.write(APP_JS)

    print(f"빌드 완료 · 툴 {len(tools)}개 · 환율 {fx} · 부가세 {ctx['vat_pct']}%")
    print(f"출력: {DIST}")
    for t in per_second + per_song + audio:
        c = t.get("cheapest")
        if c:
            print(f"  {t['name']:<24} {c['label']:<30} {won(c['cost'])}원 ({c['plan']}·{c['basis']})")
    return 0


APP_JS = """// 표 정렬: <table data-sortable> 의 th 를 누르면 숫자/문자 정렬
document.addEventListener('click', function (e) {
  var th = e.target.closest('table[data-sortable] th');
  if (!th) return;
  var table = th.closest('table');
  var idx = Array.prototype.indexOf.call(th.parentNode.children, th);
  var tbody = table.tBodies[0];
  var rows = Array.prototype.slice.call(tbody.rows);
  var asc = th.dataset.dir !== 'asc';
  Array.prototype.forEach.call(th.parentNode.children, function (h) { delete h.dataset.dir; });
  th.dataset.dir = asc ? 'asc' : 'desc';
  rows.sort(function (a, b) {
    var ca = a.cells[idx], cb = b.cells[idx];
    var va = ca ? ca.dataset.v : '', vb = cb ? cb.dataset.v : '';
    var na = parseFloat(va), nb = parseFloat(vb);
    var numeric = !isNaN(na) && !isNaN(nb);
    if (numeric) return asc ? na - nb : nb - na;
    va = ca ? ca.textContent.trim() : '';
    vb = cb ? cb.textContent.trim() : '';
    return asc ? va.localeCompare(vb, 'ko') : vb.localeCompare(va, 'ko');
  });
  rows.forEach(function (r) { tbody.appendChild(r); });
});
"""


if __name__ == "__main__":
    sys.exit(main())
