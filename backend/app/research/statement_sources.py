"""Versioned observations from original XBRL and issuer statement tables.

No market calibration, no replacement of a missing line by zero. PDF profiles describe
printed columns/units, not issuer-specific valuation rules.
"""

from __future__ import annotations
import hashlib
import re
import subprocess
from datetime import date, timedelta
from pathlib import Path
from app.research.financial_reconciliation import FORMS, _day, _number
from app.core.normalize import US_GAAP_MAP, IFRS_MAP
from app.core.connectors.fcff_statements import FCFF_US_GAAP, FCFF_IFRS

US = {
    "assets": ["Assets"],
    "liabilities": ["Liabilities"],
    "equity_parent": ["StockholdersEquity"],
    "equity_common": ["CommonStockholdersEquity"],
    "preferred_equity": ["PreferredStockCarryingValue", "PreferredStockIncludingAdditionalPaidInCapitalNetOfDiscount", "PreferredStockIncludingAdditionalPaidInCapital"],
    "mezzanine_equity": ["TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterests", "RedeemableNoncontrollingInterestEquityCarryingAmount"],
    "equity_total": [
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        "StockholdersEquity",
    ],
    "nci": ["MinorityInterest"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "investments_current": ["ShortTermInvestments", "MarketableSecuritiesCurrent"],
    "investments_equity_current": ["EquitySecuritiesFvNiCurrent"],
    "investments_nonmarketable": ["EquitySecuritiesWithoutReadilyDeterminableFairValueAmount"],
    "debt_current": ["DebtCurrent"],
    "lt_debt_current": ["LongTermDebtCurrent"],
    "debt_noncurrent": ["LongTermDebtNoncurrent"],
    "debt_total": ["DebtLongtermAndShorttermCombinedAmount"],
    "short_borrowings": ["ShortTermBorrowings", "CommercialPaper"],
    "finance_leases": ["FinanceLeaseLiability"],
    "finance_leases_current": ["FinanceLeaseLiabilityCurrent"],
    "finance_leases_noncurrent": ["FinanceLeaseLiabilityNoncurrent"],
    "operating_leases_current": ["OperatingLeaseLiabilityCurrent"],
    "operating_leases_noncurrent": ["OperatingLeaseLiabilityNoncurrent"],
    "current_assets": ["AssetsCurrent"],
    "current_liabilities": ["LiabilitiesCurrent"],
    "receivables": ["AccountsReceivableNetCurrent"],
    "inventory": ["InventoryNet"],
    "payables": ["AccountsPayableCurrent"],
    "shares_outstanding": ["CommonStockSharesOutstanding"],
    "debt_issued": ["ProceedsFromIssuanceOfDebt", "ProceedsFromIssuanceOfLongTermDebt"],
    "debt_repaid": ["RepaymentsOfDebt", "RepaymentsOfLongTermDebt"],
    "interest_paid": ["InterestPaidNet", "InterestPaid"],
    "net_income_common": ["NetIncomeLossAvailableToCommonStockholdersBasic"],
    "cfi": ["NetCashProvidedByUsedInInvestingActivities"],
    "cff": ["NetCashProvidedByUsedInFinancingActivities"],
    "fx_cash": [
        "EffectOfExchangeRateOnCashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "EffectOfExchangeRateOnCashAndCashEquivalents",
    ],
}
IFRS = {
    "assets": ["Assets"],
    "liabilities": ["Liabilities"],
    "equity_parent": ["EquityAttributableToOwnersOfParent"],
    "equity_total": ["Equity"],
    "nci": ["NoncontrollingInterests"],
    "cash": ["CashAndCashEquivalents"],
    "investments_current": ["CurrentFinancialAssets", "ShorttermInvestments"],
    "debt_current": ["CurrentBorrowings"],
    "debt_noncurrent": [
        "NoncurrentBorrowings",
        "NoncurrentPortionOfNoncurrentBorrowings",
    ],
    "debt_total": ["Borrowings"],
    "leases_ifrs_total": ["LeaseLiabilities"],
    "current_assets": ["CurrentAssets"],
    "current_liabilities": ["CurrentLiabilities"],
    "receivables": ["CurrentTradeReceivables"],
    "inventory": ["Inventories"],
    "payables": ["TradeAndOtherCurrentPayables"],
    "shares_outstanding": ["NumberOfSharesOutstanding"],
    "debt_issued": ["ProceedsFromBorrowings"],
    "debt_repaid": ["RepaymentsOfBorrowings"],
    "interest_paid": ["InterestPaidClassifiedAsOperatingActivities"],
    "cfi": ["CashFlowsFromUsedInInvestingActivities"],
    "cff": ["CashFlowsFromUsedInFinancingActivities"],
    "fx_cash": ["EffectOfExchangeRateChangesOnCashAndCashEquivalents"],
}
FLOW_KEYS = {
    "revenue": "rev",
    "ebit": "op_income",
    "net_income": "ni",
    "ocf": "ocf",
    "capex": "capex",
    "shares_basic": "wbas",
    "shares_diluted": "wdil",
}
EXTRA_KEYS = {
    "tax": "tax",
    "pretax": "pretax",
    "dna": "dna",
    "interest_expense": "interest",
    "sbc": "sbc",
    "cf_wc": "wc_change",
}
FLOW_FIELDS = (
    set(FLOW_KEYS)
    | set(EXTRA_KEYS)
    | {"debt_issued", "debt_repaid", "interest_paid", "cfi", "cff", "fx_cash"}
    | {"cf_deferred_tax", "cf_derivatives", "cf_equity_gains", "cf_other", "cf_other_adjustments", "cf_receivables", "cf_inventory", "cf_other_assets", "cf_payables", "cf_accrued", "cf_other_liabilities"}
    | {"net_income_common"}
)


def observation(
    metric,
    value,
    start,
    end,
    unit,
    source,
    *,
    published=None,
    known_at=None,
    precision=None,
    raw=None,
    definition=None,
):
    return {
        "metric": metric,
        "value": value,
        "raw_value": value if raw is None else raw,
        "period_start": start,
        "period_end": end,
        "unit": unit,
        "currency": None if unit in ("shares", "ratio") else unit,
        "published_at": published,
        "known_at": known_at or published,
        "precision": precision,
        "source": source,
        "definition": definition or metric,
        "quality": "reported",
    }


def sec_observations(facts, ccy, cutoff):
    out = []
    for tax, base, flow, extra in [
        ("us-gaap", US, US_GAAP_MAP, FCFF_US_GAAP),
        ("ifrs-full", IFRS, IFRS_MAP, FCFF_IFRS),
    ]:
        mapping = {
            **base,
            **{k: flow.get(v, []) for k, v in FLOW_KEYS.items()},
            **{k: extra.get(v, []) for k, v in EXTRA_KEYS.items()},
        }
        for metric, names in mapping.items():
            for priority, name in enumerate(names):
                node = facts.get("facts", {}).get(tax, {}).get(name, {})
                for unit, rows in node.get("units", {}).items():
                    if unit != ("shares" if metric.startswith("shares") else ccy):
                        continue
                    for r in rows:
                        start, end, filed = (
                            _day(r.get("start")),
                            _day(r.get("end")),
                            _day(r.get("filed")),
                        )
                        val = _number(r.get("val"))
                        if (
                            val is None
                            or not end
                            or not filed
                            or end > cutoff
                            or filed > cutoff
                            or r.get("form") not in FORMS
                        ):
                            continue
                        if metric in FLOW_FIELDS and (
                            not start or not 70 <= (end - start).days <= 400
                        ):
                            continue
                        if metric not in FLOW_FIELDS and start:
                            continue
                        accn = r.get("accn", "")
                        cik = facts.get("cik")
                        src = {
                            "kind": "SEC XBRL",
                            "concept": name,
                            "taxonomy": tax,
                            "accession": accn,
                            "form": r.get("form"),
                            "url": (
                                f'https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accn.replace("-","")}/'
                                if cik and accn
                                else None
                            ),
                            "description": node.get("description"),
                        }
                        val = (
                            abs(val)
                            if metric in {"capex", "debt_repaid", "interest_paid"}
                            else val
                        )
                        out.append(
                            {
                                **observation(
                                    metric,
                                    val,
                                    r.get("start"),
                                    r["end"],
                                    unit,
                                    src,
                                    published=r["filed"],
                                    raw=r["val"],
                                    precision=r.get("precision"),
                                ),
                                "priority": priority,
                            }
                        )
    # DEI is a dated point-in-time count; never a weighted diluted count.
    for unit, rows in (
        facts.get("facts", {})
        .get("dei", {})
        .get("EntityCommonStockSharesOutstanding", {})
        .get("units", {})
        .items()
    ):
        if unit != "shares":
            continue
        for r in rows:
            if (
                _number(r.get("val")) is None
                or not _day(r.get("end"))
                or not _day(r.get("filed"))
            ):
                continue
            if r["end"] > cutoff.isoformat() or r["filed"] > cutoff.isoformat():
                continue
            accn = r.get("accn", "")
            out.append(
                {
                    **observation(
                        "shares_outstanding",
                        r["val"],
                        None,
                        r["end"],
                        "shares",
                        {
                            "kind": "SEC cover",
                            "concept": "EntityCommonStockSharesOutstanding",
                            "accession": accn,
                            "url": f'https://www.sec.gov/Archives/edgar/data/{facts["cik"]}/{accn.replace("-","")}/',
                        },
                        published=r["filed"],
                    ),
                    "priority": 10,
                }
            )
    return out


def pick(observations, metric, *, end=None, start=None, instant=False, annual=False):
    rows = [
        o
        for o in observations
        if o["metric"] == metric
        and (end is None or o["period_end"] == end)
        and (start is None or o["period_start"] == start)
        and (not instant or o["period_start"] is None)
        and (
            not annual
            or o["period_start"]
            and 330 <= (_day(o["period_end"]) - _day(o["period_start"])).days <= 400
        )
    ]
    if not rows:
        return None
    rows.sort(
        key=lambda r: (r["period_end"], r.get("known_at") or "", -r.get("priority", 0))
    )
    chosen = rows[-1]
    peers = [
        r
        for r in rows
        if (r["period_start"], r["period_end"], r.get("known_at"), r.get("priority", 0))
        == (
            chosen["period_start"],
            chosen["period_end"],
            chosen.get("known_at"),
            chosen.get("priority", 0),
        )
    ]
    if len({r["value"] for r in peers}) > 1:
        precise = [
            r
            for r in peers
            if r["value"] is not None
            and isinstance(r.get("precision"), (int, float))
            and r["precision"] > 0
        ]
        if precise:
            best = min(precise, key=lambda r: r["precision"])
            if all(
                r["value"] is not None
                and abs(r["value"] - best["value"])
                <= ((r.get("precision") or 0) + best["precision"]) / 2
                for r in peers
            ):
                return {
                    **best,
                    "rounding_reconciliation": {
                        "policy": "most precise fact; all other facts overlap their disclosed rounding intervals",
                        "observations": [
                            {"value": r["value"], "precision": r.get("precision")}
                            for r in peers
                        ],
                    },
                }
        return {
            **chosen,
            "value": None,
            "quality": "ambiguous",
            "control": "Contradictory values for the same period and definition",
        }
    return chosen


NUMBER = re.compile(r"\(?-?\d[\d,]*(?:\.\d+)?\)?|(?<!\w)[—–-](?!\w)")


def table_value(page, label, column, *, dash_zero=False):
    m = re.search(label + r"[ \t]{2,}", page, re.I)
    if not m:
        return None, None
    cells = NUMBER.findall(page[m.end() :].splitlines()[0])
    if len(cells) <= column:
        return None, None
    raw = cells[column]
    if raw in ("-", "—", "–"):
        return (0.0, raw) if dash_zero else (None, raw)
    return (
        (
            -float(raw[1:-1].replace(",", ""))
            if raw.startswith("(")
            else float(raw.replace(",", ""))
        ),
        raw,
    )


def pdf_pages(path):
    r = subprocess.run(
        ["pdftotext", "-layout", str(path), "-"],
        capture_output=True,
        check=True,
        timeout=30,
    )
    return r.stdout.decode("utf-8").split("\f")


MONTHS = {
    m: i + 1
    for i, m in enumerate(
        [
            "Jan",
            "Feb",
            "Mar",
            "Apr",
            "May",
            "Jun",
            "Jul",
            "Aug",
            "Sep",
            "Oct",
            "Nov",
            "Dec",
        ]
    )
}


def dates_in(text):
    found = []
    for m in re.finditer(
        r"(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{1,2}),?\s+(20\d\d)",
        text,
    ):
        found.append(date(int(m[3]), MONTHS[m[1][:3]], int(m[2])))
    return found


def _column_dates(text):
    first = re.search(
        r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},", text
    )
    if first:
        text = text[first.start() :]
    md = re.findall(
        r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+(\d{1,2}),", text
    )
    ys = re.findall(r"20\d\d", text)
    return [date(int(y), MONTHS[m], int(d)) for (m, d), y in zip(md, ys)]


