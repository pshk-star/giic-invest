"""Diagnostic disclosure, never calibration, admission override or financing forecast."""

from __future__ import annotations


def equity_bridge_controls(balance):
    m = balance["metrics"]

    def item(code, key, passed, reason):
        metric = m[key]
        return {
            "code": code,
            "metric": key,
            "passed": passed,
            "reason": reason,
            "value": metric["value"],
            "currency": metric.get("currency"),
            "period_end": balance["period_end"],
            "quality": metric["quality"],
            "sources": metric.get("sources", []),
        }

    scope = balance["debt_scope"].startswith(
        ("total_reported", "current_plus_noncurrent")
    )
    lease = m["leases_finance"]["value"]
    return [
        item(
            "debt_coverage",
            "financial_debt",
            scope and m["financial_debt"]["value"] is not None,
            (
                "Deuda identificada con cobertura total corriente/no corriente."
                if scope and m["financial_debt"]["value"] is not None
                else "La deuda disponible es un subtotal o está incompleta; no equivale a deuda total."
            ),
        ),
        item(
            "investments_disclosure",
            "investments_current",
            m["investments_current"]["value"] is not None,
            (
                "Saldo de inversiones corrientes reportado; su carácter excedente sigue siendo política económica."
                if m["investments_current"]["value"] is not None
                else "No se acreditó el total de inversiones corrientes; no se presupone cero."
            ),
        ),
        item(
            "minority_claims",
            "nci",
            m["nci"]["value"] is not None,
            (
                "Saldo contable de minoritarios disponible; no certifica el valor económico de sus derechos."
                if m["nci"]["value"] is not None
                else "Falta acreditar minoritarios y sus derechos sobre el EV; ausencia no significa cero."
            ),
        ),
        item(
            "finance_lease_classification",
            "leases_finance",
            lease == 0,
            (
                "Cero de leases financieros explícitamente reportado."
                if lease == 0
                else (
                    "Falta el saldo de leases financieros y su inclusión/exclusión en deuda."
                    if lease is None
                    else "Existen leases financieros: falta conciliar si ya están incluidos en deuda; no se deducen dos veces."
                )
            ),
        ),
    ]


def financing_diagnostic(projection):
    if not projection:
        return None
    deficits = [p for p in projection if p["fcff"] < 0]
    return {
        "requires_financing_plan": bool(deficits),
        "first_deficit_year": deficits[0]["year"] if deficits else None,
        "negative_fcff_years": [p["year"] for p in deficits],
        "gross_negative_fcff": sum(-p["fcff"] for p in deficits),
        "first_year_reinvestment_over_nopat": (
            projection[0]["reinvestment"] / projection[0]["nopat"]
            if projection[0]["nopat"] > 0
            else None
        ),
        "definition": "Suma nominal de FCFF negativos; necesidad implícita antes de financiación, no saldo de caja proyectado.",
        "funding_capacity_verified": False,
        "limitation": "No incorpora caja operativa mínima, vencimientos, intereses de nueva financiación, dividendos, recompras, emisiones ni capacidad de crédito. No se presume financiable ni insolvente.",
    }
