"""Automatic, read-only financial evidence for Research and valuation admission.

Does not change economic assumptions, infer debt components, or certify a model.
SEC and a vendor repeating the same filing are NOT independent primary sources.
"""

from __future__ import annotations
import math
from datetime import date
from app.core.normalize import US_GAAP_MAP, IFRS_MAP
from app.research.ttm import sec_quarters, valid_quarter_window

FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "20-F", "20-F/A", "40-F", "40-F/A", "6-K"}
# Definition-specific: broader cash/STI and weighted/outstanding share tags are not interchangeable.
SPECS = {
    "revenue": ("rev", "flow", "Income_Statement", "totalRevenue", ["FCFF", "growth"]),
    "gross_profit": (
        "gross_profit",
        "flow",
        "Income_Statement",
        "grossProfit",
        ["gross_margin"],
    ),
    "operating_income": (
        "op_income",
        "flow",
        "Income_Statement",
        "operatingIncome",
        ["NOPAT", "FCFF", "ROIC"],
    ),
    "net_income": ("ni", "flow", "Income_Statement", "netIncome", ["net_margin"]),
    "ocf": ("ocf", "flow", "Cash_Flow", "totalCashFromOperatingActivities", ["FCF"]),
    "capex": (
        "capex",
        "flow",
        "Cash_Flow",
        "capitalExpenditures",
        ["FCF", "reinvestment"],
    ),
    "cash": (
        "cash",
        "instant",
        "Balance_Sheet",
        "cashAndCashEquivalents",
        ["equity_bridge"],
    ),
    "total_debt": (
        "debt_combined",
        "instant",
        "Balance_Sheet",
        "shortLongTermDebtTotal",
        ["equity_bridge", "WACC"],
    ),
    "equity": (
        "equity",
        "instant",
        "Balance_Sheet",
        "totalStockholderEquity",
        ["ROIC"],
    ),
    "shares_basic": ("wbas", "flow", None, None, ["EPS"]),
    "shares_diluted": ("wdil", "flow", None, None, ["EPS", "dilution"]),
    "shares_outstanding": (None, "instant", None, None, ["per_share", "WACC"]),
    "leases": (None, "instant", None, None, ["equity_bridge", "ROIC", "WACC"]),
}
# No documentary rounding precision is supplied by companyfacts/vendor. Do not invent a 1%/5% band.
# Whole-share counts compare exactly; money only tolerates floating point summation noise.
TOLERANCE = {k: (0.0 if k.startswith("shares") else 1e-12) for k in SPECS}


def _day(v):
    try:
        return date.fromisoformat(v)
    except (TypeError, ValueError):
        return None


def _number(v):
    if isinstance(v, bool):
        return None
    try:
        n = float(v)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def _names(metric, tax):
    mapping = IFRS_MAP if tax == "ifrs-full" else US_GAAP_MAP
    key = SPECS[metric][0]
    names = list(mapping.get(key, [])) if key else []
    if metric == "cash":
        names = (
            ["CashAndCashEquivalents"]
            if tax == "ifrs-full"
            else ["CashAndCashEquivalentsAtCarryingValue"]
        )
    if metric == "total_debt":
        names = (
            ["Borrowings"]
            if tax == "ifrs-full"
            else ["DebtLongtermAndShorttermCombinedAmount"]
        )
    if metric == "shares_diluted" and tax == "ifrs-full":
        names = ["AdjustedWeightedAverageShares"]
    if metric == "shares_basic" and tax == "ifrs-full":
        names = ["WeightedAverageShares"]
    if metric == "shares_outstanding":
        names = (
            ["NumberOfSharesOutstanding"]
            if tax == "ifrs-full"
            else ["CommonStockSharesOutstanding"]
        )
    # A standalone lease component is not a total lease liability. Leave unavailable until mapped.
    if metric == "leases":
        names = ["LeaseLiabilities"] if tax == "ifrs-full" else []
    return names


