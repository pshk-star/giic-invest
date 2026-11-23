"""Source-linked balance, cash-flow, capital and DCF ledger. No production side effects.

Every subtotal names its scope. Unresolved definitions remain visible; observed ROIC
is never clamped and historical weighted diluted shares never become market-cap shares.
"""

from __future__ import annotations
import math
import json
from datetime import date, timedelta
from app.research.statement_sources import pick, FLOW_FIELDS
from app.research.financial_reconciliation import _day
from app.research import valuation_engine as engine
from app.research.valuation_explanation import (
    equity_bridge_controls,
    financing_diagnostic,
)

LABELS = {
    "revenue": "Ingresos",
    "ebit": "Resultado operativo (EBIT)",
    "net_income": "Utilidad neta",
    "ocf": "Flujo operativo",
    "capex": "CAPEX en efectivo",
    "dna": "Depreciación y amortización",
    "tax": "Impuesto sobre beneficios",
    "pretax": "Beneficio antes de impuestos",
    "tax_rate": "Tasa efectiva reportada",
    "nopat": "NOPAT con tasa efectiva (proxy)",
    "financial_debt": "Deuda financiera identificada",
    "cash": "Caja y equivalentes",
    "leases_finance": "Arrendamientos financieros",
    "leases_operating": "Arrendamientos operativos",
    "ic": "Capital invertido: financiación, menos caja e inversiones",
    "nwc_core": "NWC core: cobrar + inventario − pagar",
    "nwc_proxy": "Capital de trabajo no monetario (proxy amplio)",
    "delta_nwc": "Cambio en NWC proxy",
    "fcf": "FCF = CFO − CAPEX",
    "fcff": "FCFF contable con NWC proxy",
    "fcff_cashflow": "FCFF desde CFO e interés después de impuestos (proxy)",
    "fcfe": "FCFE desde CFO y financiación identificada",
    "roic": "ROIC sobre capital medio (sin truncado)",
    "roiic": "ROIIC observado (sin truncado)",
    "net_borrowing": "Emisión de deuda menos reembolsos identificados",
    "interest_after_tax": "Interés después de impuestos (proxy)",
    "cashflow_residual": "Residual FCFF contable vs puente desde CFO",
    "reinvestment": "Reinversión: CAPEX − D&A + ΔNWC proxy",
}


def metric(
    value=None,
    *,
    definition="",
    unit=None,
    start=None,
    end=None,
    quality="missing",
    inputs=None,
    sources=None,
    notes=None,
):
    if value is not None and not math.isfinite(value):
        raise ValueError("non-finite financial result")
    return {
        "value": value,
        "definition": definition,
        "unit": unit,
        "currency": None if unit in ("shares", "ratio") else unit,
        "period_start": start,
        "period_end": end,
        "quality": quality,
        "inputs": inputs or [],
        "sources": sources or [],
        "notes": notes or [],
    }


def reported(obs, ccy, definition=None):
    if not obs:
        return metric(unit=ccy, definition=definition or "Dato no disponible")
    return {
        **obs,
        "definition": definition or obs.get("definition", obs["metric"]),
        "quality": obs.get("quality", "reported"),
        "sources": [obs["source"]],
        "inputs": obs.get("inputs", []),
        "notes": obs.get("notes", [])
        + (
            [
                "Se concilian hechos redondeados del mismo período: se conserva el de mayor precisión documental; los intervalos declarados se solapan."
            ]
            if obs.get("rounding_reconciliation")
            else []
        ),
    }


def derive(
    name, formula, values, fn, ccy, *, start=None, end=None, estimated=False, notes=None
):
    missing = [k for k, v in values.items() if v is None or v.get("value") is None]
    sources = [s for v in values.values() if v for s in v.get("sources", [])]
    sources = list(
        {json.dumps(source, sort_keys=True): source for source in sources}.values()
    )
    quality = (
        "estimated"
        if estimated
        or any(v and v.get("quality") == "estimated" for v in values.values())
        else "derived"
    )
    result = None if missing else fn(**{k: v["value"] for k, v in values.items()})
    result_metric = metric(
        result,
        definition=formula,
        unit=ccy,
        start=start,
        end=end,
        quality="missing" if result is None else quality,
        inputs=list(values),
        sources=sources,
        notes=(notes or []) + (["Faltan: " + ", ".join(missing)] if missing else []),
    )

    result_metric["input_values"] = {
        k: {
            "value": v.get("value"),
            "unit": v.get("unit"),
            "period_start": v.get("period_start"),
            "period_end": v.get("period_end"),
        }
        for k, v in values.items()
        if v
    }
    return result_metric