def pdf_observations(path, profile, url, known_at, *, fiscal_history=None):
    pages = pdf_pages(path)
    text = "\n".join(pages)
    sha = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    out = []

    def emit(
        part,
        metric,
        label,
        col,
        start,
        end,
        ccy,
        expense=False,
        shares=False,
        dash_zero=False,
    ):
        val, raw = table_value(part, label, col, dash_zero=dash_zero)
        if val is None:
            return
        if shares and abs(val) < 100:
            raise ValueError("Share count parser matched EPS rather than shares")
        scale = 1e6
        precision = scale / (10 ** len(raw.split(".")[-1])) if "." in raw else scale
        source = {
            "kind": "issuer PDF",
            "url": url,
            "label": label,
            "sha256": sha,
            "column": col,
            "scale": scale,
            "dash_convention": (
                "printed amount dash = zero"
                if dash_zero and raw in ("-", "—", "–")
                else None
            ),
        }
        out.append(
            observation(
                metric,
                (abs(val) if expense else val) * scale,
                start,
                end,
                "shares" if shares else ccy,
                source,
                known_at=known_at,
                precision=precision,
                raw=raw,
            )
        )

    if profile == "tsmc":
        adr = re.search(r"1 ADR equals (\d+) ordinary shares", text)
        if not adr:
            raise ValueError("TSMC ADR basis not found in original report")
        out.append(
            observation(
                "adr_ratio",
                float(adr[1]),
                None,
                max(dates_in(text)).isoformat(),
                "ratio",
                {"kind": "issuer PDF", "url": url, "sha256": sha, "label": adr[0]},
                known_at=known_at,
            )
        )
        for page in pages:
            if "Consolidated Condensed Balance Sheet" in page:
                ds = dates_in(page.split("ASSETS")[0])
                end = max(ds).isoformat() if ds else None
                if not end or "Millions of New Taiwan Dollars" not in page:
                    raise ValueError("TSMC balance header not recognized")
                labels = {
                    "assets": r"Total Assets",
                    "liabilities": r"Total Liabilities",
                    "equity_parent": r"Equity Attributable to Shareholders of the Parent",
                    "equity_total": r"Total Shareholders.? Equity",
                    "nci": r"Noncontrolling Interests",
                    "cash": r"Cash and Cash Equivalents",
                    "investments_current": r"Investments in Marketable Financial Instruments",
                    "debt_current": r"Current Portion of Bonds Payable and Bank Loans",
                    "debt_noncurrent": r"Bonds Payable",
                    "current_assets": r"Total Current Assets",
                    "current_liabilities": r"Total Current Liabilities",
                    "receivables": r"Accounts Receivable",
                    "inventory": r"Inventories",
                    "payables": r"Accounts Payable",
                }
                for metric, label in labels.items():
                    emit(page, metric, label, 1, None, end, "TWD")
            elif "Statements of Comprehensive Income" in page:
                ds = dates_in(page)
                years = re.findall(r"20\d\d", page)
                end = (
                    max(ds)
                    if ds
                    else (
                        date(max(map(int, years)), 12, 31)
                        if "For the Years Ended December 31" in page and years
                        else None
                    )
                )
                annual = "For the Years Ended" in page
                ytd = "Nine Months Ended" in page
                if not end or not (annual or ytd):
                    continue
                start = date(end.year, 1, 1).isoformat()
                labels = {
                    "revenue": r"Net Revenue",
                    "ebit": r"Income from Operations",
                    "net_income": r"Net Income",
                    "pretax": r"Income before Income Tax",
                    "tax": r"Income Tax Expenses",
                }
                for metric, label in labels.items():
                    emit(
                        page,
                        metric,
                        label,
                        1,
                        start,
                        end.isoformat(),
                        "TWD",
                        expense=metric == "tax",
                    )
                emit(
                    page,
                    "shares_diluted",
                    r"Weighted Average Outstanding Shares - Diluted \('M\)",
                    0,
                    start,
                    end.isoformat(),
                    "TWD",
                    shares=True,
                )
                if ytd:
                    emit(
                        page,
                        "shares_diluted",
                        r"Weighted Average Outstanding Shares - Diluted \('M\)",
                        1,
                        date(end.year - 1, 1, 1).isoformat(),
                        end.replace(year=end.year - 1).isoformat(),
                        "TWD",
                        shares=True,
                    )
                    for metric, label in labels.items():
                        emit(
                            page,
                            metric,
                            label,
                            3,
                            date(end.year - 1, 1, 1).isoformat(),
                            end.replace(year=end.year - 1).isoformat(),
                            "TWD",
                            expense=metric == "tax",
                        )
            elif "Cash Flow Statements" in page:
                ds = dates_in(page)
                end = max(ds) if ds else None
                if not end:
                    continue
                start = date(end.year, 1, 1).isoformat()
                for metric, label in {
                    "ocf": r"Net Cash Generated by Operating Activities",
                    "capex": r"Property, Plant and Equipment",
                    "dna": r"Depreciation & Amortization",
                    "cf_wc": r"Changes in Working Capital & Others",
                    "interest_paid": r"Interest Paid",
                    "debt_issued": r"Proceeds from Issuance of Bonds",
                    "debt_repaid": r"Repayments of Bonds",
                }.items():
                    emit(
                        page,
                        metric,
                        label,
                        1,
                        start,
                        end.isoformat(),
                        "TWD",
                        expense=metric in {"capex", "interest_paid", "debt_repaid"},
                    )
    elif profile == "nvidia":
        # A PDF page break can split a heading from its table. Parse bounded statement sections.
        def section(title, next_title):
            m = re.search(title, text, re.I)
            if not m:
                raise ValueError("NVIDIA statement heading missing: " + title)
            tail = text[m.end() :]
            n = re.search(next_title, tail, re.I)
            return tail[: n.start()] if n else tail

        balance = section(
            r"CONDENSED CONSOLIDATED BALANCE SHEETS",
            r"CONDENSED CONSOLIDATED STATEMENTS OF CASH FLOWS",
        )
        ds = _column_dates(balance.split("ASSETS")[0])
        end = max(ds)
        prior = min(ds)
        labels = {
            "assets": r"Total assets",
            "liabilities": r"Total liabilities",
            "equity_total": r"Shareholders.? equity",
            "equity_parent": r"Shareholders.? equity",
            "cash": r"Cash and cash equivalents",
            "investments_debt_current": r"Marketable debt securities",
            "investments_equity_current": r"Marketable equity securities",
            "investments_nonmarketable": r"Non-marketable securities",
            "debt_current": r"Short-term debt",
            "debt_noncurrent": r"Long-term debt",
            "operating_leases_noncurrent": r"Long-term operating lease liabilities",
            "current_assets": r"Total current assets",
            "current_liabilities": r"Total current liabilities",
            "receivables": r"Accounts receivable, net",
            "inventory": r"Inventories",
            "payables": r"Accounts payable",
        }
        for metric, label in labels.items():
            emit(
                balance, metric, label, 0, None, end.isoformat(), "USD", dash_zero=True
            )
            emit(
                balance,
                metric,
                label,
                1,
                None,
                prior.isoformat(),
                "USD",
                dash_zero=True,
            )
        # These are distinct face-balance rows, not overlapping XBRL subtotals.
        # Never label the debt-security row as total current investments.
        for closing in (end.isoformat(), prior.isoformat()):
            components = [pick(out, k, end=closing, instant=True) for k in
                          ("investments_debt_current", "investments_equity_current")]
            if all(x is not None for x in components):
                out.append(observation(
                    "investments_current", sum(x["value"] for x in components),
                    None, closing, "USD",
                    {"kind": "issuer PDF", "url": url, "sha256": sha,
                     "label": "Marketable debt securities + Marketable equity securities (distinct balance rows)",
                     "components": [{"value": x["value"], "label": x["source"]["label"]} for x in components]},
                    known_at=known_at, precision=2e6,
                    definition="Valores negociables de deuda + renta variable; no incluye inversiones no cotizadas"))
        income = section(
            r"CONDENSED CONSOLIDATED STATEMENTS OF INCOME",
            r"CONDENSED CONSOLIDATED BALANCE SHEETS",
        )
        flow = section(
            r"CONDENSED CONSOLIDATED STATEMENTS OF CASH FLOWS",
            r"RECONCILIATION OF GAAP",
        )
        annual = pick(fiscal_history or [], "revenue", annual=True)
        previous_start = annual["period_start"] if annual else None
        previous_dates = [
            d for d in _column_dates(income.split("Revenue")[0]) if d.year < end.year
        ]
        previous_end = max(previous_dates) if previous_dates else None
        current_start = (prior + timedelta(days=1)).isoformat()
        for part, labels in [
            (
                income,
                {
                    "revenue": r"Revenue",
                    "ebit": r"Operating income",
                    "net_income": r"Net income",
                    "pretax": r"Income before income tax",
                    "tax": r"Income tax expense",
                },
            ),
            (
                flow,
                {
                    "ocf": r"Net cash provided by operating activities",
                    "capex": r"Purchases related to property and equipment and\s+intangible assets",
                    "dna": r"Depreciation and amortization",
                    "sbc": r"Stock-based compensation expense",
                    "cf_deferred_tax": r"Deferred income taxes",
                    "cf_derivatives": r"Losses from derivatives, net",
                    "cf_equity_gains": r"Gains from equity securities, net",
                    "cf_other": r"Other",
                    "cf_receivables": r"Accounts receivable",
                    "cf_inventory": r"Inventories",
                    "cf_other_assets": r"Prepaid expenses and other assets",
                    "cf_payables": r"Accounts payable",
                    "cf_accrued": r"Accrued and other current liabilities",
                    "cf_other_liabilities": r"Other long-term liabilities",
                    "debt_issued": r"Proceeds related to issuance of debt, net of costs",
                    "debt_repaid": r"Repayment of debt",
                },
            ),
        ]:
            for metric, label in labels.items():
                emit(
                    part,
                    metric,
                    label,
                    2,
                    current_start,
                    end.isoformat(),
                    "USD",
                    expense=metric in {"capex", "tax", "debt_repaid"},
                    dash_zero=True,
                )
                if previous_start and previous_end:
                    emit(
                        part,
                        metric,
                        label,
                        3,
                        previous_start,
                        previous_end.isoformat(),
                        "USD",
                        expense=metric in {"capex", "tax", "debt_repaid"},
                        dash_zero=True,
                    )
        for start, closing in [(current_start, end.isoformat()), (previous_start, previous_end.isoformat() if previous_end else None)]:
            if start and closing:
                parts = [pick(out,k,start=start,end=closing) for k in ("cf_other","cf_derivatives")]
                if all(x is not None for x in parts):
                    out.append(observation("cf_other_adjustments",sum(x["value"] for x in parts),start,closing,"USD",
                        {"kind":"issuer PDF","url":url,"sha256":sha,"label":"Other + Losses from derivatives, net; cashflow reconciliation"},
                        known_at=known_at,precision=2e6))
        share_section = income.split("Weighted average shares used in per share")[-1]
        ytd_days=(end-date.fromisoformat(current_start)).days+1
        if ytd_days==273 and "Three Months Ended" in income:
            emit(income,"reported_quarter_revenue",r"Revenue",0,
                (end-timedelta(days=90)).isoformat(),end.isoformat(),"USD")
        for metric, label in [
            ("shares_basic", r"Basic"),
            ("shares_diluted", r"Diluted"),
        ]:
            emit(
                share_section,
                metric,
                label,
                2,
                current_start,
                end.isoformat(),
                "USD",
                shares=True,
                dash_zero=True,
            )
    elif profile == "asml":
        bp = next(
            p
            for p in pages
            if "Summary US GAAP Consolidated Balance Sheets" in p
            and "Total current assets" in p
        )
        ds = _column_dates(bp.split("Assets")[0])
        end = max(ds)
        prior = min(ds)
        for metric, label in {
            "assets": r"Total assets",
            "liabilities": r"Total liabilities",
            "equity_parent": r"Total shareholders.? equity",
            "equity_total": r"Total shareholders.? equity",
            "cash": r"Cash and cash equivalents",
            "investments_current": r"Short-term investments",
            "debt_noncurrent": r"Long-term debt",
            "current_assets": r"Total current assets",
            "current_liabilities": r"Total current liabilities",
            "receivables": r"Accounts receivable, net",
            "inventory": r"Inventories, net",
        }.items():
            emit(bp, metric, label, 1, None, end.isoformat(), "EUR", dash_zero=True)
            emit(bp, metric, label, 0, None, prior.isoformat(), "EUR", dash_zero=True)
        seen_income = False
        seen_cf = False
        for p in pages:
            if (
                not seen_income
                and "Summary US GAAP Consolidated Statements of Operations" in p
                and "Total net sales" in p
            ):
                seen_income = True
                head = p.split("Total net sales")[0]
                ds = _column_dates(head)
                prev = max(d for d in ds if d.year < end.year)
                for metric, label in {
                    "revenue": r"Total net sales",
                    "ebit": r"Income from operations",
                    "net_income": r"Net income",
                    "pretax": r"Income before income taxes",
                    "tax": r"Income tax expense",
                }.items():
                    emit(
                        p,
                        metric,
                        label,
                        3,
                        (prior + timedelta(days=1)).isoformat(),
                        end.isoformat(),
                        "EUR",
                        expense=metric == "tax",
                        dash_zero=True,
                    )
                    emit(
                        p,
                        metric,
                        label,
                        2,
                        date(prev.year, 1, 1).isoformat(),
                        prev.isoformat(),
                        "EUR",
                        expense=metric == "tax",
                        dash_zero=True,
                    )
                tail = p.split("Weighted average number of ordinary shares")[-1]
                for metric, label in [
                    ("shares_basic", r"Basic"),
                    ("shares_diluted", r"Diluted"),
                ]:
                    emit(
                        tail,
                        metric,
                        label,
                        3,
                        (prior + timedelta(days=1)).isoformat(),
                        end.isoformat(),
                        "EUR",
                        shares=True,
                    )
            if (
                not seen_cf
                and "Summary US GAAP Consolidated Statements of Cash Flows" in p
                and "Cash flows from operating activities" in p
            ):
                seen_cf = True
                ds = _column_dates(p.split("Cash flows from operating activities")[0])
                prev = max(d for d in ds if d.year < end.year)
                for metric, label in {
                    "ocf": r"Net cash provided by \(used in\) operating activities",
                    "capex": r"Purchase of property, plant and equipment",
                    "dna": r"Depreciation and amortization",
                    "sbc": r"Share-based compensation expense",
                    "cf_wc": r"Changes in assets and liabilities",
                    "debt_issued": r"Net proceeds from issuance of borrowings",
                    "debt_repaid": r"Repayment of debt and finance lease obligations",
                }.items():
                    emit(
                        p,
                        metric,
                        label,
                        3,
                        (prior + timedelta(days=1)).isoformat(),
                        end.isoformat(),
                        "EUR",
                        expense=metric in {"capex", "debt_repaid"},
                        dash_zero=True,
                    )
                    emit(
                        p,
                        metric,
                        label,
                        2,
                        date(prev.year, 1, 1).isoformat(),
                        prev.isoformat(),
                        "EUR",
                        expense=metric in {"capex", "debt_repaid"},
                        dash_zero=True,
                    )
    else:
        raise ValueError("Unknown issuer PDF profile")
    return out
