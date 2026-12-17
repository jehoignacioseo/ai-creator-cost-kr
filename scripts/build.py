#!/usr/bin/env python3
"""정적 사이트 생성기 — data/ 를 읽어 dist/ 에 HTML 을 만든다. (한국어 + /en/)

계산 규칙
  · 원화 환산: USD 가격 × 환율(meta.json) × (1 + 부가세율)
  · 크레딧 단가: 플랜 가격 ÷ 월 크레딧
  · 단위 원가: 크레딧 단가 × 단위당 크레딧
  · 공식 초당 단가(초당 달러)를 공개한 툴은 그 값을 그대로 환산
  · 실측 원화만 있는 툴은 실측값을 그대로 사용(추정 금지)
  · 표의 대표값은 '월 결제'와 '연 결제' 중 싼 쪽 — 어느 쪽인지 함께 표시
  · 모든 금액은 KRW(부가세 포함)로 계산해 두고, 화면에서 통화 버튼으로
    USD·EUR·JPY·CNY 로 바꾼다(다른 통화는 부가세 제외 = 각 사 달러 표시가 기준).
"""
import datetime as dt
import hashlib
import json
import os
import shutil
import sys

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
TOOLS_DIR = os.path.join(DATA, "tools")
HISTORY_DIR = os.path.join(DATA, "history")
I18N_DIR = os.path.join(DATA, "i18n")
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


def money(v, decimals=None):
    """통화 전환이 가능한 금액 — <span class="money" data-krw="...">1,234원</span>.

    JS 가 페이지의 모든 .money 를 읽어 선택한 통화로 다시 그린다.
    JS 가 없으면 원화 그대로 보인다.
    """
    if v is None:
        return Markup("—")
    txt = won(v, decimals)
    return Markup(f'<span class="money" data-krw="{v}">{txt}원</span>')


def fx_money(v, ccy, fx, rates, vat, decimals=None):
    """서버에서 다른 통화로 미리 그린 금액(JS 없이도 그 통화로 보이게). data-krw 는 그대로 둔다."""
    if v is None:
        return Markup("—")
    if ccy == "KRW":
        return Markup(f'<span class="money" data-krw="{v}">{won(v, decimals)}원</span>')
    net = v / (1 + vat)
    val = (net / fx) * (rates.get(ccy) or 1)
    d = 0 if abs(val) >= 100 else (2 if abs(val) >= 1 else 3)
    sym = {"USD": "$", "EUR": "\u20ac", "JPY": "\u00a5", "CNY": "CN\u00a5"}[ccy]
    sign = "-" if val < 0 else ""
    return Markup(f'<span class="money" data-krw="{v}">{sign}{sym}{abs(val):,.{d}f}</span>')


def is_past(iso):
    """ISO 시각이 이미 지났는지 — 특가 자동 종료 표시에 쓴다."""
    if not iso:
        return False
    try:
        d = dt.datetime.fromisoformat(str(iso))
    except ValueError:
        return False
    if d.tzinfo is None:
        d = d.replace(tzinfo=KST)
    return d < dt.datetime.now(KST)


def promo_value(spec, fx, vat):
    """특가·정가 spec → (low, high) 원화(부가세 포함) 또는 None.

    spec 형식은 data/tools/*.json 의 promos[].price / .regular 참고.
    달러로 적힌 값은 여기서 환율·부가세를 곱하므로, 환율이 바뀌면 특가 표도 따라 바뀐다.
    """
    if not spec:
        return None
    if "krw" in spec:
        a = b = float(spec["krw"])
    elif "krw_range" in spec:
        a, b = (float(x) for x in spec["krw_range"])
    elif "usd" in spec:
        a = b = float(spec["usd"]) * fx * (1 + vat)
    elif "usd_range" in spec:
        a, b = (float(x) * fx * (1 + vat) for x in spec["usd_range"])
    else:
        return None
    f = float(spec.get("factor") or 1.0)
    a, b = a * f, b * f
    if spec.get("pack_credits") and spec.get("unit_credits"):
        k = float(spec["unit_credits"]) / float(spec["pack_credits"])
        a, b = a * k, b * k
    if spec.get("pack_units"):
        n = float(spec["pack_units"]) or 1.0
        a, b = a / n, b / n
    return (round(a, 4), round(b, 4))


def cell_money(vals, ccy, fx, rates, vat):
    """(low, high) → 통화 전환 span. 범위면 두 값을 함께 그린다."""
    if not vals:
        return Markup("—")
    lo, hi = vals
    if abs(hi - lo) < 0.01:
        return fx_money(lo, ccy, fx, rates, vat)
    return Markup(f"{fx_money(lo, ccy, fx, rates, vat)}~{fx_money(hi, ccy, fx, rates, vat)}")


PROMO_UNIT_EN = {"초": "sec", "곡": "song", "월": "month", "1,000자": "1,000 chars"}


