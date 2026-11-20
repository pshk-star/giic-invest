"""Evidence and economic admission, separate from the inherited diagnostic DCF.

No estimated excess cash, undisclosed minority/lease zeros or market-calibrated FV.
All arithmetic uses same-period ledger metrics. Filing excerpts retain their own date.
"""
from html.parser import HTMLParser
import hashlib
import re
from datetime import date as Date


class FilingText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, text):
        if text.strip():
            self.parts.append(text.strip())


def disclosure_evidence(content, url, period_end, filed):
    parser = FilingText()
    parser.feed(content.decode("utf-8-sig"))
    text = " ".join(parser.parts)
    patterns = {
        "leases": r"Short-term, variable, and finance lease costs.{0,250}?not significant\.",
        "liquidity": r"We believe that we have sufficient liquidity.{0,450}?future obligations\.",
        "dilution": r"Diluted net income per share was computed.{0,350}?treasury stock method\.",
        "tax": r"The effective tax rate increased primarily.{0,450}?income before income tax\.",
        "debt_value": r"As of July.{0,150}?estimated fair value of debt.{0,220}?respectively\.",
    }
    return [{"topic": key, "excerpt": match.group(0), "url": url,
             "sha256": hashlib.sha256(content).hexdigest(), "period_end": period_end,
             "filed": filed, "kind": "official filing excerpt"}
            for key, pattern in patterns.items()
            if (match := re.search(pattern, text))]


def guidance_evidence(text, url, sha, known_at):
    """An explicit near-term issuer outlook, never a ten-year model assumption."""
    start=text.find("Outlook")
    finish=text.find("Highlights",start)
    if start<0 or finish<0:
        return None
    excerpt=" ".join(text[start:finish].split())
    revenue=re.search(r"Revenue is expected to be \$([\d.]+) billion, plus or minus ([\d.]+)%",excerpt)
    margin=re.search(r"GAAP and non-GAAP gross margins are expected to be between ([\d.]+)% and ([\d.]+)%",excerpt)
    costs=re.search(r"GAAP and non-GAAP operating expenses are expected to be approximately \$([\d.]+) billion and \$([\d.]+) billion",excerpt)
    tax=re.search(r"tax rates to be between ([\d.]+)% and ([\d.]+)%",excerpt)
    if not all((revenue,margin,costs,tax)):
        return None
    center=float(revenue[1])*1e9; spread=float(revenue[2])/100
    rlow,rhigh=center*(1-spread),center*(1+spread)
    mlow,mhigh=float(margin[1])/100,float(margin[2])/100
    opex=float(costs[1])*1e9
    return {"status":"management_guidance_not_realized","known_at":known_at,
        "source":{"url":url,"sha256":sha},"excerpt":excerpt,
        "quarter_revenue_center":center,"quarter_revenue_low":rlow,"quarter_revenue_high":rhigh,
        "gross_margin_low":mlow,"gross_margin_high":mhigh,"gaap_quarter_opex":opex,
        "quarter_ebit_arithmetic_low":rlow*mlow-opex,"quarter_ebit_arithmetic_high":rhigh*mhigh-opex,
        "fiscal_year_tax_low":float(tax[1])/100,"fiscal_year_tax_high":float(tax[2])/100,
        "policy":"Intervalos aritméticos de la guía GAAP trimestral, no probabilidades ni escenarios DCF. La guía fiscal es del ejercicio completo y excluye discretos; no se aplica automáticamente al impuesto operativo futuro. No se anualiza ni se extrapola diez años."}


