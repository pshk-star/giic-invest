"""Original inline-XBRL reader: contexts, units, scale/sign and class coverage.

No HTML scraping of formatted numbers as monetary facts. Unsupported transforms,
dimensional monetary subtotals, contradictory contexts and incomplete class coverage
are never admitted as consolidated amounts. No third-party parser/service required.
"""

from __future__ import annotations
from collections import defaultdict
from datetime import date
from html.parser import HTMLParser
import hashlib
import math
import re
from app.research.statement_sources import observation, sec_observations


class InlineFiling(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.contexts = {}
        self.units = {}
        self.facts = []
        self.rows = []
        self.context = None
        self.unit = None
        self.fact = None
        self.row = None
        self.field = None
        self.member = None
        self.excluded = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "xbrli:context":
            self.context = {"id": a["id"], "dimensions": {}, "typed": False}
        if self.context is not None:
            if tag in (
                "xbrli:startdate",
                "xbrli:enddate",
                "xbrli:instant",
                "xbrli:identifier",
            ):
                self.field = tag.split(":")[1]
                self.context[self.field] = ""
            if tag == "xbrldi:explicitmember":
                self.member = a.get("dimension")
                self.context["dimensions"][self.member] = ""
            if tag == "xbrldi:typedmember":
                self.context["typed"] = True
        if tag == "xbrli:unit":
            self.unit = {"id": a["id"], "measure": "", "divide": False}
        if self.unit is not None and tag == "xbrli:divide":
            self.unit["divide"] = True
        if tag == "xbrli:measure" and self.unit is not None:
            self.field = "measure"
        if tag == "tr":
            self.row = {"text": [], "facts": []}
        if tag == "ix:nonfraction":
            self.fact = {**a, "text": []}
        if tag == "ix:exclude":
            self.excluded += 1

    def handle_data(self, value):
        if self.context is not None:
            if self.member:
                self.context["dimensions"][self.member] += value
            elif self.field in ("startdate", "enddate", "instant", "identifier"):
                self.context[self.field] += value
        if self.unit is not None and self.field == "measure":
            self.unit["measure"] += value
        if self.fact is not None and not self.excluded:
            self.fact["text"].append(value)
        if self.row is not None:
            self.row["text"].append(value)

    def handle_endtag(self, tag):
        if tag == "ix:exclude":
            self.excluded = max(0, self.excluded - 1)
        if tag == "ix:nonfraction" and self.fact is not None:
            self.facts.append(self.fact)
            if self.row is not None:
                self.row["facts"].append(self.fact)
            self.fact = None
        if tag == "tr" and self.row is not None:
            row = " ".join(" ".join(self.row["text"]).split())
            for f in self.row["facts"]:
                f["row_label"] = re.split(r"\s+\$?\s*\(?[\d,—–]", row, maxsplit=1)[
                    0
                ].strip()
            self.rows.append(self.row)
            self.row = None
        if tag == "xbrli:context" and self.context is not None:
            self.contexts[self.context["id"]] = self.context
            self.context = None
        if tag == "xbrli:unit" and self.unit is not None:
            self.units[self.unit["id"]] = self.unit
            self.unit = None
        if tag == "xbrldi:explicitmember":
            self.member = None
        if tag in (
            "xbrli:startdate",
            "xbrli:enddate",
            "xbrli:instant",
            "xbrli:identifier",
            "xbrli:measure",
        ):
            self.field = None


def numeric_fact(fact):
    if fact.get("xsi:nil", "").lower() == "true":
        return None
    transform = fact.get("format", "").split(":")[-1].lower()
    raw = "".join(fact["text"]).strip().replace("\u00a0", " ")
    if transform in ("fixed-zero", "zerodash", "numdash") and raw in (
        "—",
        "–",
        "-",
        "",
    ):
        value = 0.0
    elif transform in ("", "num-dot-decimal", "numdotdecimal") and re.fullmatch(
        r"[+-]?\d[\d,]*(?:\.\d+)?", raw
    ):
        value = float(raw.replace(",", ""))
    else:
        return None
    try:
        scale = int(fact.get("scale", "0"))
        if not -18 <= scale <= 18:
            return None
        value *= 10**scale
        if fact.get("sign") == "-":
            value = -value
    except (ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def filing_observations(
    content, *, cik, ccy, url, accession, filed, form, cutoff, share_classes=None
):
    """Return standard observations plus explicitly evidenced class/statement bridges.

    share_classes is an issuer disclosure policy, not an assumption that the set of
    facts found is complete. Missing, extra or conflicting classes block aggregation.
    """
    if date.fromisoformat(filed) > cutoff:
        return []
    parser = InlineFiling()
    parser.feed(content.decode("utf-8-sig"))
    sha = hashlib.sha256(content).hexdigest()
    facts = {"cik": cik, "facts": {}}
    cover = defaultdict(list)
    face = []
    for f in parser.facts:
        context = parser.contexts.get(f.get("contextref"))
        unit = parser.units.get(f.get("unitref"))
        if not context or not unit or unit["divide"] or context["typed"]:
            continue
        if context.get("identifier", "").strip().lstrip("0") != str(cik).lstrip("0"):
            continue
        value = numeric_fact(f)
        if value is None:
            continue
        start = context.get("startdate")
        end = context.get("instant") or context.get("enddate")
        try:
            if not end or date.fromisoformat(end) > cutoff:
                continue
            if start and date.fromisoformat(start) > date.fromisoformat(end):
                continue
        except ValueError:
            continue
        unit_name = unit["measure"].strip().split(":")[-1]
        if unit_name not in (ccy, "shares"):
            continue
        name = f.get("name", "")
        tax, _, concept = name.partition(":")
        source = {
            "kind": "SEC inline XBRL",
            "url": url,
            "sha256": sha,
            "accession": accession,
            "form": form,
            "concept": name,
            "context_id": context["id"],
            "fact_id": f.get("id"),
            "row_label": f.get("row_label"),
        }
        dimensions = context["dimensions"]
        if (
            name == "dei:EntityCommonStockSharesOutstanding"
            and unit_name == "shares"
            and not start
        ):
            cover[end].append((dimensions, value, source))
        if dimensions:
            continue
        # XBRL changes in assets are positive increases, hence cash outflows.
        # Gain/income concepts also reverse sign in the CFO reconciliation.
        cf_signs = {
            "DeferredIncomeTaxExpenseBenefit": ("cf_deferred_tax", 1),
            "GainLossOnInvestments": ("cf_equity_gains", -1),
            "OtherNoncashIncomeExpense": ("cf_other_adjustments", -1),
            "IncreaseDecreaseInAccountsReceivable": ("cf_receivables", -1),
            "IncreaseDecreaseInInventories": ("cf_inventory", -1),
            "IncreaseDecreaseInPrepaidDeferredExpenseAndOtherAssets": ("cf_other_assets", -1),
            "IncreaseDecreaseInAccountsPayable": ("cf_payables", 1),
            "IncreaseDecreaseInAccruedLiabilitiesAndOtherOperatingLiabilities": ("cf_accrued", 1),
            "IncreaseDecreaseInOtherNoncurrentLiabilities": ("cf_other_liabilities", 1),
        }
        if start and unit_name == ccy and tax == "us-gaap" and concept in cf_signs:
            metric, cash_sign = cf_signs[concept]
            if concept != "GainLossOnInvestments" or "equity securities" in f.get("row_label", "").lower():
                face.append(observation(metric, value * cash_sign, start, end, ccy,
                    {**source, "cashflow_sign": cash_sign}, published=filed,
                    precision=precision(f), definition="Efecto de caja firmado de " + name))
        r = {
            "val": value,
            "end": end,
            "filed": filed,
            "form": form,
            "accn": accession,
            "precision": precision(f),
        }
        if start:
            r["start"] = start
        facts["facts"].setdefault(tax, {}).setdefault(concept, {"units": {}})[
            "units"
        ].setdefault(unit_name, []).append(r)
        # Presentation proves the scope of this reported total. Never sum AFS/HTM on top of it.
        if (
            not start
            and unit_name == ccy
            and f.get("row_label", "").lower() == "short-term investments"
        ):
            face.append(
                observation(
                    "investments_current",
                    value,
                    None,
                    end,
                    ccy,
                    source,
                    published=filed,
                    precision=precision(f),
                    definition="Total de inversiones a corto plazo en el balance presentado; no suma de sus categorías",
                )
            )
        if not start and unit_name == ccy:
            label = f.get("row_label", "").lower()
            debt_metric = (
                "debt_face_disclosed"
                if label == "total face value of long-term debt"
                else (
                    "debt_discount_costs"
                    if label.startswith("unamortized discount and issuance costs")
                    else None
                )
            )
            if debt_metric:
                face.append(
                    observation(
                        debt_metric,
                        value,
                        None,
                        end,
                        ccy,
                        source,
                        published=filed,
                        precision=precision(f),
                        definition=f.get("row_label"),
                    )
                )
    out = sec_observations(facts, ccy, cutoff)
    for o in out:
        o["source"].update(kind="SEC inline XBRL", url=url, sha256=sha)
    out.extend(face)
    if share_classes:
        expected = set(share_classes)
        for end, rows in cover.items():
            # Prefer a true consolidated fact; never add it again to classes.
            if any(not dims for dims, _, _ in rows):
                continue
            members = defaultdict(list)
            invalid = False
            for dims, value, source in rows:
                if set(dims) != {"us-gaap:StatementClassOfStockAxis"}:
                    invalid = True
                    continue
                members[dims["us-gaap:StatementClassOfStockAxis"]].append(
                    (value, source)
                )
            if (
                invalid
                or set(members) != expected
                or any(len({v for v, _ in rs}) != 1 for rs in members.values())
            ):
                continue
            if any(rs[0][0] < 0 for rs in members.values()):
                continue
            inputs = {
                k: {
                    "value": rs[0][0],
                    "unit": "shares",
                    "period_end": end,
                    "period_start": None,
                }
                for k, rs in members.items()
            }
            source = {
                "kind": "SEC cover class reconciliation",
                "url": url,
                "sha256": sha,
                "concept": "dei:EntityCommonStockSharesOutstanding",
                "accession": accession,
                "class_coverage": sorted(expected),
                "economic_rights_verified": False,
                "components": [rs[0][1] for rs in members.values()],
            }
            out.append(
                {
                    **observation(
                        "shares_outstanding",
                        sum(rs[0][0] for rs in members.values()),
                        None,
                        end,
                        "shares",
                        source,
                        published=filed,
                        definition="Suma de clases ordinarias verificadas en la portada; cantidades vigentes, no promedios",
                    ),
                    "input_values": inputs,
                    "inputs": list(inputs),
                    "quality": "derived",
                }
            )
    out.extend(
        operating_income_bridge(parser, ccy, cik, url, sha, filed, accession, cutoff)
    )
    return out


def precision(f):
    try:
        return 10.0 ** (-int(f.get("decimals", "INF")))
    except (ValueError, OverflowError):
        return None


# Exact presentation profile for a statement which does not print an operating subtotal.
# No costs are removed as "exceptional"; classification stays explicit and source-linked.
PFIZER_OPERATING_COSTS = {
    "us-gaap:CostOfGoodsAndServicesSold",
    "us-gaap:SellingGeneralAndAdministrativeExpense",
    "us-gaap:ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost",
    "us-gaap:ResearchAndDevelopmentAssetAcquiredOtherThanThroughBusinessCombinationWrittenOff",
    "pfe:AmortizationOfIntangibleAssetsNotAssociatedWithSingleFunction",
    "pfe:RestructuringChargesAndAcquisitionRelatedCosts",
}


def operating_income_bridge(parser, ccy, cik, url, sha, filed, accession, cutoff):
    if cik != 78003:
        return []
    needed = PFIZER_OPERATING_COSTS | {
        "us-gaap:Revenues",
        "us-gaap:OtherNonoperatingIncomeExpense",
        "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    }
    contexts = defaultdict(lambda: defaultdict(list))
    out = []
    for f in parser.facts:
        if f.get("name") not in needed:
            continue
        c = parser.contexts.get(f.get("contextref"), {})
        u = parser.units.get(f.get("unitref"), {})
        if (
            c.get("dimensions")
            or c.get("typed")
            or not c.get("startdate")
            or u.get("divide")
            or u.get("measure", "").split(":")[-1] != ccy
        ):
            continue
        if c.get("identifier", "").lstrip("0") != str(cik):
            continue
        end = c.get("enddate")
        start = c["startdate"]
        v = numeric_fact(f)
        if not end or date.fromisoformat(end) > cutoff or v is None:
            continue
        contexts[(start, end)][f["name"]].append((v, precision(f), f.get("id")))
    for (start, end), group in contexts.items():
        if not needed <= set(group) or any(
            len({v for v, _, _ in group[k]}) != 1 for k in needed
        ):
            continue
        values = {k: group[k][0][0] for k in needed}
        ebit = values["us-gaap:Revenues"] - sum(
            values[k] for k in PFIZER_OPERATING_COSTS
        )
        residual = (
            ebit
            + values["us-gaap:OtherNonoperatingIncomeExpense"]
            - values[
                "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
            ]
        )
        tol = sum((group[k][0][1] or 0) / 2 for k in needed)
        if abs(residual) > max(tol, 1e-8):
            continue
        source = {
            "kind": "SEC operating statement reconciliation",
            "url": url,
            "sha256": sha,
            "accession": accession,
            "concept": "revenue minus six operating cost lines",
            "pretax_residual": residual,
            "rounding_tolerance": tol,
            "component_fact_ids": {k: group[k][0][2] for k in needed},
        }
        out.append(
            {
                **observation(
                    "ebit",
                    ebit,
                    start,
                    end,
                    ccy,
                    source,
                    published=filed,
                    definition="Ingresos − costos de ventas − SG&A − I+D − IPR&D adquirido − amortización de intangibles − reestructuración/adquisiciones; conciliado con pretax y otros resultados",
                ),
                "quality": "estimated",
                "input_values": {
                    k: {
                        "value": v,
                        "unit": ccy,
                        "period_start": start,
                        "period_end": end,
                    }
                    for k, v in values.items()
                },
                "notes": [
                    "Reconstrucción de presentación específica acreditada; conserva costos de reestructuración y adquisiciones. No es EBIT ajustado."
                ],
            }
        )
    return out