def build_credit_sale(tool):
    """크레딧 팩 비교 — 팩마다 초당 단가(고급 유지·해지 후)·총 생성 시간·하루 소진 페이스를 계산한다.

    data/tools/*.json 의 credit_sale 블록이 있는 툴만 대상. 금액은 모두 원화(부가세 포함)이고,
    원/초 값은 템플릿에서 통화 전환 span 으로 그린다.
    """
    cs = tool.get("credit_sale")
    if not cs:
        return None
    rs = float(cs.get("rate_sub") or 29)
    rt = float(cs.get("rate_std") or 37)
    groups, weekly, by_key = [], [], {}
    for g in cs.get("groups", []):
        items = []
        for it in g.get("items", []):
            credits, krw = float(it["credits"]), float(it["krw"])
            days = float(it.get("days") or 90)
            per = krw / credits
            row = {**it,
                   "per_credit": round(per, 4),
                   "sub_won": round(per * rs, 2),
                   "std_won": round(per * rt, 2),
                   "min_sub": credits / rs / 60,
                   "min_std": credits / rt / 60,
                   "pace_sub": credits / rs / 60 / days,
                   "pace_std": credits / rt / 60 / days,
                   "requires_label": (it.get("requires", "") + " 구독자 이상").strip()}
            items.append(row)
            by_key[it["key"]] = row
        items.sort(key=lambda r: r["sub_won"])
        summary = None
        if g.get("compare_only") and items:
            offs = [i["off"] for i in items if i.get("off") is not None]
            summary = {
                "count": len(items),
                "krw_lo": min(i["krw"] for i in items), "krw_hi": max(i["krw"] for i in items),
                "cr_lo": min(i["credits"] for i in items), "cr_hi": max(i["credits"] for i in items),
                "sub_lo": min(i["sub_won"] for i in items), "sub_hi": max(i["sub_won"] for i in items),
                "std_lo": min(i["std_won"] for i in items), "std_hi": max(i["std_won"] for i in items),
                "min_lo": min(i["min_sub"] for i in items), "min_hi": max(i["min_sub"] for i in items),
                "pace_lo": min(i["pace_sub"] for i in items), "pace_hi": max(i["pace_sub"] for i in items),
                "off_lo": min(offs) if offs else None, "off_hi": max(offs) if offs else None,
            }
        else:
            weekly.extend(items)
        groups.append({**g, "items": items, "summary": summary})

    reference = None
    ref = cs.get("reference") or {}
    if ref.get("krw_month") and ref.get("credits_month"):
        per = ref["krw_month"] / ref["credits_month"]
        reference = {**ref, "per_credit": round(per, 4), "sub_won": round(per * rs, 2),
                     "std_won": round(per * rt, 2), "min_sub": ref["credits_month"] / rs / 60,
                     "first_sub_won": round(ref["first_month_krw"] / ref["credits_month"] * rs, 2)
                     if ref.get("first_month_krw") else None}

    verdicts = []
    for v in cs.get("verdicts", []):
        item = by_key.get(v.get("value_key"))
        verdicts.append({**v, "value": item["sub_won"] if item else None,
                         "value_label": item["name"] if item else ""})

    ends_at = cs.get("ends_at") or ""
    subs = [i["sub_won"] for i in weekly]
    cheapest = min(weekly, key=lambda i: i["sub_won"]) if weekly else None
    return {
        "key": cs.get("key"), "title": cs.get("title", ""), "lead": cs.get("lead", ""),
        "model": cs.get("model", ""), "rate_sub": rs, "rate_std": rt,
        "ends_at": ends_at, "ends_label": cs.get("ends_label", ""),
        "timer_note": cs.get("timer_note", ""), "checked_at": cs.get("checked_at", ""),
        "source": cs.get("source", ""), "groups": groups, "reference": reference,
        "verdicts": verdicts, "notes": cs.get("notes", []),
        "expired": is_past(ends_at),
        "min_sub": min(subs) if subs else None, "max_sub": max(subs) if subs else None,
        "min_plan": cheapest["name"] if cheapest else "",
        "build": by_key.get("build90"),
        "pack_count": len(weekly),
    }


def pack_info(tool):
    """영상 순위표의 ‘팩 쓰면 /초’ 칸 — 특가가 살아 있을 때만."""
    sale = tool.get("sale")
    if not sale or sale.get("expired") or not sale.get("min_sub"):
        return None
    b = sale.get("build") or {}
    return {"lo": sale["min_sub"], "hi": sale["max_sub"], "cheapest": sale.get("min_plan", ""),
            "build": b.get("sub_won"), "build_krw": b.get("krw")}


def localize_sale(sale, o):
    """영문 페이지용 크레딧 팩 블록 — 숫자는 그대로, 문구만 바꾼다."""
    if not sale:
        return None
    cs = (o or {}).get("credit_sale") or {}
    s = {**sale}
    for k in ("title", "lead", "ends_label", "timer_note", "source"):
        if cs.get(k):
            s[k] = cs[k]
    if cs.get("notes"):
        s["notes"] = cs["notes"]
    vs = cs.get("verdicts") or []
    if vs:
        s["verdicts"] = [{**v, "kicker": vs[i].get("kicker", v["kicker"]),
                           "title": vs[i].get("title", v["title"]),
                           "body": vs[i].get("body", v["body"])}
                          for i, v in enumerate(sale["verdicts"]) if i < len(vs)]
    groups_en = cs.get("groups") or {}
    valid_en = cs.get("validity") or {}
    req_en = cs.get("requires") or {}
    s["groups"] = []
    for g in sale["groups"]:
        ge = groups_en.get(g["key"]) or {}
        ng = {**g, "label": ge.get("label") or g["label"], "lead": ge.get("lead") or g["lead"],
              "validity_label": ge.get("validity_label") or g.get("validity_label", ""),
              "cond_label": ge.get("cond_label") or g.get("cond_label", "")}
        items_en = ge.get("items") or {}
        ng["items"] = []
        for it in g["items"]:
            ie = items_en.get(it["key"]) or {}
            ng["items"].append({**it, "name": ie.get("name") or it["name"],
                                "validity": valid_en.get(it.get("validity", ""), it.get("validity", "")),
                                "requires_label": ie.get("requires_label")
                                or req_en.get(it.get("requires", ""), it.get("requires_label", ""))})
        s["groups"].append(ng)
    ref = s.get("reference")
    if ref:
        s["reference"] = {**ref, "label": (cs.get("reference") or {}).get("label") or ref.get("label", "")}
    return s