def balance(observations, end, ccy):
    keys = [
        "assets",
        "liabilities",
        "equity_total",
        "equity_parent",
        "equity_common",
        "preferred_equity",
        "mezzanine_equity",
        "nci",
        "cash",
        "investments_current",
        "investments_debt_current",
        "investments_equity_current",
        "investments_nonmarketable",
        "debt_total",
        "debt_face_disclosed",
        "debt_discount_costs",
        "debt_current",
        "debt_noncurrent",
        "lt_debt_current",
        "short_borrowings",
        "finance_leases",
        "leases_ifrs_total",
        "finance_leases_current",
        "finance_leases_noncurrent",
        "operating_leases_current",
        "operating_leases_noncurrent",
        "current_assets",
        "current_liabilities",
        "receivables",
        "inventory",
        "payables",
    ]
    m = {k: reported(pick(observations, k, end=end, instant=True), ccy) for k in keys}
    if m["debt_total"]["value"] is not None:
        m["financial_debt"] = m["debt_total"]
        debt_scope = "total_reported"
    elif m["debt_current"]["value"] is not None:
        m["financial_debt"] = derive(
            "financial_debt",
            "Deuda corriente + deuda no corriente",
            {"current": m["debt_current"], "noncurrent": m["debt_noncurrent"]},
            lambda current, noncurrent: current + noncurrent,
            ccy,
            end=end,
        )
        debt_scope = (
            "current_plus_noncurrent; inspect lease inclusion in source definitions"
        )
    else:
        # This is explicitly an LT-debt subtotal. Missing CP/other borrowing is never silently zero.
        m["financial_debt"] = derive(
            "financial_debt",
            "Subtotal de deuda de largo plazo, incluida su parte corriente",
            {"current": m["lt_debt_current"], "noncurrent": m["debt_noncurrent"]},
            lambda current, noncurrent: current + noncurrent,
            ccy,
            end=end,
            estimated=True,
            notes=["No certifica ausencia de otra deuda a corto plazo."],
        )
        debt_scope = "long_term_subtotal_not_a_complete_total"
    # A printed bonds line is a disclosed subtotal, not proof of all non-current borrowing.
    if any(
        "Bonds Payable" in str(src.get("label", ""))
        for src in m["debt_noncurrent"].get("sources", [])
    ):
        debt_scope = "identified_bonds_and_current_portions_not_complete_borrowings"
        m["financial_debt"]["quality"] = "estimated"
        m["financial_debt"]["notes"].append(
            "El documento resumido no acredita ausencia de otros préstamos no corrientes."
        )
    m["debt_carrying_reconstructed"] = derive(
        "debt_carrying_reconstructed",
        "Valor nominal de deuda de largo plazo − descuento y costos de emisión no amortizados",
        {"face": m["debt_face_disclosed"], "costs": m["debt_discount_costs"]},
        lambda face, costs: face - costs,
        ccy,
        end=end,
        notes=[
            "Conciliación nominal/contable de deuda de largo plazo; no acredita ausencia de otros préstamos a corto plazo."
        ],
    )
    m["debt_book_residual"] = derive(
        "debt_book_residual",
        "Subtotal de deuda del balance − deuda reconstruida de la nota",
        {"balance": m["financial_debt"], "note": m["debt_carrying_reconstructed"]},
        lambda balance, note: balance - note,
        ccy,
        end=end,
    )
    if m["finance_leases"]["value"] is not None:
        m["leases_finance"] = m["finance_leases"]
    else:
        m["leases_finance"] = derive(
            "leases_finance",
            "Lease financiero corriente + no corriente",
            {
                "current": m["finance_leases_current"],
                "noncurrent": m["finance_leases_noncurrent"],
            },
            lambda current, noncurrent: current + noncurrent,
            ccy,
            end=end,
        )
    m["leases_operating"] = derive(
        "leases_operating",
        "Lease operativo corriente + no corriente",
        {
            "current": m["operating_leases_current"],
            "noncurrent": m["operating_leases_noncurrent"],
        },
        lambda current, noncurrent: current + noncurrent,
        ccy,
        end=end,
    )
    m["net_debt_identified"] = derive(
        "net_debt_identified",
        "Deuda identificada − caja (inversiones separadas)",
        {"debt": m["financial_debt"], "cash": m["cash"]},
        lambda debt, cash: debt - cash,
        ccy,
        end=end,
    )
    m["ic"] = derive(
        "ic",
        "Equity total + deuda identificada − caja − inversiones corrientes",
        {
            "equity": m["equity_total"],
            "debt": m["financial_debt"],
            "cash": m["cash"],
            "investments": m["investments_current"],
        },
        lambda equity, debt, cash, investments: equity + debt - cash - investments,
        ccy,
        end=end,
        estimated=True,
        notes=[
            "Política: toda caja/inversión corriente se excluye del capital operativo. No estima caja operativa mínima. Leases operativos expensados, no añadidos a deuda."
        ],
    )
    m["nwc_core"] = derive(
        "nwc_core",
        "Cuentas por cobrar + inventario − cuentas por pagar",
        {
            "receivables": m["receivables"],
            "inventory": m["inventory"],
            "payables": m["payables"],
        },
        lambda receivables, inventory, payables: receivables + inventory - payables,
        ccy,
        end=end,
        notes=[
            "Vista core; no incluye otros activos/pasivos operativos. No sustituye el NWC completo."
        ],
    )
    m["nwc_proxy"] = derive(
        "nwc_proxy",
        "Activos corrientes − caja − inversiones − pasivos corrientes + deuda corriente",
        {
            "assets": m["current_assets"],
            "cash": m["cash"],
            "investments": m["investments_current"],
            "liabilities": m["current_liabilities"],
            "debt": m["debt_current"],
        },
        lambda assets, cash, investments, liabilities, debt: assets
        - cash
        - investments
        - liabilities
        + debt,
        ccy,
        end=end,
        estimated=True,
        notes=[
            "Incluye impuestos/otros componentes no reclasificados; no se denomina NWC operativo verificado. M&A, FX y reclasificaciones pueden distorsionar el cambio."
        ],
    )
    residual = derive(
        "balance_residual",
        "Activos − pasivos − equity total",
        {
            "assets": m["assets"],
            "liabilities": m["liabilities"],
            "equity": m["equity_total"],
        },
        lambda assets, liabilities, equity: assets - liabilities - equity,
        ccy,
        end=end,
    )
    if m["mezzanine_equity"]["value"] is not None:
        residual=derive("balance_residual","Activos − pasivos − equity permanente − mezzanine explícito",
            {"assets":m["assets"],"liabilities":m["liabilities"],"equity":m["equity_total"],"mezzanine":m["mezzanine_equity"]},
            lambda assets,liabilities,equity,mezzanine:assets-liabilities-equity-mezzanine,ccy,end=end)
    rounding = sum(
        (m[k].get("precision") or 0) / 2
        for k in ["assets", "liabilities", "equity_total"]
    )
    tol = max(rounding, 1e-12 * abs(m["assets"]["value"] or 0))
    return {
        "period_end": end,
        "metrics": m,
        "debt_scope": debt_scope,
        "balance_check": {
            "residual": residual["value"],
            "tolerance": tol,
            "passed": (
                None if residual["value"] is None else abs(residual["value"]) <= tol
            ),
            "definition": "Identidad con cifras originales; tolerancia solo de precisión documental/numeración.",
        },
    }


