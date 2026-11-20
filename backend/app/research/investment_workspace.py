"""Investor-facing diagnostics over immutable research. No recommendations/publications."""

from __future__ import annotations
from datetime import date
import math
from app.research import valuation_engine as engine


def value(metrics, key):
    return (metrics.get(key) or {}).get("value")


def catalog_entry(ticker, snapshot_id, payload):
    ledger = payload["financial_ledger"]
    ttm = ledger.get("ttm")
    m = (ttm or {}).get("metrics", {})
    b = ledger["balance"]["metrics"]
    history = [
        p
        for p in ledger["annual_history"]
        if value(p["metrics"], "revenue") is not None
    ][-4:]
    growth = None
    if len(history) == 4:
        first, last = history[0], history[-1]
        years = (
            date.fromisoformat(last["end"]) - date.fromisoformat(first["end"])
        ).days / 365.25
        a, z = value(first["metrics"], "revenue"), value(last["metrics"], "revenue")
        if a > 0 and z > 0 and years > 0:
            growth = (z / a) ** (1 / years) - 1
    rev = value(m, "revenue")
    ni = value(m, "net_income")
    fcf = value(m, "fcf")
    factors = {
        "revenue_cagr": growth,
        "net_margin": ni / rev if rev and ni is not None else None,
        "fcf_margin": fcf / rev if rev and fcf is not None else None,
    }
    return {
        "ticker": ticker,
        "snapshot_id": snapshot_id,
        "issuer": payload.get("issuer") or {"name": ticker},
        "currency": ledger["currency"],
        "balance_date": ledger["balance"]["period_end"],
        "ttm_start": (ttm or {}).get("start"),
        "ttm_end": (ttm or {}).get("end"),
        "revenue": rev,
        "net_income": ni,
        "cfo": value(m, "ocf"),
        "capex": value(m, "capex"),
        "fcf": fcf,
        "roic": value(m, "roic"),
        "debt": value(b, "financial_debt"),
        "debt_scope": ledger["balance"]["debt_scope"],
        "factors": factors,
        "growth_period": (
            [history[0]["end"], history[-1]["end"]] if len(history) == 4 else None
        ),
        "quote": payload.get("quote")
        or ledger["valuation"].get("wacc", {}).get("quote"),
        "valuation_status": ledger["valuation"]["status"],
        "blocking_reasons": ledger["valuation"]["blocking_reasons"],
        "actionable": False,
        "methodology_validated": False,
    }


def rank_catalog(rows):
    keys = ("revenue_cagr", "net_margin", "fcf_margin")
    complete = [
        r
        for r in rows
        if all(
            isinstance(r["factors"].get(k), (int, float))
            and math.isfinite(r["factors"][k])
            for k in keys
        )
    ]
    for row in rows:
        row["factor_coverage"] = sum(row["factors"].get(k) is not None for k in keys)
        row["relative_score"] = None
        row["factor_percentiles"] = {}
        row["comparison_count"] = len(complete)
        if row not in complete or len(complete) < 2:
            continue
        for key in keys:
            x = row["factors"][key]
            less = sum(r["factors"][key] < x for r in complete)
            ties = sum(r["factors"][key] == x for r in complete)
            row["factor_percentiles"][key] = (
                100 * (less + (ties - 1) / 2) / (len(complete) - 1)
            )
        row["relative_score"] = sum(row["factor_percentiles"].values()) / len(keys)
    return sorted(
        rows,
        key=lambda r: (
            r["relative_score"] is None,
            -(r["relative_score"] or 0),
            r["ticker"],
        ),
    )