def build_promos(tools, fx, rates, vat):
    """특가 비교표 행 — 툴 JSON 의 promos 를 표로 만들고 마감·단가 순으로 정렬한다."""
    rows = []
    for t in tools:
        for p in t.get("promos", []):
            if p.get("status") not in ("live", "stated") or p.get("skip_table"):
                continue
            expired = is_past(p.get("ends_at") or "")
            price = promo_value(p.get("price"), fx, vat)
            regular = promo_value(p.get("regular"), fx, vat)
            off = round((1 - price[0] / regular[0]) * 100) if (price and regular and regular[0]) else None
            alt = p.get("alt_price") or {}
            rows.append({
                "key": p.get("key") or f'{t["slug"]}-{len(rows)}',
                "slug": t["slug"], "tool": t["name"],
                "category_label": t.get("category_label", ""),
                "badge_code": "ended" if expired else p.get("badge", "open"),
                "badge_text": "종료" if expired else p.get("badge_text", ""),
                "expired": expired,
                "link": p.get("link", ""),
                "link_text": p.get("link_text", ""),
                "unit": p.get("unit") or "",
                "unit_ko": p.get("unit") or "",
                "price": price, "regular": regular, "alt": alt and promo_value(alt.get("price"), fx, vat),
                "alt_label": alt.get("label", ""),
                "alt_unit": alt.get("unit") or p.get("unit") or "",
                "off": off,
                "has_unit": bool(price and p.get("unit")),
                "price_text": p.get("price_text", ""),
                "headline": p.get("headline") or p.get("text", ""),
                "detail": p.get("detail", ""),
                "price_basis": p.get("price_basis", ""),
                "regular_basis": p.get("regular_basis", ""),
                "conditions": p.get("conditions", ""),
                "ends": p.get("ends", ""),
                "urgency": p.get("urgency", 3),
                "ends_at": p.get("ends_at") or "",
            })
    rows.sort(key=promo_order)
    return rows


UNIT_RANK = {"초": 0, "곡": 1, "1,000자": 2, "월": 3}


def promo_order(r):
    """진행 중(마감 임박 → 단가 비교 가능한 행) → 종료된 특가는 참고로 맨 뒤."""
    urgent = 0 if r["urgency"] == 1 else 1
    return (1 if r.get("expired") else 0, urgent,
            r["ends_at"] if urgent == 0 else "",
            0 if r["has_unit"] else 1,
            UNIT_RANK.get(r["unit"], 9),
            r["price"][0] if r["price"] else 9e9,
            r["slug"])


def localize_promos(rows, tools_by_slug, en):
    """영문 행 — 숫자는 그대로 두고 문구만 바꾼다(금액은 USD 로 미리 그린다)."""
    table = en.get("promos") or {}
    out = []
    for r in rows:
        o = table.get(r["key"], {})
        row = dict(r)
        for field in ("headline", "detail", "price_basis", "regular_basis", "conditions", "ends", "price_text"):
            if o.get(field):
                row[field] = o[field]
        if o.get("badge"):
            row["badge_text"] = o["badge"]
        if o.get("link_text"):
            row["link_text"] = o["link_text"]
        if o.get("alt_price_label"):
            row["alt_label"] = o["alt_price_label"]
        if r["unit"]:
            row["unit"] = o.get("unit") or PROMO_UNIT_EN.get(r["unit"], r["unit"])
        if r["alt_unit"]:
            row["alt_unit"] = o.get("alt_unit") or PROMO_UNIT_EN.get(r["alt_unit"], r["alt_unit"])
        t = tools_by_slug.get(r["slug"])
        if t:
            row["tool"] = t.get("display_name") or t["name"]
            row["category_label"] = t.get("category_label", row["category_label"])
        if o.get("category"):          # 툴 분류와 다른 경우(예: ElevenLabs는 음성)만 직접 지정
            row["category_label"] = o["category"]
        out.append(row)
    return out


def best_promo(rows):
    """표에서 가장 싼 초당·곡당 특가 (배너·한 줄 요약용). 기간·플랜이 불명확한 문구만 있는 행은 제외."""
    cands = [r for r in rows if r["price"] and r.get("unit_ko") in ("초", "곡")
             and r["badge_code"] in ("ending", "live", "always")]
    return min(cands, key=lambda r: r["price"][0]) if cands else None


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
    tool = {**tool, "sale": build_credit_sale(tool)}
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


# ---------------------------------------------------------------- 비교 페이지