def flows_at(observations, start, end, ccy):
    return {
        k: reported(
            pick(observations, k, start=start, end=end),
            "shares" if k.startswith("shares") else ccy,
        )
        for k in FLOW_FIELDS
    }


def ttm_flows(observations, ccy, end):
    annual = pick(
        [o for o in observations if o["period_end"] <= end], "revenue", annual=True
    )
    if not annual:
        return None
    if annual["period_end"] == end:
        return {
            "start": annual["period_start"],
            "end": end,
            "method": "FY = TTM al cierre anual",
            "metrics": flows_at(observations, annual["period_start"], end, ccy),
        }
    current_start = (_day(annual["period_end"]) + timedelta(days=1)).isoformat()
    current = pick(observations, "revenue", start=current_start, end=end)
    if not current:
        return None
    candidates = [
        o
        for o in observations
        if o["metric"] == "revenue"
        and o["period_start"] == annual["period_start"]
        and abs(
            (
                (_day(o["period_end"]) - _day(o["period_start"])).days
                - (_day(end) - _day(current_start)).days
            )
        )
        <= 8
    ]
    prior = pick(candidates, "revenue")
    if not prior:
        return None
    start = (_day(prior["period_end"]) + timedelta(days=1)).isoformat()
    if not 330 <= (_day(end) - _day(start)).days <= 400:
        return None
    a = flows_at(observations, annual["period_start"], annual["period_end"], ccy)
    c = flows_at(observations, current_start, end, ccy)
    p = flows_at(observations, prior["period_start"], prior["period_end"], ccy)
    out = {}
    for k in FLOW_FIELDS:
        unit = "shares" if k.startswith("shares") else ccy
        if k.startswith("shares"):
            days = lambda x, y: (_day(y) - _day(x)).days + 1
            da, dc, dp, dt = (
                days(annual["period_start"], annual["period_end"]),
                days(current_start, end),
                days(prior["period_start"], prior["period_end"]),
                days(start, end),
            )
            vals = [v["value"] for v in [a[k], c[k], p[k]] if v["value"] is not None]
            if vals and min(vals) > 0 and max(vals) / min(vals) > 3:
                out[k] = metric(
                    unit="shares",
                    definition="Promedio diluido TTM no reconstruible: revisar split/base",
                    end=end,
                )
                continue
            fn = (
                lambda annual, current, previous: (
                    annual * da + current * dc - previous * dp
                )
                / dt
            )
            formula = "Promedio ponderado por días: FY + YTD actual − YTD previo; no suma de promedios"
        else:
            fn = lambda annual, current, previous: annual + current - previous
            formula = "FY + YTD actual − YTD previo (misma moneda y ejercicio fiscal)"
        out[k] = derive(
            k,
            formula,
            {"annual": a[k], "current": c[k], "previous": p[k]},
            fn,
            unit,
            start=start,
            end=end,
        )
    return {
        "start": start,
        "end": end,
        "method": "FY + YTD actual − YTD previo",
        "metrics": out,
        "source_periods": {
            "annual": [annual["period_start"], annual["period_end"]],
            "current": [current_start, end],
            "previous": [prior["period_start"], prior["period_end"]],
        },
    }