def what_if(ledger, params):
    base = ledger["valuation"]
    m = (ledger.get("ttm") or {}).get("metrics", {})
    if base.get("enterprise_value") is None:
        raise ValueError(
            "La base no admite DCF: " + "; ".join(base["blocking_reasons"])
        )
    w, g, gt, ri = (
        params[k]
        for k in ("wacc", "growth_initial", "growth_terminal", "roiic_initial")
    )
    if not all(
        isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
        for x in (w, g, gt, ri)
    ):
        raise ValueError("Supuestos finitos requeridos")
    if not (
        0.005 <= w <= 0.4
        and 0 <= g <= 0.5
        and 0 <= gt <= 0.06
        and 0.01 <= ri <= 1
        and w > gt
    ):
        raise ValueError("Rangos no admisibles o WACC ≤ crecimiento terminal")
    nopat = value(m, "nopat")
    rev = value(m, "revenue")
    ic = value(ledger["balance"]["metrics"], "ic")
    tax = value(m, "tax_rate")
    if not nopat or nopat <= 0 or not rev or not ic:
        raise ValueError("Base operativa incompleta o no positiva")
    n = engine.NormInputs(
        ledger["ticker"],
        ledger["currency"],
        rev,
        value(m, "ebit") / rev,
        tax,
        g,
        gt,
        ic,
        nopat / ic,
        0,
        1,
        None,
        1,
        0,
        1,
        0,
        nopat,
    )
    pv, tv, _, _ = engine._project_fcff(n, w, roiic0=ri)
    projection = []
    rt = engine._clamp(2 * w, 0.10, 0.18)
    for year in range(1, engine.YEARS + 1):
        growth = g + (gt - g) * (year - 1) / (engine.YEARS - 1)
        roiic = ri + (rt - ri) * (year - 1) / (engine.YEARS - 1)
        nopat *= 1 + growth
        investment = nopat * growth / roiic
        fcff = nopat - investment
        projection.append(
            {
                "year": year,
                "growth": growth,
                "roiic_assumed": roiic,
                "nopat": nopat,
                "reinvestment": investment,
                "fcff": fcff,
                "funding_deficit": max(-fcff, 0),
                "present_value": fcff / (1 + w) ** year,
            }
        )
    ev = pv + tv
    equity = fv = None
    if (base.get("bridge") or {}).get("complete") is True:
        bridge = base["bridge"]
        equity = (
            ev
            - bridge["debt_subtracted"]
            + bridge["cash_added"]
            + bridge["investments_added"]
            - bridge["noncontrolling_subtracted"]
        )
        fv = (
            equity
            / base["shares_outstanding"]["value"]
            * ledger["shares"]["ordinary_per_listed_unit"]
            * base["wacc"]["fx_to_usd"]
        )
    return {
        "schema_version": "user-hypothesis-v1",
        "provenance": {
            "financial_as_of": ledger["as_of"],
            "ttm_start": ledger["ttm"]["start"],
            "ttm_end": ledger["ttm"]["end"],
            "balance_date": ledger["balance"]["period_end"],
            "shares_outstanding": base.get("shares_outstanding"),
            "ordinary_per_listed_unit": ledger["shares"]["ordinary_per_listed_unit"],
            "fx_to_usd": base["wacc"].get("fx_to_usd"),
            "equity_adjustments": {
                k: (base.get("bridge") or {}).get(k)
                for k in [
                    "debt_subtracted",
                    "cash_added",
                    "investments_added",
                    "noncontrolling_subtracted",
                    "finance_leases_disclosed",
                    "complete",
                ]
            },
            "nopat_initial": value(m, "nopat"),
            "nopat_definition": m["nopat"]["definition"],
            "source_urls": sorted(
                {s["url"] for s in m["nopat"].get("sources", []) if s.get("url")}
            ),
            "capital_assumption_source": base["assumptions"].get("source"),
        },
        "assumptions": params,
        "enterprise_value": ev,
        "equity_value": equity,
        "fair_value_per_listed_unit_usd": fv,
        "explicit_pv": pv,
        "terminal_pv": tv,
        "terminal_weight": tv / ev if ev else None,
        "terminal_roiic_assumed": rt,
        "projection": projection,
        "currency": ledger["currency"],
        "actionable": False,
        "methodology_validated": False,
        "blocking_reasons": base["blocking_reasons"],
        "definition": "Simulación de supuestos del usuario; no escenario sectorial validado ni publicación gobernante.",
    }


def quote_valid(quote, as_of=None):
    if not quote:
        return False
    px = quote.get("price_usd")
    try:
        age = ((as_of or date.today()) - date.fromisoformat(quote["as_of"])).days
    except (KeyError, TypeError, ValueError):
        return False
    return (
        isinstance(px, (int, float))
        and not isinstance(px, bool)
        and math.isfinite(px)
        and px > 0
        and 0 <= age <= 7
    )