def build_compare(pair, tools_by_slug, lang="ko", fx=None, vat=0.0):
    sides = []
    for key in ("a", "b"):
        spec = pair[key]
        tool = tools_by_slug.get(spec["slug"])
        if not tool:
            return None
        metric = next((m for m in tool["metrics_computed"] if m.get("key") == spec["metric"]), None)
        if not metric:
            return None
        cells = [{**c, "plan_obj": p} for c, p in zip(metric["cells"], tool["plans_computed"])]
        paid = [c for c in cells
                if c["best"] and not c["plan_obj"].get("one_off")
                and (c["plan_obj"].get("usd_month") or c["plan_obj"].get("krw_month"))]
        packs = [c for c in cells if c["best"] and c["plan_obj"].get("one_off")]
        best = min(paid, key=lambda c: c["best"]) if paid else (min(packs, key=lambda c: c["best"]) if packs else None)
        if not best:
            return None
        entry = next((c for c in paid if c["best"]), None)
        pack_best = min(packs, key=lambda c: c["best"]) if packs else None
        if not pack_best and tool.get("sale") and not tool["sale"].get("expired") and tool["sale"].get("build"):
            b = tool["sale"]["build"]
            pack_best = {"best": b["sub_won"], "plan": f'{b["name"]} {int(b["credits"]):,}'}

        alt = None
        if spec.get("alt"):
            am = next((m for m in tool["metrics_computed"] if m.get("key") == spec["alt"]["metric"]), None)
            if am:
                pairs = list(zip(am["cells"], tool["plans_computed"]))
                regular = [c["best"] for c, p in pairs
                           if c["best"] and not p.get("one_off") and (p.get("usd_month") or p.get("krw_month"))]
                packs = [c["best"] for c, p in pairs if c["best"] and p.get("one_off")]
                pool = regular or packs
                if pool:
                    alt = {"label": spec["alt"]["label"] if lang == "ko" else spec["alt"].get("label_en", spec["alt"]["label"]),
                           "cost": min(pool)}

        free = None
        for p in tool["plans_computed"]:
            if p.get("usd_month") == 0:
                n = p.get("credits_month") or p.get("credits_total")
                free = f'{p["name"]}' + (f' · {n:,}크레딧' if n else "") if lang == "ko" else \
                       f'{p["name"]}' + (f' · {n:,} credits' if n else "")
                break

        live_promos = [p for p in tool.get("promos", []) if p.get("status") in ("live", "stated")][:3]

        sides.append({
            "spec": spec, "tool": tool, "metric": metric, "cells": cells,
            "best": best, "entry": entry, "pack_best": pack_best, "alt": alt,
            "free": free, "live_promos": live_promos,
            "alias": spec.get("alias") if lang == "ko" else tool["name"],
            "short": (spec.get("alias") if lang == "ko" else tool["name"].split(" (")[0]),
            "note": spec.get("note", "") if lang == "ko" else spec.get("note_en", spec.get("note", "")),
        })

    if lang == "en":
        basis_en = {"월": "monthly", "연": "annual", "팩": "pack"}
        for sd in sides:
            for cell in sd["cells"]:
                cell["plan"] = cell["plan_obj"].get("display_name", cell["plan"])
                cell["basis"] = basis_en.get(cell["basis"], cell["basis"] or "")
            for key in ("best", "entry", "pack_best", "alt"):
                pass
            sd["best"] = {**sd["best"], "plan": sd["best"]["plan_obj"].get("display_name", sd["best"]["plan"]),
                          "basis": basis_en.get(sd["best"]["basis"], sd["best"]["basis"])}
            if sd["entry"]:
                sd["entry"] = {**sd["entry"], "plan": sd["entry"]["plan_obj"].get("display_name", sd["entry"]["plan"]),
                               "basis": basis_en.get(sd["entry"]["basis"], sd["entry"]["basis"])}

    a, b = sides
    unit = pair.get("unit", "초")
    uw = unit if lang == "ko" else {"초": "sec", "곡": "song", "분": "min"}.get(unit, unit)
    winner, loser = (a, b) if a["best"]["best"] <= b["best"]["best"] else (b, a)
    diff = abs(a["best"]["best"] - b["best"]["best"])
    ratio = round(loser["best"]["best"] / winner["best"]["best"], 1) if winner["best"]["best"] else None

    pack_note = ""
    notes = []
    for sd in (a, b):
        if sd["pack_best"] and sd["pack_best"]["best"] < sd["best"]["best"]:
            notes.append(
                (f"충전 팩을 쓰면 {sd['short']}가 {won(sd['pack_best']['best'])}원/{unit}까지 내려갑니다"
                 f"({sd['pack_best']['plan']}, 유효기간 확인).") if lang == "ko" else
                (f"A credit pack brings {sd['short']} down to {won(sd['pack_best']['best'])} KRW/{uw} "
                 f"({sd['pack_best']['plan']}; check its expiry)."))
    pack_note = " ".join(notes)

    scenarios = []
    for s in pair.get("scenarios", []):
        av = a["best"]["best"] * s["units"]
        bv = b["best"]["best"] * s["units"]
        scenarios.append({"label": s["label"] if lang == "ko" else s.get("label_en", s["label"]),
                          "a": av, "b": bv, "diff": av - bv})

    budget = None
    if pair.get("budget_krw"):
        budget = {"krw": pair["budget_krw"],
                  "a": f'{pair["budget_krw"] / a["best"]["best"]:,.0f}' + (f' {uw}' if lang == "en" else unit),
                  "b": f'{pair["budget_krw"] / b["best"]["best"]:,.0f}' + (f' {uw}' if lang == "en" else unit)}

    headline = pair.get("headline") if lang == "ko" else pair.get("headline_en", pair.get("headline"))
    editorial = pair.get("editorial", []) if lang == "ko" else pair.get("editorial_en", pair.get("editorial", []))

    return {
        "slug": pair["slug"], "pair": pair, "a": a, "b": b,
        "unit": unit, "unit_cn": unit,
        "category": a["tool"].get("category"), "category_label": a["tool"].get("category_label") if lang == "ko" else "Video" if a["tool"].get("category") == "video" else "Music",
        "headline": headline, "editorial": editorial,
        "same_model": pair.get("same_model"),
        "verdict": {"winner": winner, "loser": loser, "diff": diff, "ratio": ratio,
                    "winner_cost": winner["best"]["best"], "loser_cost": loser["best"]["best"],
                    "pack_note": pack_note},
        "scenarios": scenarios, "budget": budget,
        "title": f'{a["short"]} vs {b["short"]}',
        "mini": (f'{won(a["best"]["best"])}원 vs {won(b["best"]["best"])}원/{unit}' if lang == "ko"
                 else f'${a["best"]["best"] / (1 + vat) / (fx or 1):,.3f} vs ${b["best"]["best"] / (1 + vat) / (fx or 1):,.3f}/{uw}'),
        "meta_description": (
            (f'{a["short"]}와 {b["short"]}의 {unit}당 원가를 {today_str} 기준으로 비교했습니다. '
             f'{winner["short"]}가 {won(diff)}원(약 {ratio}배) 쌉니다. 플랜·환불·해지 조건까지 한 표에.') if lang == "ko" else
            (f'{a["short"]} vs {b["short"]}: cost per {"second" if unit == "초" else "song"} including Korean VAT, '
             f'plan tables, refund and cancellation terms. Updated {today_str}.')),
        "lang": lang,
    }