def operating_period(observations, period, ccy):
    m = dict(period["metrics"])
    start, end = period["start"], period["end"]
    b = balance(observations, end, ccy)
    # Exact opening balance; if absent, flag rather than substitute an unrelated FY.
    begin_end = (_day(start) - timedelta(days=1)).isoformat()
    begin = balance(observations, begin_end, ccy)
    if not any(v["value"] is not None for v in begin["metrics"].values()):
        # Fiscal 52/53-week comparatives are identified explicitly and never silently picked by year.
        options = sorted(
            {
                o["period_end"]
                for o in observations
                if o["metric"] == "assets"
                and not o["period_start"]
                and abs((_day(o["period_end"]) - _day(begin_end)).days) <= 8
            }
        )
        if options:
            begin = balance(
                observations,
                min(options, key=lambda e: abs((_day(e) - _day(begin_end)).days)),
                ccy,
            )
    m["cash_change"] = derive(
        "cash_change",
        "Caja final − caja inicial",
        {"closing": b["metrics"]["cash"], "opening": begin["metrics"]["cash"]},
        lambda closing, opening: closing - opening,
        ccy,
        start=start,
        end=end,
    )
    m["cash_bridge"] = derive(
        "cash_bridge",
        "CFO + flujo inversor + flujo de financiación + efecto FX",
        {"ocf": m["ocf"], "cfi": m["cfi"], "cff": m["cff"], "fx": m["fx_cash"]},
        lambda ocf, cfi, cff, fx: ocf + cfi + cff + fx,
        ccy,
        start=start,
        end=end,
    )
    m["cash_bridge_residual"] = derive(
        "cash_bridge_residual",
        "Δcaja del balance − puente de flujos reportados",
        {"balance": m["cash_change"], "flows": m["cash_bridge"]},
        lambda balance, flows: balance - flows,
        ccy,
        start=start,
        end=end,
        notes=[
            "Comparar alcance de caja restringida y adquisiciones. Un residual no se fuerza a cero ni certifica el estado de caja."
        ],
    )
    m["tax_rate"] = derive(
        "tax_rate",
        "Gasto fiscal / beneficio antes de impuestos",
        {"tax": m["tax"], "pretax": m["pretax"]},
        lambda tax, pretax: tax / pretax if pretax != 0 else None,
        "ratio",
        start=start,
        end=end,
    )
    # derive does not coerce an unavailable operating tax allocation to a normative rate.
    rate = m["tax_rate"]["value"]
    if rate is not None and not 0 <= rate <= 1:
        m["tax_rate"]["notes"].append(
            "Tasa fuera de [0,1]: requiere normalización fiscal; se conserva observación."
        )
    m["nopat"] = derive(
        "nopat",
        "EBIT × (1 − tasa efectiva reportada)",
        {"ebit": m["ebit"], "tax_rate": m["tax_rate"]},
        lambda ebit, tax_rate: ebit * (1 - tax_rate),
        ccy,
        start=start,
        end=end,
        estimated=True,
        notes=[
            "Proxy: impuesto reportado incluye efectos no operativos/discretos. No se afirma impuesto operativo normalizado."
        ],
    )
    m["fcf"] = derive(
        "fcf",
        "CFO − CAPEX en efectivo",
        {"cfo": m["ocf"], "capex": m["capex"]},
        lambda cfo, capex: cfo - capex,
        ccy,
        start=start,
        end=end,
    )
    m["delta_nwc"] = derive(
        "delta_nwc",
        "NWC proxy final − NWC proxy inicial",
        {
            "closing": b["metrics"]["nwc_proxy"],
            "opening": begin["metrics"]["nwc_proxy"],
        },
        lambda closing, opening: closing - opening,
        ccy,
        start=start,
        end=end,
        estimated=True,
    )
    m["reinvestment"] = derive(
        "reinvestment",
        "CAPEX − D&A + ΔNWC proxy",
        {"capex": m["capex"], "dna": m["dna"], "delta": m["delta_nwc"]},
        lambda capex, dna, delta: capex - dna + delta,
        ccy,
        start=start,
        end=end,
        estimated=True,
    )
    m["fcff"] = derive(
        "fcff",
        "NOPAT + D&A − CAPEX − ΔNWC proxy",
        {
            "nopat": m["nopat"],
            "dna": m["dna"],
            "capex": m["capex"],
            "delta_nwc": m["delta_nwc"],
        },
        lambda nopat, dna, capex, delta_nwc: nopat + dna - capex - delta_nwc,
        ccy,
        start=start,
        end=end,
        estimated=True,
    )
    m["average_ic"] = derive(
        "average_ic",
        "(IC inicial + IC final) / 2",
        {"opening": begin["metrics"]["ic"], "closing": b["metrics"]["ic"]},
        lambda opening, closing: (opening + closing) / 2,
        ccy,
        start=start,
        end=end,
        estimated=True,
    )
    m["roic"] = derive(
        "roic",
        "NOPAT del período / capital invertido medio, sin floor/cap; no anualizado",
        {"nopat": m["nopat"], "capital": m["average_ic"]},
        lambda nopat, capital: nopat / capital if capital > 0 else None,
        "ratio",
        start=start,
        end=end,
        estimated=True,
    )
    m["interest_after_tax"] = derive(
        "interest_after_tax",
        "Gasto por interés × (1 − tasa efectiva); no Kd marginal",
        {"interest": m["interest_expense"], "tax_rate": m["tax_rate"]},
        lambda interest, tax_rate: interest * (1 - tax_rate),
        ccy,
        start=start,
        end=end,
        estimated=True,
    )
    m["fcff_cashflow"] = derive(
        "fcff_cashflow",
        "CFO − CAPEX + interés después de impuestos",
        {"fcf": m["fcf"], "interest": m["interest_after_tax"]},
        lambda fcf, interest: fcf + interest,
        ccy,
        start=start,
        end=end,
        estimated=True,
        notes=[
            "Solo comparable tras clasificar intereses pagados en CFO. IFRS puede clasificarlos en financiación."
        ],
    )
    m["net_borrowing"] = derive(
        "net_borrowing",
        "Deuda emitida − principal reembolsado identificado",
        {"issued": m["debt_issued"], "repaid": m["debt_repaid"]},
        lambda issued, repaid: issued - repaid,
        ccy,
        start=start,
        end=end,
        notes=[
            "Ver categorías de deuda a corto plazo y leases; sin un componente no se presupone cero."
        ],
    )
    m["fcfe"] = derive(
        "fcfe",
        "CFO − CAPEX + financiación neta identificada",
        {"fcf": m["fcf"], "financing": m["net_borrowing"]},
        lambda fcf, financing: fcf + financing,
        ccy,
        start=start,
        end=end,
        estimated=True,
    )
    m["cashflow_residual"] = derive(
        "cashflow_residual",
        "FCFF contable − FCFF desde CFO",
        {"accounting": m["fcff"], "cashflow": m["fcff_cashflow"]},
        lambda accounting, cashflow: accounting - cashflow,
        ccy,
        start=start,
        end=end,
        notes=[
            "Residual no forzado a cero: SBC, impuestos, M&A, FX, otros no monetarios y clasificación de NWC requieren conciliación."
        ],
    )
    m["cashflow_adjustments_unallocated"] = derive(
        "cashflow_adjustments_unallocated",
        "CFO − utilidad neta − D&A",
        {"ocf": m["ocf"], "net_income": m["net_income"], "dna": m["dna"]},
        lambda ocf, net_income, dna: ocf - net_income - dna,
        ccy,
        start=start,
        end=end,
        notes=["Incluye NWC y otros ajustes. No se etiqueta como ΔNWC operativo."],
    )
    return {
        **period,
        "metrics": m,
        "opening_balance_date": begin["period_end"],
        "closing_balance_date": b["period_end"],
        "capital_opening": begin["metrics"]["ic"],
        "capital_closing": b["metrics"]["ic"],
    }