def portfolio_view(positions, cash, quotes, as_of=None):
    rows = []
    missing = []
    subtotal = 0
    for p in positions:
        q = quotes.get(p["ticker"])
        valid = quote_valid(q, as_of)
        mv = p["quantity"] * q["price_usd"] if valid else None
        if mv is None:
            missing.append(p["ticker"])
        else:
            subtotal += mv
        rows.append(
            {
                **p,
                "quote": q,
                "market_value_usd": mv,
                "unrealized_pnl_usd": (
                    mv - p["quantity"] * p["average_cost_usd"]
                    if mv is not None and p.get("average_cost_usd") is not None
                    else None
                ),
            }
        )
    total = None if missing else subtotal
    for r in rows:
        r["equity_weight"] = (
            r["market_value_usd"] / total
            if total and r["market_value_usd"] is not None
            else None
        )
    nav = total + cash if total is not None and cash is not None else None
    for row in rows:
        row["portfolio_weight"] = (
            row["market_value_usd"] / nav
            if nav and row["market_value_usd"] is not None
            else None
        )
    industries = {}
    if total:
        for row in rows:
            industry = (row.get("quote") or {}).get("industry") or "Sin clasificación"
            industries[industry] = (
                industries.get(industry, 0) + row["market_value_usd"] / total
            )
    return {
        "industry_exposure": industries if total else None,
        "positions": rows,
        "cash_usd": cash,
        "known_equity_subtotal_usd": subtotal,
        "equity_value_usd": total,
        "nav_usd": nav,
        "cash_weight": cash / nav if nav and cash is not None else None,
        "unpriced_tickers": missing,
        "max_equity_weight": (
            max((r["equity_weight"] or 0 for r in rows), default=0) if total else None
        ),
        "equity_hhi": (
            sum((r["equity_weight"] or 0) ** 2 for r in rows) if total else None
        ),
        "actionable": False,
    }


def simulate_position(positions, cash, quotes, ticker, quantity, funding, as_of=None):
    if (
        not isinstance(quantity, (int, float))
        or isinstance(quantity, bool)
        or not math.isfinite(quantity)
        or quantity <= 0
        or quantity > 1e9
    ):
        raise ValueError("Cantidad positiva y finita requerida")
    if funding not in ("cash", "contribution"):
        raise ValueError("Origen de fondos desconocido")
    q = quotes.get(ticker)
    if not quote_valid(q, as_of):
        raise ValueError(
            "Cotización ausente, futura o caducada; no se simula con un precio inventado"
        )
    cost = quantity * q["price_usd"]
    if funding == "cash" and (cash is None or cash < cost):
        raise ValueError("Caja declarada insuficiente o desconocida")
    before = portfolio_view(positions, cash, quotes, as_of)
    after_positions = [dict(p) for p in positions]
    found = next((p for p in after_positions if p["ticker"] == ticker), None)
    if found:
        found["quantity"] += quantity
        found["average_cost_usd"] = None  # A scenario is not an accounting transaction.
    else:
        after_positions.append(
            {"ticker": ticker, "quantity": quantity, "average_cost_usd": None}
        )
    after_cash = cash - cost if funding == "cash" else cash
    return {
        "before": before,
        "after": portfolio_view(after_positions, after_cash, quotes, as_of),
        "simulated_cost_usd": cost,
        "funding": funding,
        "persisted": False,
        "actionable": False,
        "valuation_authorized": False,
        "limitations": [
            "Escenario aritmético, no orden ni recomendación.",
            "No incluye comisiones, impuestos, spreads o precios futuros.",
            "Cantidad en títulos cotizados, incluidos ADR; no se vuelve a multiplicar por el ratio ADR.",
        ],
    }


def sensitivity_grid(ledger, params):
    """Mechanical stresses, not economic scenarios or a confidence interval."""
    cells = []
    for dw in (-0.01, 0, 0.01):
        for dg in (-0.005, 0, 0.005):
            p = {
                **params,
                "wacc": params["wacc"] + dw,
                "growth_terminal": params["growth_terminal"] + dg,
            }
            try:
                r = what_if(ledger, p)
                cells.append(
                    {
                        "wacc": p["wacc"],
                        "growth_terminal": p["growth_terminal"],
                        "enterprise_value": r["enterprise_value"],
                        "reason": None,
                    }
                )
            except ValueError as exc:
                cells.append(
                    {
                        "wacc": p["wacc"],
                        "growth_terminal": p["growth_terminal"],
                        "enterprise_value": None,
                        "reason": str(exc),
                    }
                )
    return cells