def localize_tool(tool, en):
    """영문 페이지용 사본 — 표시 문자열만 갈아끼우고 숫자는 그대로 쓴다."""
    o = (en.get("tools") or {}).get(tool["slug"], {})
    t = dict(tool)
    plan_map = o.get("plans") or {}
    basis_en = {"월": "monthly", "연": "annual", "팩": "pack"}
    t["display_name"] = o.get("name") or tool["name"]
    t["display_tagline"] = o.get("tagline") or tool["tagline"]
    t["display_primary_label"] = (o.get("metrics") or {}).get(
        (tool.get("primary") or {}).get("key"), (tool.get("primary") or {}).get("label", ""))
    t["metrics_computed"] = []
    for m in tool["metrics_computed"]:
        t["metrics_computed"].append({
            **m,
            "display_label": (o.get("metrics") or {}).get(m["key"], m["label"]),
            "cells": [{**c, "plan": plan_map.get(c["plan"], c["plan"]),
                       "basis": basis_en.get(c["basis"], c["basis"] or "")} for c in m["cells"]],
        })
    cat_en = {"video": "Video", "music": "Music", "audio": "Audio"}
    t["category_label"] = cat_en.get(tool.get("category"), "Tool")
    bill_en = {"월간": "monthly", "연간": "annual", "90일 충전": "90-day pack",
               "3개월 충전": "3-month pack", "1년 충전": "1-year pack", "월간 구독": "monthly subscription"}
    t["plans_computed"] = [{**p, "display_name": plan_map.get(p["name"], p["name"]),
                            "display_billing": bill_en.get(p.get("billing", ""), p.get("billing", ""))}
                           for p in tool["plans_computed"]]
    for key in ("cheapest", "entry"):
        if tool.get(key):
            t[key] = {**tool[key], "plan": plan_map.get(tool[key]["plan"], tool[key]["plan"]),
                      "label": (o.get("metrics") or {}).get(
                          next((m["key"] for m in tool["metrics_computed"] if m["label"] == tool[key]["label"]), ""),
                          tool[key]["label"]),
                      "basis": basis_en.get(tool[key].get("basis"), tool[key].get("basis"))}
    t["best_for"] = o.get("best_for", [])
    t["refund_summary"] = o.get("refund_summary", "")
    t["free_use"] = o.get("free_use", "")
    t["watermark"] = o.get("watermark", "")
    t["commercial"] = o.get("commercial", "")
    t["faq"] = o.get("faq", [])
    t["summary"] = o.get("summary", "")
    t["affiliate_en"] = o.get("affiliate_en", "")
    t["affiliate_program_en"] = o.get("affiliate_program_en", tool.get("affiliate", {}).get("program", ""))
    t["sources_en"] = [
        ("Credit burn and KRW charge measured on our own paid account (2026-12-03, 2026-12-12)"
         if sr.startswith("본인 계정") else sr)
        for sr in tool.get("sources", [])
    ]
    t["credit_rollover_en"] = o.get("credit_rollover", "")
    t["refund_en"] = o.get("refund", "")
    t["sale"] = localize_sale(tool.get("sale"), o)
    return t


today_str = ""