def approved_assumptions(ticker, ccy):
    # Same baseline constants as the audited motor; this is provenance, not new economic calibration.
    return {
        "risk_free": engine.RF.get(ccy),
        "erp": engine.ERP.get(ccy),
        "beta": engine.BETA.get(ticker, engine.BETA_DEFAULT),
        "kd_pre_tax": engine.RF.get(ccy, 0) + 0.01 if ccy in engine.RF else None,
        "fx_to_usd": engine.FX_TO_USD.get(ccy),
        "terminal_growth": (
            min(engine.RF[ccy], engine.GDP_NOMINAL_LT[ccy])
            if ccy in engine.RF
            else None
        ),
        "roiic_initial": engine.ROIIC_DEFAULT,
        "horizon": engine.YEARS,
        "params_date": engine.PARAMS_DATE,
        "source": "Parámetros manuales heredados de valuation_engine.py (SHA P0 69819ae); no fuentes de mercado verificadas hoy.",
        "source_url": "https://github.com/pshk-star/giic-invest/blob/69819ae3cca1ecebe9a3708568de86ee8a556586/backend/app/research/valuation_engine.py",
        "methodology_validated": False,
    }


def valuation(observations, b, period, ccy, ticker, quote, adr, assumptions, as_of):
    result = {
        "status": "blocked",
        "actionable": False,
        "methodology_validated": False,
        "assumptions": assumptions,
        "wacc": {},
        "projection": [],
        "enterprise_value": None,
        "equity_value": None,
        "fair_value_per_listed_unit_usd": None,
        "blocking_reasons": [],
        "bridge_controls": equity_bridge_controls(b),
        "financing_diagnostic": None,
        "limitations": [
            "DCF indicativo; supuestos de crecimiento/ROIIC y costes de capital no validados económicamente.",
            "Leases operativos: gasto operativo, sin segunda deducción automática en EV. Financiados se muestran aparte; verificar inclusión en deuda.",
            "Denominador por título: acciones vigentes; diluidas ponderadas son una medida de EPS, no una cantidad vigente.",
            "SBC/dilución futura, caja operativa y otros derechos sobre equity requieren políticas económicas adicionales.",
        ],
    }
    method, appropriate, method_reason = engine._select_method(ticker)
    result["method"] = method
    if not appropriate:
        result["blocking_reasons"].append(method_reason)
        return result
    if not isinstance(adr, (float, int)) or not math.isfinite(adr) or adr <= 0:
        result["blocking_reasons"].append("Ratio de ordinarias por título inválido")
        return result
    adr_document = pick(observations, "adr_ratio", instant=True)
    if adr_document and adr_document["value"] != adr:
        result["blocking_reasons"].append("Ratio ADR difiere del documento oficial")
        return result
    sh = pick(observations, "shares_outstanding", instant=True)
    if (
        sh
        and sh.get("source", {}).get("class_coverage")
        and sh["source"].get("economic_rights_verified") is not True
    ):
        result["blocking_reasons"].append(
            "Cantidad por clases conciliada; equivalencia económica de clases para aplicar un único precio todavía no acreditada"
        )
    result["shares_outstanding"] = reported(sh, "shares")
    result["listed_unit_ratio"] = adr
    m = (period or {}).get("metrics", {})
    bm = b["metrics"]
    required = {
        k: m.get(k, {}).get("value") for k in ["revenue", "ebit", "nopat", "tax_rate"]
    }
    required.update({k: bm[k]["value"] for k in ["financial_debt", "cash", "ic"]})
    required["shares_outstanding"] = sh.get("value") if sh else None
    missing = [k for k, v in required.items() if v is None]
    if missing:
        result["blocking_reasons"].append(
            "Faltan inputs para DCF: " + ", ".join(missing)
        )
    if not period:
        result["blocking_reasons"].append("No hay TTM común reconstruible")
    if b["balance_check"]["passed"] is not True:
        result["blocking_reasons"].append("Identidad del balance no verificada")
    if (_day(as_of) - _day(b["period_end"])).days > 185:
        result["blocking_reasons"].append("Balance antiguo")
    if not b["debt_scope"].startswith(("total_reported", "current_plus_noncurrent")):
        result["blocking_reasons"].append(
            "Alcance de deuda incompleto; no se calcula WACC con un subtotal como deuda total"
        )
    if sh and (_day(as_of) - _day(sh["period_end"])).days > 185:
        result["blocking_reasons"].append("Cantidad vigente de acciones antigua")
    px = (quote or {}).get("price_usd")
    pxdate = _day((quote or {}).get("as_of"))
    if (
        not isinstance(px, (int, float))
        or not math.isfinite(px)
        or px <= 0
        or not pxdate
        or not 0 <= (_day(as_of) - pxdate).days <= 7
    ):
        result["blocking_reasons"].append("Precio USD ausente/no vigente")
    if any(
        assumptions.get(k) is None or not math.isfinite(assumptions[k])
        for k in [
            "risk_free",
            "erp",
            "beta",
            "kd_pre_tax",
            "fx_to_usd",
            "terminal_growth",
            "roiic_initial",
        ]
    ):
        result["blocking_reasons"].append("Parámetros de descuento ausentes/no finitos")
    result["wacc"] = {
        "risk_free": assumptions.get("risk_free"),
        "erp": assumptions.get("erp"),
        "beta": assumptions.get("beta"),
        "kd_pre_tax": assumptions.get("kd_pre_tax"),
        "ke": (
            assumptions.get("risk_free", 0)
            + assumptions.get("beta", 0) * assumptions.get("erp", 0)
            if all(assumptions.get(k) is not None for k in ["risk_free", "beta", "erp"])
            else None
        ),
        "equity_weight": None,
        "debt_weight": None,
        "value": None,
        "source": assumptions.get("source"),
        "source_url": assumptions.get("source_url"),
        "params_date": assumptions.get("params_date"),
    }
    if result["blocking_reasons"]:
        return result
    if (
        required["revenue"] <= 0
        or required["shares_outstanding"] <= 0
        or required["ic"] <= 0
        or not 0 <= required["tax_rate"] <= 1
        or required["nopat"] <= 0
    ):
        result["blocking_reasons"].append(
            "Base no admisible: capital/acciones/NOPAT/tasa; requiere modelo dedicado"
        )
        return result
    fx = assumptions["fx_to_usd"]
    if fx <= 0 or assumptions["roiic_initial"] <= 0:
        result["blocking_reasons"].append("FX inválido")
        return result
    market = px * required["shares_outstanding"] / adr / fx
    debt = required["financial_debt"]
    total = market + debt
    if debt < 0 or total <= 0:
        result["blocking_reasons"].append("Estructura de capital inválida")
        return result
    we, wd = market / total, debt / total
    t = required["tax_rate"]
    ke = assumptions["risk_free"] + assumptions["beta"] * assumptions["erp"]
    kd = assumptions["kd_pre_tax"] * (1 - t)
    wacc = we * ke + wd * kd
    result["wacc"] = {
        "value": wacc,
        "ke": ke,
        "kd_pre_tax": assumptions["kd_pre_tax"],
        "kd_after_tax": kd,
        "tax_shield_proxy": t,
        "risk_free": assumptions["risk_free"],
        "beta": assumptions["beta"],
        "erp": assumptions["erp"],
        "equity_weight": we,
        "debt_weight": wd,
        "market_cap_reporting_currency": market,
        "debt_reporting_currency": debt,
        "currency": ccy,
        "quote": quote,
        "fx_to_usd": fx,
        "source": assumptions["source"],
        "historical_interest_over_debt": (
            m["interest_expense"]["value"] / debt
            if debt and m.get("interest_expense", {}).get("value") is not None
            else None
        ),
    }
    gt = assumptions["terminal_growth"]
    if wacc <= gt:
        result["blocking_reasons"].append("WACC no supera crecimiento terminal")
        return result
    annuals = []
    for end in sorted(
        {
            o["period_end"]
            for o in observations
            if o["metric"] == "revenue"
            and o["period_start"]
            and 330 <= (_day(o["period_end"]) - _day(o["period_start"])).days <= 400
        }
    ):
        obs = pick(observations, "revenue", end=end, annual=True)
        if obs and obs["value"] is not None:
            annuals.append(obs)
    annuals = annuals[-6:]
    if len(annuals) < 2 or annuals[0]["value"] <= 0 or annuals[-1]["value"] <= 0:
        result["blocking_reasons"].append(
            "Historia insuficiente para crecimiento explícito"
        )
        return result
    years = (
        _day(annuals[-1]["period_end"]) - _day(annuals[0]["period_end"])
    ).days / 365.25
    g1 = engine._clamp(
        (annuals[-1]["value"] / annuals[0]["value"]) ** (1 / years) - 1,
        engine.G1_MIN,
        engine.G1_MAX,
    )
    n = engine.NormInputs(
        ticker,
        ccy,
        required["revenue"],
        required["ebit"] / required["revenue"],
        t,
        g1,
        gt,
        required["ic"],
        required["nopat"] / required["ic"],
        debt - required["cash"],
        required["shares_outstanding"],
        None,
        assumptions["beta"],
        kd,
        we,
        wd,
        required["nopat"],
    )
    pv, tv, fcff0, reinvest = engine._project_fcff(
        n, wacc, roiic0=assumptions["roiic_initial"]
    )
    ev = pv + tv
    invest = bm["investments_current"]["value"]
    nci = bm["nci"]["value"]
    eq = ev - debt + required["cash"]
    # Investments and minority adjustments remain explicit. Missing does not become zero.
    bridge_complete = all(c["passed"] for c in result["bridge_controls"])
    if invest is not None:
        eq += invest
    if nci is not None:
        eq -= nci
    result.update(
        status="indicative" if bridge_complete else "partial_equity_bridge",
        enterprise_value=ev,
        equity_value=eq if bridge_complete else None,
        equity_before_unverified_adjustments=eq,
        fair_value_per_listed_unit_usd=(
            eq / required["shares_outstanding"] * adr * fx if bridge_complete else None
        ),
        bridge={
            "enterprise_value": ev,
            "debt_subtracted": debt,
            "cash_added": required["cash"],
            "investments_added": invest,
            "noncontrolling_subtracted": nci,
            "finance_leases_disclosed": bm["leases_finance"]["value"],
            "lease_inclusion_in_debt": "requires source classification; not automatically added again",
            "complete": bridge_complete,
        },
        explicit_pv=pv,
        terminal_pv=tv,
        terminal_weight=tv / ev if ev else None,
        growth_initial=g1,
        growth_terminal=gt,
        fcff_initial_projected=fcff0,
        reinvestment_rate_initial=reinvest,
        shares_date=sh["period_end"],
        denominator_policy="Última cantidad ordinaria vigente conocida; no es promedio diluido ni modelo de dilución futura",
    )
    if not bridge_complete:
        result["blocking_reasons"].extend(
            c["reason"] for c in result["bridge_controls"] if not c["passed"]
        )
    nopat = required["nopat"]
    r0 = assumptions["roiic_initial"]
    rt = engine._clamp(2 * wacc, 0.10, 0.18)
    for year in range(1, engine.YEARS + 1):
        g = g1 + (gt - g1) * (year - 1) / (engine.YEARS - 1)
        ri = r0 + (rt - r0) * (year - 1) / (engine.YEARS - 1)
        nopat *= 1 + g
        investment = nopat * g / ri
        fcff = nopat - investment
        result["projection"].append(
            {
                "year": year,
                "growth": g,
                "nopat": nopat,
                "roiic_assumed": ri,
                "reinvestment": investment,
                "fcff": fcff,
                "present_value": fcff / (1 + wacc) ** year,
            }
        )
    result["financing_diagnostic"] = financing_diagnostic(result["projection"])
    result["terminal"] = {
        "growth": gt,
        "roiic_assumed": rt,
        "nopat_next_year": nopat * (1 + gt),
        "fcff_next_year": nopat * (1 + gt) * (1 - gt / rt),
        "undiscounted_value": tv * (1 + wacc) ** engine.YEARS,
        "present_value": tv,
        "weight_in_ev": tv / ev if ev else None,
        "definition": "FCFF año n+1 / (WACC − g), descontado al presente; ROIIC terminal supuesto heredado",
    }
    return result