def economic_case(ledger, disclosures=(), guidance=None):
    b = ledger["balance"]["metrics"]
    v = ledger["valuation"]
    date = ledger["balance"]["period_end"]
    def val(metrics, key):
        return (metrics.get(key) or {}).get("value")
    def row(label, metric, policy):
        m = b.get(metric, {})
        return {"label": label, "metric": metric, "value": m.get("value"),
                "period_end": m.get("period_end") or date, "currency": ledger["currency"],
                "sources": m.get("sources", []), "policy": policy}

    bridge = [
        row("Deuda financiera contable", "financial_debt", "Deducible una vez. Valor de mercado, vencimientos y leases requieren conciliación; no confundir nominal con valor contable."),
        row("Caja y equivalentes observados", "cash", "Caja operativa mínima no determinada: caja excedente = caja observada − reserva operativa validada. No se suma toda la caja como ajuste aprobado."),
        row("Inversiones corrientes totales", "investments_current", "Saldo contable observado. Clasificar deuda/renta variable, impuestos latentes, restricciones y participaciones estratégicas antes de sumar al EV."),
        row("Valores negociables de deuda", "investments_debt_current", "Componente de inversiones corrientes; no sumarlo de nuevo al total."),
        row("Valores negociables de renta variable", "investments_equity_current", "Componente del total corriente; potencial ganancia fiscal y carácter estratégico pendientes."),
        row("Inversiones no cotizadas", "investments_nonmarketable", "Separadas del total corriente. Valor contable no equivale a valor realizable ni acredita carácter no operativo."),
        row("Participaciones no controladoras", "nci", "Ausencia de línea no acredita cero; también verificar participaciones rescatables y derechos de terceros."),
        row("Leases financieros", "leases_finance", "Costos no significativos en una nota anterior no acreditan pasivo cero ni inclusión en deuda actual."),
        row("Leases operativos no corrientes", "operating_leases_noncurrent", "Con gasto de lease dentro de EBIT, no restar este pasivo otra vez sin reformular EBIT, reinversión y descuento de forma coherente."),
    ]
    reconciliations = []
    for name in ("latest_reported", "ttm"):
        period = ledger.get(name)
        if not period:
            continue
        m = period["metrics"]
        keys = ["net_income", "sbc", "dna", "cf_deferred_tax",
                "cf_equity_gains", "cf_other_adjustments", "cf_receivables", "cf_inventory",
                "cf_other_assets", "cf_payables", "cf_accrued", "cf_other_liabilities"]
        missing = [k for k in keys if val(m, k) is None]
        cfo_reconstructed = None if missing else sum(val(m, k) for k in keys)
        residual = (val(m, "ocf") - cfo_reconstructed
                    if val(m, "ocf") is not None and cfo_reconstructed is not None else None)
        identities = {}
        wc_keys = ["cf_receivables", "cf_inventory", "cf_other_assets", "cf_payables", "cf_accrued", "cf_other_liabilities"]
        wc_cash_effect = None if any(val(m,k) is None for k in wc_keys) else sum(val(m,k) for k in wc_keys)
        for label, keys2, fn in [
            ("nopat_identity", ["ebit", "tax_rate", "nopat"], lambda e,t,n:n-e*(1-t)),
            ("fcff_identity", ["nopat", "dna", "capex", "delta_nwc", "fcff"], lambda n,d,c,w,f:f-(n+d-c-w)),
            ("reinvestment_identity", ["capex", "dna", "delta_nwc", "reinvestment"], lambda c,d,w,r:r-(c-d+w)),
        ]:
            values = [val(m, k) for k in keys2]
            identities[label] = None if any(x is None for x in values) else fn(*values)
        reconciliations.append({"period_type": name, "start": period["start"], "end": period["end"],
            "metrics": {k: m.get(k) for k in set(keys + ["ocf", "ebit", "tax", "pretax", "tax_rate", "nopat", "capex", "delta_nwc", "reinvestment", "fcff", "fcfe", "fcf"])},
            "cfo_reconstructed": cfo_reconstructed, "cfo_residual": residual,
            "operating_balance_cash_effect": wc_cash_effect,
            "balance_proxy_minus_cashflow_investment": (val(m,"delta_nwc") + wc_cash_effect
                if val(m,"delta_nwc") is not None and wc_cash_effect is not None else None),
            "missing_cfo_components": missing, "identity_residuals": identities,
            "interpretation": "Identidad aritmética no valida impuesto operativo ni NWC. CFO incluye SBC y partidas no operativas; CFO−CAPEX no es automáticamente FCFF. ΔNWC de balance incluye M&A/FX y no equivale al cambio operativo del estado de caja."})
    a, w = v["assumptions"], v["wacc"]
    assumptions = [{"name": name, "value": value, "unit": unit, "status": "not_validated", "reason": reason,
                    "source": a.get("source"), "source_url": a.get("source_url")}
        for name, value, unit, reason in [
            ("Tasa libre de riesgo", a.get("risk_free"), "ratio", "Requiere curva soberana, vencimiento y fecha compatibles con moneda/duración del DCF."),
            ("Prima de riesgo de mercado", a.get("erp"), "ratio", "Falta estimación prospectiva fechada y método; no es un dato de los estados del emisor."),
            ("Beta", a.get("beta"), "ratio", "Falta benchmark, frecuencia, ventana, desapalancamiento y estructura objetivo."),
            ("Costo marginal de deuda antes de impuestos", a.get("kd_pre_tax"), "ratio", "Cupones y gasto financiero histórico no equivalen al rendimiento marginal de deuda hoy."),
            ("WACC diagnóstico", w.get("value"), "ratio", "Pesos usan capitalización observada y deuda contable: no estructura objetivo ni valor de mercado de deuda validados."),
            ("Tasa efectiva TTM", val((ledger.get("ttm") or {}).get("metrics", {}), "tax_rate"), "ratio", "Gasto fiscal / resultado antes de impuestos incluye ganancias de inversiones y beneficios de SBC. No acredita tasa operativa normalizada ni escudo fiscal marginal."),
            ("Crecimiento inicial heredado", v.get("growth_initial"), "ratio", "CAGR histórico truncado por límites genéricos; no previsión de ventas/márgenes/capacidad de NVIDIA."),
            ("ROIIC inicial heredado", a.get("roiic_initial"), "ratio", "Parámetro genérico, distinto del ROIIC observado. Falta asignación de capital y retorno incremental defendibles."),
            ("Crecimiento perpetuo", a.get("terminal_growth"), "ratio", "Constante manual. Falta vínculo a inflación, crecimiento real, cuota sostenible y moneda."),
            ("ROIIC terminal heredado", min(.18,max(.10,2*w["value"])) if w.get("value") is not None else None, "ratio", "Regla 2×WACC limitada a 10%–18%; no evidencia de ventaja competitiva perpetua."),
        ]]
    blocks = [
        "Caja operativa mínima y disponibilidad/restricciones no cuantificadas; caja excedente desconocida.",
        "Inversiones cotizadas/no cotizadas: valor económico neto de impuestos y carácter no operativo/estratégico pendientes.",
        "Minoritarios/derechos de terceros y leases financieros al cierre no acreditados por ausencia de línea.",
        "Impuesto operativo normalizado, clasificación de NWC, SBC y dilución futura no validados.",
        "Rf/ERP/beta/costo marginal de deuda, estructura objetivo, crecimiento y ROIIC no sustentados prospectivamente.",
    ]
    fd = v.get("financing_diagnostic") or {}
    cumulative = 0
    peak = 0
    funding_timeline = []
    for p in v.get("projection", []):
        cumulative += p["fcff"]
        peak = max(peak, -cumulative)
        funding_timeline.append({"year": p["year"], "growth": p["growth"],
            "roiic": p["roiic_assumed"], "fcff": p["fcff"],
            "minimum_roiic_for_nonnegative_fcff": p["growth"],
            "cumulative_fcff": cumulative, "peak_funding_before_available_cash": peak})
    history = ledger["annual_history"]
    raw_cagr = None
    if len(history)>1:
        first,last=history[0],history[-1]
        initial,final=val(first["metrics"],"revenue"),val(last["metrics"],"revenue")
        years=(Date.fromisoformat(last["end"])-Date.fromisoformat(first["end"])).days/365.25
        if initial and final and initial>0 and final>0 and years>0:
            raw_cagr=(final/initial)**(1/years)-1
    if fd.get("requires_financing_plan"):
        blocks.append("FCFF proyectado negativo: falta plan anual de financiación y prueba de capacidad; la liquidez declarada para operar no demuestra financiar este escenario.")
    shares_date = ledger["shares"]["outstanding"].get("period_end")
    if shares_date is None or shares_date < date:
        blocks.append("Acciones vigentes anteriores al último balance: actualizar cantidad puntual y conciliar recompras, emisiones y potencial dilución; el promedio diluido de EPS no la sustituye.")
    return {"schema_version": "economic-case-v1", "ticker": ledger["ticker"], "currency": ledger["currency"],
        "as_of": ledger["as_of"], "balance_date": date, "bridge": bridge,
        "disclosures": [{**d, "same_period_as_balance": d["period_end"] == date} for d in disclosures],
        "reconciliations": reconciliations, "assumptions": assumptions,
        "shares": ledger["shares"], "financing": fd,
        "funding_timeline": funding_timeline,
        "funding_definition": "Acumulación nominal de FCFF. El máximo déficit acumulado es una cota antes de caja realmente disponible, vencimientos, intereses nuevos, dividendos y recompras; no capacidad de financiación acreditada.",
        "historical_revenue_cagr_unclipped": raw_cagr,
        "management_guidance": guidance,
        "economic_blockers": blocks, "validated_fair_value": None,
        "methodology_validated": False, "actionable": False}