def _observations(facts, metric, currency, cutoff):
    result = []
    for tax in (
        ("us-gaap", "ifrs-full", "dei")
        if metric == "shares_outstanding"
        else ("us-gaap", "ifrs-full")
    ):
        names = (
            ["EntityCommonStockSharesOutstanding"]
            if tax == "dei"
            else _names(metric, tax)
        )
        for priority, name in enumerate(names):
            for unit, rows in (
                facts.get("facts", {})
                .get(tax, {})
                .get(name, {})
                .get("units", {})
                .items()
            ):
                if unit != ("shares" if metric.startswith("shares") else currency):
                    continue
                for row in rows:
                    end, filed, start = (
                        _day(row.get("end")),
                        _day(row.get("filed")),
                        _day(row.get("start")),
                    )
                    if (
                        not end
                        or not filed
                        or end > cutoff
                        or filed > cutoff
                        or row.get("form") not in FORMS
                    ):
                        continue
                    if SPECS[metric][1] == "flow" and (
                        not start or not 330 <= (end - start).days <= 400
                    ):
                        continue
                    if SPECS[metric][1] == "instant" and row.get("start"):
                        continue
                    value = _number(row.get("val"))
                    if value is None:
                        continue
                    accn = row.get("accn")
                    result.append(
                        {
                            "value": abs(value) if metric == "capex" else value,
                            "raw_value": value,
                            "period_start": row.get("start"),
                            "period_end": row["end"],
                            "published_at": row["filed"],
                            "period_type": (
                                "FY" if SPECS[metric][1] == "flow" else "instant"
                            ),
                            "currency": None if unit == "shares" else unit,
                            "unit": unit,
                            "concept": name,
                            "taxonomy": tax,
                            "document_id": accn,
                            "form": row.get("form"),
                            "source": "SEC EDGAR",
                            "document_url": (
                                f"https://www.sec.gov/Archives/edgar/data/{int(facts['cik'])}/{accn.replace('-', '')}/"
                                if accn and facts.get("cik")
                                else None
                            ),
                            "priority": priority,
                        }
                    )
    # Deterministic even when providers reverse ordering. Contradictory equal-rank observations fail closed.
    return sorted(
        result,
        key=lambda r: (
            r["period_end"],
            r["published_at"],
            -r["priority"],
            r["concept"],
        ),
    )


def _pick(rows, end=None):
    rows = [r for r in rows if end is None or r["period_end"] == end]
    if not rows:
        return None
    selected = rows[-1]
    peers = [
        r
        for r in rows
        if (r["period_end"], r["published_at"], r["priority"])
        == (selected["period_end"], selected["published_at"], selected["priority"])
    ]
    if len({r["value"] for r in peers}) > 1:
        return {**selected, "ambiguous": True}
    return selected


def _provider(raw, metric, official, currency):
    _, _, state, key, _ = SPECS[metric]
    if not state or not official:
        return None
    block = raw.get("Financials", {}).get(state, {})
    basis = "yearly" if official["period_type"] == "FY" else "quarterly"
    row = block.get(basis, {}).get(official["period_end"])
    if not row:
        return None
    value = _number(row.get(key))
    if value is None:
        return None
    return {
        "value": abs(value) if metric == "capex" else value,
        "raw_value": value,
        "period_start": row.get("period_start"),
        "period_end": row.get("date", official["period_end"]),
        "period_type": official["period_type"],
        "currency": block.get("currency_symbol"),
        "unit": block.get("currency_symbol"),
        "source": "EODHD",
        "concept": key,
        "published_at": row.get("filing_date"),
        "comparability": (
            "FY start not supplied; end alone cannot establish equal duration"
            if basis == "yearly" and not row.get("period_start")
            else "exact period required"
        ),
    }


def _fresh_quarters(facts, metric, currency, cutoff, window, preferred):
    """Rebuild the comparison from original facts, never from the motor's recorded amounts."""
    best, best_tax = {}, None
    for tax in ("us-gaap", "ifrs-full"):
        names = _names(metric, tax)
        if preferred in names:
            names = [preferred] + [name for name in names if name != preferred]
        # Select by coverage of the actual window, not by largest or most favourable amount.
        for name in names:
            node = facts.get("facts", {}).get(tax, {}).get(name, {})
            filtered = {
                "units": {
                    unit: [
                        r
                        for r in rows
                        if _day(r.get("filed")) and _day(r["filed"]) <= cutoff
                    ]
                    for unit, rows in node.get("units", {}).items()
                }
            }
            quarters, _ = sec_quarters({name: filtered}, [name], FORMS, currency)
            matched = {}
            for end in window:
                candidates = [
                    (abs((_day(qend) - _day(end)).days), qend, q)
                    for qend, q in quarters.items()
                    if _day(qend) and abs((_day(qend) - _day(end)).days) <= 8
                ]
                if candidates:
                    _, _, q = min(candidates, key=lambda x: (x[0], x[1]))
                    matched[end] = q
            if len(matched) > len(best):
                best, best_tax = matched, tax
    return best, best_tax