def build_financial_ledger(
    ticker,
    observations,
    ccy,
    *,
    as_of=None,
    quote=None,
    adr_ratio=1,
    assumptions=None,
    latest_report_end=None,
    history_years=6,
):
    as_of = as_of or date.today().isoformat()
    cutoff = _day(as_of)
    if cutoff is None:
        raise ValueError("invalid as_of")
    observations = [
        o
        for o in observations
        if _day(o.get("known_at"))
        and _day(o["known_at"]) <= cutoff
        and _day(o.get("period_end"))
        and _day(o["period_end"]) <= cutoff
    ]
    if any(o.get("unit") not in (ccy, "shares", "ratio") for o in observations):
        raise ValueError("mixed monetary units/currencies in financial ledger")
    balance_dates = sorted(
        {
            o["period_end"]
            for o in observations
            if o["metric"] == "assets" and o["period_start"] is None
        }
    )
    if not balance_dates:
        raise ValueError("no dated official balance")
    closing = balance(observations, balance_dates[-1], ccy)
    annual_ends = sorted(
        {
            o["period_end"]
            for o in observations
            if o["metric"] == "revenue"
            and o["period_start"]
            and 330 <= (_day(o["period_end"]) - _day(o["period_start"])).days <= 400
        }
    )[-history_years:]
    history = []
    for end in annual_ends:
        rev = pick(observations, "revenue", end=end, annual=True)
        history.append(
            operating_period(
                observations,
                {
                    "start": rev["period_start"],
                    "end": end,
                    "method": "FY",
                    "metrics": flows_at(observations, rev["period_start"], end, ccy),
                },
                ccy,
            )
        )
    latest = ttm_flows(observations, ccy, closing["period_end"])
    current = operating_period(observations, latest, ccy) if latest else None
    current_flows = [
        o
        for o in observations
        if o["metric"] == "revenue"
        and o["period_end"] == closing["period_end"]
        and o["period_start"]
    ]
    latest_reported = None
    if current_flows:
        starts = sorted({o["period_start"] for o in current_flows})
        start = starts[0]
        latest_reported = operating_period(
            observations,
            {
                "start": start,
                "end": closing["period_end"],
                "method": "período reportado, no se anualiza",
                "metrics": flows_at(observations, start, closing["period_end"], ccy),
            },
            ccy,
        )
    for prev, now in zip(history, history[1:]):
        now["metrics"]["roiic"] = derive(
            "roiic",
            "ΔNOPAT / Δcapital invertido, sin truncado",
            {
                "nopat_now": now["metrics"]["nopat"],
                "nopat_before": prev["metrics"]["nopat"],
                "ic_now": now["capital_closing"],
                "ic_before": prev["capital_closing"],
            },
            lambda nopat_now, nopat_before, ic_now, ic_before: (
                (nopat_now - nopat_before) / (ic_now - ic_before)
                if ic_now != ic_before
                else None
            ),
            "ratio",
            start=prev["end"],
            end=now["end"],
            estimated=True,
            notes=[
                "No equivale a ROIIC sostenible futuro. M&A/FX/perímetro no ajustados."
            ],
        )
    assumptions = (
        assumptions if assumptions is not None else approved_assumptions(ticker, ccy)
    )
    val = valuation(
        observations,
        closing,
        current,
        ccy,
        ticker,
        quote,
        adr_ratio,
        assumptions,
        as_of,
    )
    if latest_report_end and closing["period_end"] < latest_report_end:
        val["blocking_reasons"].append("Existe un reporte más reciente no incorporado")
        val["status"] = "blocked"
        val["fair_value_per_listed_unit_usd"] = None
    shares = {
        "outstanding": reported(
            pick(observations, "shares_outstanding", instant=True), "shares"
        ),
        "weighted_diluted": (current or {})
        .get("metrics", {})
        .get(
            "shares_diluted",
            reported(pick(observations, "shares_diluted", annual=True), "shares"),
        ),
        "weighted_basic": (current or {})
        .get("metrics", {})
        .get(
            "shares_basic",
            reported(pick(observations, "shares_basic", annual=True), "shares"),
        ),
        "ordinary_per_listed_unit": adr_ratio,
        "ratio_evidence": reported(
            pick(observations, "adr_ratio", instant=True),
            "ratio",
            "Ordinarias por título; comparar metadatos del instrumento con documento original",
        ),
        "definition": "No se intercambian cantidades vigentes y promedios ponderados. ADR afecta título, no equity total.",
    }
    return {
        "schema_version": "financial-ledger-v1",
        "ticker": ticker,
        "as_of": as_of,
        "currency": ccy,
        "balance": closing,
        "ttm": current,
        "latest_reported": latest_reported,
        "annual_history": history,
        "shares": shares,
        "valuation": val,
        "labels": LABELS,
        "methodology_validated": False,
        "actionable": False,
        "source_count": len(
            {o["source"].get("sha256") or o["source"].get("url") for o in observations}
        ),
        "limitations": [
            "Proxy de NWC no sustituye su conciliación por componentes.",
            "Una identidad algebraica de flujos no prueba clasificación económica independiente.",
            "Indicativo no significa valoración profesional validada ni recomendación.",
        ],
    }