def main():
    global today_str
    meta = load(os.path.join(DATA, "meta.json"), {})
    fx = float(meta.get("fx", {}).get("usd_krw") or 1325.31)
    rates = meta.get("fx", {}).get("rates") or {"USD": 1, "EUR": 0.92, "JPY": 161.4, "CNY": 6.688}
    rates = {**{"USD": 1}, **rates}
    vat = float(meta.get("vat_rate", 0.1))
    today = dt.datetime.now(KST).date().isoformat()
    today_str = today
    hist = latest_history()
    en = load(os.path.join(I18N_DIR, "en.json"), {}) or {}

    tool_files = sorted(f for f in os.listdir(TOOLS_DIR) if f.endswith(".json"))
    tools = [build_tool(t, fx, vat) for t in (load(os.path.join(TOOLS_DIR, f)) for f in tool_files) if t]

    def by_cost(ts):
        return sorted(ts, key=lambda t: (t["cheapest"]["cost"] if t.get("cheapest") else 9e9))

    per_second = by_cost([t for t in tools if t.get("primary") and t["primary"].get("unit") == "초"])
    per_song = by_cost([t for t in tools if t.get("category") == "music"])
    audio = by_cost([t for t in tools if t.get("primary") and t["primary"].get("unit") != "초" and t.get("category") != "music"])

    promos = build_promos(tools, fx, rates, vat)
    for r in promos:
        r["price_html"] = cell_money(r["price"], "KRW", fx, rates, vat)
        r["regular_html"] = cell_money(r["regular"], "KRW", fx, rates, vat)
        r["alt_html"] = cell_money(r["alt"], "KRW", fx, rates, vat)
    promo_top = best_promo(promos)
    for t in tools:
        t["pack"] = pack_info(t)
    # 홈의 특가 섹션은 ‘오늘 열린’ 특가만 — 끝난 팩 표는 툴 페이지에 참고로 남긴다.
    sales = [t["sale"] for t in tools if t.get("sale") and not t["sale"].get("expired")]

    # 비교 페이지
    pairs = (load(os.path.join(DATA, "compare.json"), {}) or {}).get("pairs", [])
    ko_by_slug = {t["slug"]: t for t in tools}
    en_tools = [localize_tool(t, en) for t in tools]
    en_by_slug = {t["slug"]: t for t in en_tools}

    compares = [c for c in (build_compare(p, ko_by_slug, "ko", fx, vat) for p in pairs) if c]
    compares_en = [c for c in (build_compare(p, en_by_slug, "en", fx, vat) for p in pairs) if c]
    for c in compares_en:
        o = (en.get("compares") or {}).get(c["slug"], {})
        if o.get("headline"):
            c["headline"] = o["headline"]
        if o.get("editorial"):
            c["editorial"] = o["editorial"]
        for i, lab in enumerate(o.get("scenario_labels") or []):
            if i < len(c["scenarios"]):
                c["scenarios"][i]["label"] = lab
    for lst in (compares, compares_en):
        for c in lst:
            c["related"] = [{"slug": o["slug"], "title": o["title"], "mini": o["mini"]}
                            for o in lst if o["slug"] != c["slug"]][:4]
    groups = []
    for cat, label, desc in (("video", "영상 생성", "1초당 원가로 비교합니다. 모델·해상도가 다르면 가격 신호로만 보세요."),
                             ("music", "음악·마스터링", "1곡당 원가로 비교합니다.")):
        items = [c for c in compares if c["category"] == cat]
        if items:
            groups.append({"label": label, "desc": desc, "cards": items})
    groups_en = []
    for cat, label, desc in (("video", "Video generation", "Compared per second of generated video."),
                             ("music", "Music & mastering", "Compared per finished song.")):
        items = [c for c in compares_en if c["category"] == cat]
        if items:
            groups_en.append({"label": label, "desc": desc, "cards": items})

    with open(os.path.join(STATIC, "style.css"), "rb") as f:
        asset_v = hashlib.sha256(f.read()).hexdigest()[:8]

    base_ctx = {
        "asset_v": asset_v,
        "meta": meta, "today": today, "fx": fx, "vat": vat, "rates": rates,
        "vat_pct": int(round(vat * 100)),
        "tools": tools, "per_second": per_second, "per_song": per_song, "audio": audio,
        "video": per_second + audio, "music": per_song,
        "promos": promos, "promo_top": promo_top, "hist": hist,
        "sales": sales,
        "updated": meta.get("updated_at", today), "year": today[:4],
        "compares": compares, "compare_groups": groups,
    }

    env = Environment(loader=FileSystemLoader(TEMPLATES),
                      autoescape=select_autoescape(["html"]),
                      trim_blocks=True, lstrip_blocks=True)
    env.filters["won"] = won
    env.filters["usd"] = usd
    env.filters["money"] = money
    env.filters["money_usd"] = lambda v, d=None: fx_money(v, "USD", fx, rates, vat, d)
    unit_map = {"초": "sec", "곡": "song", "분": "min", "1,000자": "1,000 chars"}
    env.filters["u"] = lambda u: unit_map.get(u, u or "")
    env.filters["dur_ko"] = lambda m: dur_text(m, "ko")
    env.filters["dur_en"] = lambda m: dur_text(m, "en")
    env.filters["pace_ko"] = lambda p: pace_text(p, "ko")
    env.filters["pace_en"] = lambda p: pace_text(p, "en")
    word_map = {"초": "second", "곡": "song", "분": "minute", "1,000자": "1,000 characters"}
    env.filters["uw"] = lambda u: word_map.get(u, u or "unit")
    env.globals["won"] = won
    env.globals["usd"] = usd
    env.globals["money"] = money

    if os.path.isdir(DIST):
        shutil.rmtree(DIST)
    os.makedirs(os.path.join(DIST, "assets"), exist_ok=True)
    shutil.copy(os.path.join(STATIC, "style.css"), os.path.join(DIST, "assets", "style.css"))
    for asset in ("og.png",):
        src = os.path.join(STATIC, asset)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(DIST, "assets", asset))

    def render(tpl, out, **kw):
        path = os.path.join(DIST, out)
        os.makedirs(os.path.dirname(path) or DIST, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(env.get_template(tpl).render(**{**base_ctx, **kw}))
        return path

    # ---------- 한국어
    render("index.html", "index.html", lang="ko", page_path="")
    for t in tools:
        render("tool.html", os.path.join("tools", t["slug"], "index.html"), tool=t, lang="ko",
               page_path=f"tools/{t['slug']}/",
               related=[c for c in compares if t["slug"] in (c["a"]["tool"]["slug"], c["b"]["tool"]["slug"])],
               ld=jsonld_tool(t, "ko", meta, fx))
    render("refunds.html", os.path.join("refunds", "index.html"), lang="ko", page_path="refunds/")
    render("about.html", os.path.join("about", "index.html"), lang="ko", page_path="about/")
    render("compare-index.html", os.path.join("compare", "index.html"), lang="ko", page_path="compare/",
           groups=groups, ld=jsonld_itemlist(compares, "ko", meta))
    for c in compares:
        render("compare.html", os.path.join("compare", c["slug"], "index.html"), c=c, lang="ko",
               page_path=f"compare/{c['slug']}/", ld=jsonld_compare(c, "ko", meta))

    # ---------- English
    promos_en = localize_promos(promos, en_by_slug, en)
    for r in promos_en:
        r["price_html"] = cell_money(r["price"], "USD", fx, rates, vat)
        r["regular_html"] = cell_money(r["regular"], "USD", fx, rates, vat)
        r["alt_html"] = cell_money(r["alt"], "USD", fx, rates, vat)
    en_ctx = {
        "tools": en_tools,
        "per_second": [en_by_slug[t["slug"]] for t in per_second],
        "per_song": [en_by_slug[t["slug"]] for t in per_song],
        "audio": [en_by_slug[t["slug"]] for t in audio],
        "promos": promos_en, "promo_top": best_promo(promos_en),
        "sales": [t["sale"] for t in en_tools if t.get("sale") and not t["sale"].get("expired")],
        "compares": compares_en, "compare_groups": groups_en,
    }
    base_ctx.update(en_ctx)
    render("en/index.html", os.path.join("en", "index.html"), lang="en", page_path="")
    for t in en_tools:
        render("en/tool.html", os.path.join("en", "tools", t["slug"], "index.html"), tool=t, lang="en",
               page_path=f"tools/{t['slug']}/",
               related=[c for c in compares_en if t["slug"] in (c["a"]["tool"]["slug"], c["b"]["tool"]["slug"])],
               ld=jsonld_tool(t, "en", meta, fx))
    render("en/refunds.html", os.path.join("en", "refunds", "index.html"), lang="en", page_path="refunds/")
    render("en/about.html", os.path.join("en", "about", "index.html"), lang="en", page_path="about/")
    render("en/compare-index.html", os.path.join("en", "compare", "index.html"), lang="en", page_path="compare/",
           groups=groups_en, ld=jsonld_itemlist(compares_en, "en", meta))
    for c in compares_en:
        render("en/compare.html", os.path.join("en", "compare", c["slug"], "index.html"), c=c, lang="en",
               page_path=f"compare/{c['slug']}/", ld=jsonld_compare(c, "en", meta))

    # ---------- sitemap (ko·en + hreflang)
    base_url = meta.get("site_url", "").rstrip("/")
    ko_paths = ["", "compare/", "refunds/", "about/"] + [f"tools/{t['slug']}/" for t in tools] + \
               [f"compare/{c['slug']}/" for c in compares]
    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"',
          '        xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for p in ko_paths:
        ko = f"{base_url}/{p}"
        enu = f"{base_url}/en/{p}"
        sm.append("  <url>")
        sm.append(f"    <loc>{ko}</loc>")
        sm.append(f'    <xhtml:link rel="alternate" hreflang="ko" href="{ko}"/>')
        sm.append(f'    <xhtml:link rel="alternate" hreflang="en" href="{enu}"/>')
        sm.append(f'    <xhtml:link rel="alternate" hreflang="x-default" href="{ko}"/>')
        sm.append(f"    <lastmod>{today}</lastmod>")
        sm.append("  </url>")
        sm.append("  <url>")
        sm.append(f"    <loc>{enu}</loc>")
        sm.append(f'    <xhtml:link rel="alternate" hreflang="ko" href="{ko}"/>')
        sm.append(f'    <xhtml:link rel="alternate" hreflang="en" href="{enu}"/>')
        sm.append(f'    <xhtml:link rel="alternate" hreflang="x-default" href="{ko}"/>')
        sm.append(f"    <lastmod>{today}</lastmod>")
        sm.append("  </url>")
    sm.append("</urlset>")
    with open(os.path.join(DIST, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write("\n".join(sm) + "\n")
    with open(os.path.join(DIST, "robots.txt"), "w", encoding="utf-8") as f:
        f.write(f"User-agent: *\nAllow: /\nSitemap: {base_url}/sitemap.xml\n")
    with open(os.path.join(DIST, "assets", "app.js"), "w", encoding="utf-8") as f:
        f.write(APP_JS)

    print(f"빌드 완료 · 툴 {len(tools)}개 · 비교 {len(compares)}쌍 · 환율 {fx} · 부가세 {ctx_vat(vat)}%")
    print(f"출력: {DIST}")
    for t in per_second + per_song + audio:
        c = t.get("cheapest")
        if c:
            print(f"  {t['name']:<24} {c['label']:<30} {won(c['cost'])}원 ({c['plan']}·{c['basis']})")
    for c in compares:
        v = c["verdict"]
        print(f"  비교 {c['slug']:<28} {v['winner']['short']} {won(v['winner_cost'])}원/{c['unit']} "
              f"(약 {v['ratio']}배)")
    return 0


def ctx_vat(vat):
    return int(round(vat * 100))


def dur_text(minutes, lang="ko"):
    """생성 가능 시간 — 분·시간·일로 바꿔 읽기 쉽게."""
    m = float(minutes or 0)
    if m >= 1440:
        d = int(m // 1440)
        h = int(round((m - d * 1440) / 60))
        if h == 24:
            d, h = d + 1, 0
        return f"{d}일 {h}시간" if lang == "ko" else f"{d}d {h}h"
    if m >= 60:
        h = int(m // 60)
        mm = int(round(m - h * 60))
        if mm == 60:
            h, mm = h + 1, 0
        return f"{h}시간 {mm}분" if lang == "ko" else f"{h}h {mm}m"
    return f"{int(round(m))}분" if lang == "ko" else f"{int(round(m))}m"


def pace_text(per_day, lang="ko"):
    """하루에 몇 분씩 뽑아야 유효기간 안에 다 쓰는지."""
    v = float(per_day or 0)
    if v < 1:
        s = int(round(v * 60))
        return f"{s}초/일" if lang == "ko" else f"{s}s/day"
    if v >= 10:
        s = int(round(v))
        return f"{s}분/일" if lang == "ko" else f"{s}min/day"
    return f"{v:.1f}분/일" if lang == "ko" else f"{v:.1f}min/day"


# ---------------------------------------------------------------- JSON-LD

def jsonld_tool(t, lang, meta, fx):
    base = meta.get("site_url", "").rstrip("/")
    prefix = "/en" if lang == "en" else ""
    offers = []
    for p in t["plans_computed"]:
        price = p.get("usd_month")
        if price:
            offers.append({"@type": "Offer", "name": p.get("display_name", p["name"]),
                           "price": int(price) if float(price).is_integer() else price,
                           "priceCurrency": "USD",
                           "category": "subscription"})
    data = [{
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": t.get("display_name", t["name"]),
        "applicationCategory": "MultimediaApplication",
        "operatingSystem": "Web",
        "description": t.get("display_tagline", t["tagline"]),
        "url": f'{base}{prefix}/tools/{t["slug"]}/',
        "inLanguage": "en" if lang == "en" else "ko",
        "offers": offers,
        "publisher": {"@type": "Organization", "name": meta.get("site_name", ""), "url": base},
    }, {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{base}{prefix}/"},
            {"@type": "ListItem", "position": 2, "name": t.get("display_name", t["name"]),
             "item": f'{base}{prefix}/tools/{t["slug"]}/'},
        ],
    }]
    faq = t.get("faq") or []
    if faq:
        data.append({
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": q["q"],
                            "acceptedAnswer": {"@type": "Answer", "text": q["a"]}} for q in faq],
        })
    return data


def jsonld_itemlist(compares, lang, meta):
    base = meta.get("site_url", "").rstrip("/")
    prefix = "/en" if lang == "en" else ""
    return {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "AI video & music tool cost comparisons" if lang == "en" else "AI 영상·음악 툴 1:1 원가 비교",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": c["title"],
             "url": f'{base}{prefix}/compare/{c["slug"]}/'} for i, c in enumerate(compares)
        ],
    }