def build_financial_quality(
    ticker, facts=None, vendor=None, *, currency=None, as_of=None, engine_inputs=None
):
    facts, vendor, inputs = facts or {}, vendor or {}, engine_inputs or {}
    cutoff = _day(as_of) if as_of else date.today()
    if cutoff is None:
        raise ValueError("invalid as_of")
    if not currency:
        units = {
            u
            for tax in ("us-gaap", "ifrs-full")
            for name in _names("revenue", tax)
            for u in facts.get("facts", {}).get(tax, {}).get(name, {}).get("units", {})
            if len(u) == 3 and u.isupper()
        }
        currency = next(iter(units)) if len(units) == 1 else None
    metrics, checks = {}, []
    for metric, (_, kind, _, _, impacts) in SPECS.items():
        all_rows = _observations(facts, metric, currency, cutoff)
        official = _pick(all_rows)
        input_metric = "shares" if metric == "shares_outstanding" else metric
        used_end = inputs.get("balance_dates", {}).get(input_metric)
        # These checks apply only to the actual input used, never to a different FY/TTM value.
        if used_end:
            used_value = (
                inputs.get("annual_observed", {}).get(input_metric) or {}
            ).get(used_end)
            evidence = _pick(all_rows, used_end)
            state = (
                "stale"
                if (cutoff - _day(used_end)).days > 185
                else (
                    "missing"
                    if not evidence
                    else (
                        "discrepancy"
                        if used_value is not None
                        and not math.isclose(
                            evidence["value"],
                            used_value,
                            rel_tol=TOLERANCE[metric],
                            abs_tol=0,
                        )
                        else "observed"
                    )
                )
            )
            if evidence and evidence.get("ambiguous"):
                state = "ambiguous"
            # IC and share basis need dedicated reconciliation; never certify an outstanding count from a diluted average.
            checks.append(
                {
                    "metric": metric,
                    "period_end": used_end,
                    "used_value": used_value,
                    "official_value": evidence["value"] if evidence else None,
                    "status": state,
                    "affects": impacts,
                    "blocking": state in ("stale", "discrepancy", "ambiguous"),
                }
            )
        provider = _provider(vendor, metric, official, currency)
        state, reason, diff = (
            "missing",
            "No hay observación oficial comparable; no se fabrica ni se completa con cero.",
            None,
        )
        if official:
            age = (cutoff - _day(official["period_end"])).days
            state, reason = (
                "single_source",
                "Documento oficial observado; sin contraste equivalente. No es validación económica.",
            )
            if official.get("ambiguous"):
                state, reason = (
                    "ambiguous",
                    "Hechos oficiales contradictorios para el mismo contexto.",
                )
            elif age > (185 if kind == "instant" else 550):
                state, reason = (
                    "stale",
                    "Observación antigua; investigación histórica disponible, no insumo vigente.",
                )
            elif provider:
                equal_period = provider["period_end"] == official["period_end"] and (
                    kind == "instant"
                    or provider["period_start"] == official["period_start"]
                )
                if provider["currency"] != official["currency"] or not equal_period:
                    state, reason = (
                        "not_comparable",
                        "Moneda, unidad o duración no equivalente; no se comparan importes.",
                    )
                else:
                    diff = abs(official["value"] - provider["value"])
                    threshold = TOLERANCE[metric] * max(
                        abs(official["value"]), abs(provider["value"])
                    )
                    # Both normalized values must agree on sign. No blanket abs on OCF/income.
                    state = "corroborated" if diff <= threshold else "discrepancy"
                    reason = (
                        "Proveedor coincide dentro de banda de revisión; no es otra fuente primaria independiente."
                        if state == "corroborated"
                        else "Residual fuera de banda; requiere investigar clasificación/perímetro, no decidir cuál fuente está equivocada."
                    )
        metrics[metric] = {
            "official": official,
            "provider": provider,
            "status": state,
            "reason": reason,
            "difference": diff,
            "relative_tolerance": TOLERANCE[metric],
            "tolerance_basis": "Acciones: igualdad exacta. Importes monetarios: solo error numérico relativo 1e-12; sin precisión documental no se presume una banda económica de aceptación.",
            "independent_primary_sources": 1 if official else 0,
            "valuation_eligibility": "not_assessed",
            "affects": impacts,
            "history": [
                r
                for i, r in enumerate(all_rows)
                if not any(
                    x["period_end"] == r["period_end"] for x in all_rows[i + 1 :]
                )
            ][-6:],
        }
    # Reuse the admitted P0 TTM window and preserve per-quarter source context.
    window = inputs.get("ttm_window", [])
    if valid_quarter_window(window):
        for metric, block in inputs.get("observed_ttm", {}).items():
            if metric not in SPECS or SPECS[metric][1] != "flow":
                continue
            periods = block.get("trimestres", [])
            if len(periods) != 4 or [p.get("q_end") for p in periods] != window:
                continue
            fresh, taxonomy = _fresh_quarters(
                facts, metric, currency, cutoff, window, block.get("concepto")
            )
            periods = [
                {
                    **p,
                    "input_sec_value": p.get("sec"),
                    "sec": fresh.get(p["q_end"], {}).get("val"),
                    "sec_context": fresh.get(p["q_end"]),
                }
                for p in periods
            ]
            contexts = [p.get("sec_context") or {} for p in periods]
            sec_ok = all(
                _number(p.get("sec")) is not None
                and c.get("unit") == currency
                and _day(c.get("filed"))
                and _day(c["filed"]) <= cutoff
                for p, c in zip(periods, contexts)
            )
            vendor_ok = all(_number(p.get("eodhd")) is not None for p in periods)
            # Vendor values come from the original same-currency admitted window, not synthetic inputs.
            official = None
            counterpart = None
            if sec_ok:
                value = sum(p["sec"] for p in periods)
                accn = contexts[-1].get("accn")
                official = {
                    "value": abs(value) if metric == "capex" else value,
                    "raw_value": value,
                    "period_type": "TTM (4 cierres fiscales)",
                    "period_start": None,
                    "period_end": window[-1],
                    "published_at": max(c["filed"] for c in contexts),
                    "currency": currency,
                    "unit": currency,
                    "concept": contexts[-1].get("concepto"),
                    "source": "SEC EDGAR",
                    "taxonomy": taxonomy,
                    "document_url": (
                        f"https://www.sec.gov/Archives/edgar/data/{int(facts['cik'])}/{accn.replace('-','')}/"
                        if accn and facts.get("cik")
                        else None
                    ),
                }
            if vendor_ok:
                value = sum(p["eodhd"] for p in periods)
                counterpart = {
                    "value": abs(value) if metric == "capex" else value,
                    "raw_value": value,
                    "period_type": "TTM (ventana admitida P0)",
                    "period_end": window[-1],
                    "currency": currency,
                    "unit": currency,
                    "source": "EODHD",
                    "concept": SPECS[metric][3],
                    "published_at": None,
                }
            delta = (
                abs(official["value"] - counterpart["value"])
                if official and counterpart
                else None
            )
            status = (
                "single_source"
                if official
                else "provider_only" if counterpart else "missing"
            )
            reason = "Misma ventana de cuatro cierres admitida por P0; fechas/conceptos por trimestre conservados. No certifica el modelo."
            if delta is not None:
                status = (
                    "corroborated"
                    if delta
                    <= TOLERANCE[metric]
                    * max(abs(official["value"]), abs(counterpart["value"]))
                    else "discrepancy"
                )
                if status == "discrepancy":
                    reason = "Residual TTM por investigar: puede responder a definición/clasificación, no se declara qué fuente es incorrecta."
            if (cutoff - _day(window[-1])).days > 185:
                status = "stale"
            metrics[metric + "_ttm"] = {
                "official": official,
                "provider": counterpart,
                "status": status,
                "reason": reason,
                "difference": delta,
                "relative_tolerance": TOLERANCE[metric],
                "tolerance_basis": metrics[metric]["tolerance_basis"],
                "independent_primary_sources": 1 if official else 0,
                "valuation_eligibility": "not_assessed",
                "affects": SPECS[metric][4],
                "history": [],
                "quarters": periods,
            }
            if official:
                used = _number(block.get("ttm"))
                if metric == "capex" and used is not None:
                    used = abs(used)
                state = (
                    "discrepancy"
                    if used is not None
                    and not math.isclose(
                        used, official["value"], rel_tol=TOLERANCE[metric], abs_tol=0
                    )
                    else "observed"
                )
                if (cutoff - _day(window[-1])).days > 185:
                    state = "stale"
                checks.append(
                    {
                        "metric": metric + "_ttm",
                        "period_end": window[-1],
                        "used_value": used,
                        "official_value": official["value"],
                        "status": state,
                        "affects": SPECS[metric][4],
                        "blocking": state in ("discrepancy", "stale"),
                    }
                )
    derived = {}
    for name, left, right, formula, ratio in [
        ("fcf_annual", "ocf", "capex", "OCF − CAPEX (salidas)", False),
        ("fcf_ttm", "ocf_ttm", "capex_ttm", "OCF TTM − CAPEX TTM (salidas)", False),
        ("gross_margin", "gross_profit", "revenue", "Utilidad bruta / ingresos", True),
        (
            "operating_margin",
            "operating_income",
            "revenue",
            "EBIT operativo / ingresos",
            True,
        ),
        ("net_margin", "net_income", "revenue", "Utilidad neta / ingresos", True),
    ]:
        a, b = metrics.get(left, {}).get("official"), metrics.get(right, {}).get(
            "official"
        )
        comparable = (
            a
            and b
            and all(
                a.get(k) == b.get(k)
                for k in ("period_start", "period_end", "period_type", "unit")
            )
        )
        blocked = any(
            metrics.get(k, {}).get("status") in ("ambiguous", "missing")
            for k in (left, right)
        )
        value = (
            (
                a["value"] / b["value"]
                if ratio and b["value"] != 0
                else a["value"] - b["value"] if not ratio else None
            )
            if comparable and not blocked
            else None
        )
        derived[name] = {
            "value": value,
            "unit": "ratio" if ratio else currency,
            "formula": formula,
            "period_end": a["period_end"] if comparable else None,
            "inputs": [left, right],
            "status": (
                "derived_official_history" if value is not None else "unavailable"
            ),
            "note": (
                "Derivación histórica, no FCFF ni validación del modelo."
                if not ratio
                else "Solo numerador/denominador del mismo período y unidad."
            ),
        }
    # A balance discrepancy not used by this calculation does not invalidate unrelated research/metrics.
    for check in checks:
        if check["metric"] in metrics:
            metrics[check["metric"]]["valuation_eligibility"] = (
                "blocked"
                if check["blocking"]
                else (
                    "input_checked_not_methodology"
                    if check["status"] == "observed"
                    else "not_verified"
                )
            )
    blocking = [c for c in checks if c["blocking"]]
    return {
        "schema_version": "financial-quality-v1",
        "ticker": ticker,
        "generated_at": cutoff.isoformat(),
        "currency": currency,
        "metrics": metrics,
        "derived_metrics": derived,
        "valuation_input_checks": checks,
        "valuation_blocked": bool(blocking),
        "blocking_reasons": [
            f"{c['metric']}: {c['status']} ({c['period_end']})" for c in blocking
        ],
        "limitations": [
            "TTM contrastado solo cuando existe la ventana admitida y contexto por trimestre; usa controles P0, sin certificar la metodología.",
            "Caja excluye inversiones/restricciones; deuda y leases solo se muestran si hay un total explícito. Conciliación detallada pendiente.",
            "Acciones básicas/diluidas ponderadas no sustituyen acciones vigentes de valoración; dilución económica y WACC siguen pendientes.",
        ],
    }