def jsonld_compare(c, lang, meta):
    base = meta.get("site_url", "").rstrip("/")
    prefix = "/en" if lang == "en" else ""
    return [{
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{base}{prefix}/"},
            {"@type": "ListItem", "position": 2, "name": c["title"],
             "item": f'{base}{prefix}/compare/{c["slug"]}/'},
        ],
    }]


APP_JS = r"""// ---------- 통화 전환 ----------
(function () {
  var CFG = window.SITE_FX || { usd_krw: 1325, rates: { USD: 1 }, vat: 0.1 };
  var SYM = { USD: '$', EUR: '€', JPY: '¥', CNY: 'CN¥' };
  var KEY = 'acck_currency';

  function num(v, d) {
    return v.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  function convert(krw, ccy) {
    if (ccy === 'KRW') return { text: num(Math.round(krw * 10) / 10, Math.abs(krw) >= 100 ? 0 : 1) + '원' };
    var net = krw / (1 + CFG.vat);            // 한국 부가세 제외 = 각 사 표시가
    var usd = net / CFG.usd_krw;
    var v = usd * (CFG.rates[ccy] || 1);
    var d = Math.abs(v) >= 100 ? 0 : (Math.abs(v) >= 1 ? 2 : 3);
    return { text: (v < 0 ? '-' : '') + SYM[ccy] + num(Math.abs(v), d) };
  }

  function apply(ccy) {
    document.querySelectorAll('.money[data-krw]').forEach(function (el) {
      var krw = parseFloat(el.getAttribute('data-krw'));
      if (isNaN(krw)) return;
      el.textContent = convert(krw, ccy).text;
    });
    document.querySelectorAll('[data-ccy-btn]').forEach(function (b) {
      b.classList.toggle('on', b.getAttribute('data-ccy-btn') === ccy);
      b.setAttribute('aria-pressed', b.getAttribute('data-ccy-btn') === ccy ? 'true' : 'false');
    });
    document.documentElement.setAttribute('data-ccy', ccy);
  }

  function pick(ccy) {
    try { localStorage.setItem(KEY, ccy); } catch (e) {}
    apply(ccy);
  }

  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-ccy-btn]');
    if (!b) return;
    e.preventDefault();
    pick(b.getAttribute('data-ccy-btn'));
  });

  var saved = null;
  try { saved = localStorage.getItem(KEY); } catch (e) {}
  if (!saved) {
    var lg = (navigator.language || 'ko').toLowerCase();
    saved = lg.indexOf('ko') === 0 ? 'KRW' : (lg.indexOf('ja') === 0 ? 'JPY' : lg.indexOf('zh') === 0 ? 'CNY'
      : (lg.indexOf('en') === 0 ? 'USD' : 'EUR'));
  }
  window.SITE_SET_CURRENCY = pick;
  apply(saved);
})();

// ---------- 표 정렬 ----------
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
