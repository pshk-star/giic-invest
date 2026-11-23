"""Reusable original-filing evidence for the EV/equity bridge.

Accounting observations are not automatically economic adjustments. In particular,
absence of a tag is not zero, LT debt is not total debt, and weighted EPS shares
are not a point-in-time diluted capitalization.
"""
import hashlib
from datetime import date
from .filing_sources import InlineFiling, numeric_fact
from .valuation_math import finite


def debt_and_leases(debt,leases,*,debt_includes_leases):
    """No sum until inclusion is documented. Never count the same liability twice."""
    if debt is None or leases is None or not isinstance(debt_includes_leases,bool):return None
    finite(debt,'debt',0);finite(leases,'leases',0)
    if debt_includes_leases and leases>debt:raise ValueError('Included leases exceed reported debt')
    return debt if debt_includes_leases else debt+leases


def diluted_shares(point_shares,rsus,options,market_price):
    """Treasury-stock sensitivity, not a forecast of future SBC issuances.

    All grants must be dated on the same point-in-time inventory by the caller.
    Historical EPS dilution is deliberately never accepted as this inventory.
    """
    finite(point_shares,'point shares',1);finite(rsus,'unvested common equivalents',0)
    finite(market_price,'option settlement price',.00001)
    increment=rsus
    for grant in options:
        count=finite(grant['count'],'option count',0);strike=finite(grant['strike'],'strike',0)
        increment+=count*max(0,1-strike/market_price)
    return {'basic_point_shares':point_shares,'incremental_claims':increment,'diluted_point_shares':point_shares+increment,
        'method':'Treasury-stock options plus gross unvested RSUs; future SBC remains an operating cost, not free financing'}


def cash_adjustment(cash,operating_reserve,restricted,*,cash_includes_restricted):
    if cash is None or operating_reserve is None or restricted is None or not isinstance(cash_includes_restricted,bool):return None
    for name,x in [('cash',cash),('reserve',operating_reserve),('restriction',restricted)]:finite(x,name,0)
    available=cash-restricted if cash_includes_restricted else cash
    if available<0:raise ValueError('Restrictions exceed their reported cash scope')
    return {'cash_available':available,'operating_reserve':operating_reserve,
        'excess_cash':max(0,available-operating_reserve),'operating_cash_shortfall':max(0,operating_reserve-available)}


def investment_adjustment(assets,*,tax_on_disposal):
    """Explicit nonoverlapping investment inventory. No equity-method/book=market shortcut."""
    if tax_on_disposal is None or not assets:return None
    finite(tax_on_disposal,'tax on disposal',0);total=0;identifiers=set()
    for asset in assets:
        if asset.get('value') is None or asset.get('restricted') is None or asset.get('nonoperating') is not True:return None
        if not asset.get('id') or asset['id'] in identifiers:raise ValueError('Duplicate/unknown investment scope')
        identifiers.add(asset['id']);finite(asset['value'],'investment valuation',0)
        if asset.get('valuation_basis') not in ('quoted_fair_value','documented_economic_estimate'):return None
        if not asset['restricted']:total+=asset['value']
    if tax_on_disposal>total:raise ValueError('Disposal tax exceeds admitted investments')
    return {'investments_net_tax':total-tax_on_disposal,'investments_before_tax':total,'tax_on_disposal':tax_on_disposal}

CONCEPTS = {
    'cash': ['CashAndCashEquivalentsAtCarryingValue','CashAndCashEquivalents'],
    'cash_including_restricted':['CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents'],
    'restricted_cash_current':['RestrictedCashAndCashEquivalentsAtCarryingValue'],
    'restricted_cash_noncurrent':['RestrictedCashAndCashEquivalentsNoncurrent'],
    'restricted_investments_current':['RestrictedInvestmentsCurrent'],
    'restricted_investments_noncurrent':['RestrictedInvestmentsNoncurrent'],
    'restricted_investments_total':['RestrictedInvestments'],
    'investments_current':['ShortTermInvestments','MarketableSecuritiesCurrent'],
    'investments_noncurrent':['LongTermInvestments'],
    'equity_method_investments':['EquityMethodInvestments'],
    'financial_debt_total':['DebtLongtermAndShorttermCombinedAmount','Borrowings'],
    'debt_current':['DebtCurrent','CurrentBorrowings'],
    'debt_noncurrent':['LongTermDebtNoncurrent','NoncurrentBorrowings'],
    'long_term_debt_current':['LongTermDebtCurrent'],
    'short_borrowings':['ShortTermBorrowings'],
    'commercial_paper':['CommercialPaper'],
    'debt_fair_value':['LongTermDebtFairValue'],
    'finance_leases':['FinanceLeaseLiability','LeaseLiabilities'],
    'finance_leases_current':['FinanceLeaseLiabilityCurrent'],
    'finance_leases_noncurrent':['FinanceLeaseLiabilityNoncurrent'],
    'operating_leases':['OperatingLeaseLiability'],
    'operating_leases_current':['OperatingLeaseLiabilityCurrent'],
    'operating_leases_noncurrent':['OperatingLeaseLiabilityNoncurrent'],
    'minorities':['MinorityInterest','NoncontrollingInterests'],
    'preferred_equity':['PreferredStockCarryingValue','PreferredStockIncludingAdditionalPaidInCapitalNetOfDiscount'],
    'common_paid_in_capital':['CommonStocksIncludingAdditionalPaidInCapital'],
    'retained_earnings':['RetainedEarningsAccumulatedDeficit'],
    'aoci':['AccumulatedOtherComprehensiveIncomeLossNetOfTax'],
    'other_liabilities_current':['OtherLiabilitiesCurrent'],
    'other_liabilities_noncurrent':['OtherLiabilitiesNoncurrent'],
    'shares_balance':['CommonStockSharesOutstanding','NumberOfSharesOutstanding'],
}


class LocationFiling(InlineFiling):
    """Keep typed statement-location evidence separate from consolidated facts.

    Unknown typed dimensions remain rejected. This reader does not change the
    historical pilot parser or turn dimensional monetary subtotals into totals.
    """
    def __init__(self):
        super().__init__();self.typed_axis=None;self.domain=False;self.domain_value=[]
    def handle_starttag(self,tag,attrs):
        super().handle_starttag(tag,attrs)
        if tag=='xbrldi:typedmember':self.typed_axis=dict(attrs).get('dimension')
        if tag.endswith(':qname.domain') and self.typed_axis:
            self.domain=True;self.domain_value=[]
    def handle_data(self,value):
        super().handle_data(value)
        if self.domain:self.domain_value.append(value)
    def handle_endtag(self,tag):
        if tag.endswith(':qname.domain') and self.domain and self.context is not None:
            self.context.setdefault('typed_locations',{})[self.typed_axis]=''.join(self.domain_value).strip();self.domain=False
        if tag=='xbrldi:typedmember':self.typed_axis=None
        super().handle_endtag(tag)


def filing_facts(content, url, cik, cutoff):
    parser=LocationFiling();parser.feed(content.decode('utf-8-sig'))
    sha=hashlib.sha256(content).hexdigest();result=[]
    for fact in parser.facts:
        context=parser.contexts.get(fact.get('contextref'));unit=parser.units.get(fact.get('unitref'))
        if not context or not unit or unit['divide']:continue
        location=None
        if context['typed']:
            locations=context.get('typed_locations',{})
            if set(locations)!={'us-gaap:StatementOfFinancialPositionLocationBalanceAxis'} or context['dimensions']:continue
            location=locations['us-gaap:StatementOfFinancialPositionLocationBalanceAxis']
            if location not in ('us-gaap:OtherLiabilitiesCurrent','us-gaap:OtherLiabilitiesNoncurrent','us-gaap:ShortTermInvestments','us-gaap:LongTermInvestments'):continue
        if context.get('identifier','').strip().lstrip('0')!=str(cik).lstrip('0'):continue
        end=context.get('instant') or context.get('enddate');v=numeric_fact(fact)
        if v is None or not end or end>cutoff:continue
        result.append({'value':v,'unit':unit['measure'].strip().split(':')[-1],
            'period_end':end,'period_start':context.get('startdate'),
            'dimensions':context['dimensions'] if location is None else {'typed:statement_location':location},
            'financial_statement_location':location,
            'concept':fact['name'],'row_label':fact.get('row_label',''),
            'source_url':url,'source_sha256':sha,'context_id':context['id']})
    return result


def observation(rows, concepts, end, unit, *, total=False):
    for concept in concepts:
        candidates=[r for r in rows if r['concept'].split(':')[-1]==concept and not r['dimensions']
            and r['period_end']==end and r['period_start'] is None and r['unit']==unit]
        if total and len({r['value'] for r in candidates})>1:
            # Some filings reuse one consolidated concept for current, noncurrent
            # and total rows. Only an explicit presented total can disambiguate it.
            candidates=[r for r in candidates if r['row_label'].lower().startswith('total')]
        values={r['value'] for r in candidates}
        if len(values)>1:return {'value':None,'status':'conflicting','definition':'Conflicting original contexts; no arbitrary first/last fact','candidates':candidates}
        if len(values)==1:return {**candidates[0],'status':'observed','definition':concept}
    return {'value':None,'status':'missing','period_end':end,'unit':unit,'definition':'Not evidenced in original consolidated contexts'}


def combine(items, definition, unit, end):
    missing=[k for k,v in items.items() if v.get('value') is None]
    return {'value':None if missing else sum(v['value'] for v in items.values()),'status':'missing' if missing else 'derived',
        'definition':definition,'unit':unit,'period_end':end,'inputs':items,'missing':missing}


def build_structure(payload, documents):
    ledger=payload['financial_ledger'];end=ledger['balance']['period_end'];ccy=ledger['currency'];cik=payload.get('issuer',{}).get('cik')
    rows=[]
    for doc in documents:
        if doc.get('content') and doc.get('url','').lower().endswith(('.htm','.html')):
            rows.extend(filing_facts(doc['content'],doc['url'],cik,payload.get('research_as_of') or end))
    metrics={k:observation(rows,concepts,end,'shares' if k=='shares_balance' else ccy,
        total=k in ('finance_leases','operating_leases')) for k,concepts in CONCEPTS.items()}
    for key,location in [('restricted_investments_current','us-gaap:ShortTermInvestments'),('restricted_investments_noncurrent','us-gaap:LongTermInvestments')]:
        candidates=[r for r in rows if r['concept'].split(':')[-1] in CONCEPTS[key] and r['period_end']==end
            and r['period_start'] is None and r['unit']==ccy and r.get('financial_statement_location')==location]
        if metrics[key]['status']=='missing' and len({r['value'] for r in candidates})==1:
            metrics[key]={**candidates[0],'status':'observed_scoped','definition':'Explicit restriction within documented investment location; not another asset to add'}
    # Keep exact current/native ledger observations if the original adapter is PDF.
    for target,key in [('cash','cash'),('debt_current','debt_current'),('debt_noncurrent','debt_noncurrent'),
        ('financial_debt_total','debt_total'),('investments_current','investments_current'),('minorities','nci')]:
        source=ledger['balance']['metrics'].get(key) or {}
        if metrics[target]['status']=='missing' and source.get('value') is not None and source.get('period_end')==end and source.get('currency')==ccy:
            metrics[target]={**source,'status':'observed' if source['quality']=='reported' else 'derived','unit':ccy}
    debt=metrics['financial_debt_total'];scope='reported_total'
    if debt['value'] is None:
        if metrics['debt_current']['value'] is not None:
            debt=combine({k:metrics[k] for k in ('debt_current','debt_noncurrent')},'All current borrowings + noncurrent debt',ccy,end);scope='current_plus_noncurrent'
        else:
            debt=combine({k:metrics[k] for k in ('long_term_debt_current','debt_noncurrent')},'LT debt including current portion; other short borrowing not certified',ccy,end);scope='long_term_subtotal'
    leases=metrics['finance_leases']
    if leases['value'] is None:
        leases=combine({k:metrics[k] for k in ('finance_leases_current','finance_leases_noncurrent')},'Finance leases current + noncurrent',ccy,end)
    # These obligations can overlap. A separate total is useful evidence but cannot
    # be added to debt without a disclosure of whether debt includes finance leases.
    inclusion=None;presentation={}
    # Explicit location of finance leases in other liabilities can establish
    # separation from the presented LT debt lines, without certifying other debt.
    for category,label in [('current','other current liabilities'),('noncurrent','other long-term liabilities')]:
        location='us-gaap:OtherLiabilitiesCurrent' if category=='current' else 'us-gaap:OtherLiabilitiesNoncurrent'
        candidates=[r for r in rows if r['concept']=='us-gaap:FinanceLeaseLiability'
            and r.get('financial_statement_location')==location
            and r['period_start'] is None and r['period_end']==end and r['unit']==ccy and r['row_label'].lower()==label]
        if len({r['value'] for r in candidates})==1:presentation[category]=candidates[0]
    if len(presentation)==2 and leases['value'] is not None and debt['value'] is not None:
        if abs(sum(r['value'] for r in presentation.values())-leases['value'])<=1:
            if metrics['debt_noncurrent']['value'] is not None and metrics['long_term_debt_current']['value'] is not None:inclusion=False
    identified_with_leases=debt_and_leases(debt['value'],leases['value'],debt_includes_leases=inclusion)
    funding=debt_and_leases(debt['value'],leases['value'],debt_includes_leases=inclusion) if scope!='long_term_subtotal' else None
    shares=ledger['shares'];basic=shares['weighted_basic'];diluted=shares['weighted_diluted']
    eps_increment=None
    if basic.get('value') is not None and diluted.get('value') is not None and basic.get('period_start')==diluted.get('period_start') and basic.get('period_end')==diluted.get('period_end') and diluted['value']>=basic['value']:
        eps_increment=diluted['value']-basic['value']
    covers=[r for r in rows if r['concept']=='dei:EntityCommonStockSharesOutstanding' and r['unit']=='shares' and r['period_start'] is None and end<=r['period_end']]
    latest=max((r['period_end'] for r in covers),default=None);covers=[r for r in covers if r['period_end']==latest]
    class_values={}
    for row in covers:
        dims=row['dimensions']
        if dims and set(dims)!={'us-gaap:StatementClassOfStockAxis'}:continue
        key=tuple(sorted(dims.items()));class_values.setdefault(key,[]).append(row)
    cover_complete=bool(class_values) and all(len({r['value'] for r in rs})==1 for rs in class_values.values())
    point=None
    # A consolidated DEI cover fact cannot be added again to its classes.
    if cover_complete:
        selected=[class_values[()][0]] if () in class_values else [rs[0] for rs in class_values.values()]
        point={'value':sum(r['value'] for r in selected),'status':'observed' if len(selected)==1 else 'derived_class_sum_not_rights_equivalence',
            'period_end':latest,'unit':'shares','components':selected,'class_rights_verified':len(selected)==1 and not selected[0]['dimensions']}
    else:point=shares['outstanding']
    known={'debt_carrying':debt,'debt_scope':scope,'finance_leases':leases,'funding_debt_complete':funding,'debt_includes_finance_leases':inclusion,
        'identified_debt_and_leases_subtotal':identified_with_leases,'finance_lease_presentation':presentation,
        'lease_policy':'Operating lease expense remains in EBIT; do not subtract operating liability again. Finance leases require inclusion reconciliation and noncash CAPEX reconciliation.',
        'point_shares':point,'eps_dilution_increment':{'value':eps_increment,'unit':'shares','status':'historical_weighted_not_point_in_time',
            'basic':basic,'diluted':diluted,'definition':'Historical diluted minus basic weighted EPS denominator; not new issuances or a current fully diluted share count'},
        'metrics':metrics,'balance_date':end,'currency':ccy,'schema_version':'capital-structure-v1'}
    included=metrics['cash_including_restricted']['value'];cash=metrics['cash']['value']
    known['cash_reconciliation']={'cash_separately_reported':cash,'cash_including_restricted':included,
        'restricted_difference':included-cash if cash is not None and included is not None and included>=cash else None,
        'definition':'Difference of two reported scopes; not proof that all cash is available or excess.'}
    # Dated grant envelopes are supplemental evidence, not EPS averages. Prefer a
    # true consolidated total; otherwise retain only non-overlapping award types.
    award_names={'nonvested':['ShareBasedCompensationArrangementByShareBasedPaymentAwardEquityInstrumentsOtherThanOptionsNonvestedNumber',
        'ShareBasedCompensationArrangementByShareBasedPaymentAwardNonOptionEquityInstrumentsOutstandingNumber'],
        'available':['ShareBasedCompensationArrangementByShareBasedPaymentAwardNumberOfSharesAvailableForGrant']}
    awards={}
    for kind,names in award_names.items():
        candidates=[r for r in rows if r['concept'].split(':')[-1] in names and r['unit']=='shares' and r['period_end']<=end
            and (date.fromisoformat(end)-date.fromisoformat(r['period_end'])).days<=185
            and set(r['dimensions'])<= {'us-gaap:AwardTypeAxis'}]
        latest=max((r['period_end'] for r in candidates),default=None);candidates=[r for r in candidates if r['period_end']==latest]
        if any(not r['dimensions'] for r in candidates):candidates=[r for r in candidates if not r['dimensions']]
        grouped={}
        for r in candidates:grouped.setdefault(tuple(sorted(r['dimensions'].items())),[]).append(r)
        if grouped and all(len({r['value'] for r in items})==1 for items in grouped.values()):
            chosen=[items[0] for items in grouped.values()];awards[kind]={'value':sum(r['value'] for r in chosen),'unit':'shares','period_end':latest,'components':chosen,
                'status':'observed_envelope_not_current_fully_diluted_count'}
    known['award_envelope']=awards
    # Exact FY + YTD - prior YTD for noncash lease CAPEX; no quarterly/YTD mix.
    periods=(ledger.get('ttm') or {}).get('source_periods')
    if periods is None and ledger.get('ttm'):periods={'annual':[ledger['ttm']['start'],ledger['ttm']['end']]}
    lease_inputs={}
    for name,(start,finish) in (periods or {}).items():
        candidates=[r for r in rows if r['concept']=='us-gaap:RightOfUseAssetObtainedInExchangeForFinanceLeaseLiability' and not r['dimensions']
            and r['period_start']==start and r['period_end']==finish and r['unit']==ccy]
        if len({r['value'] for r in candidates})==1:lease_inputs[name]=candidates[0]
    addition=None
    if set(lease_inputs)=={'annual','current','previous'}:addition=lease_inputs['annual']['value']+lease_inputs['current']['value']-lease_inputs['previous']['value']
    elif set(lease_inputs)=={'annual'} and len(periods or {})==1:addition=lease_inputs['annual']['value']
    known['finance_lease_additions_ttm']={'value':addition,'inputs':lease_inputs,'unit':ccy,
        'definition':'Noncash finance-lease additions; FY + current YTD - prior YTD, same fiscal periods'}
    return known


def bridge_analysis(payload, structure, cases):
    """Expose every arithmetic step and unverified economic policy; never fill gaps."""
    end=structure['balance_date'];ccy=structure['currency'];metrics=structure['metrics'];debt=structure['debt_carrying']
    cash=metrics['cash']['value'];invest=metrics['investments_current']['value'];restricted=metrics['restricted_investments_current']['value']
    result={'schema_version':'equity-bridge-analysis-v1','currency':ccy,'period_end':end,
        'evidence':metrics,'debt':debt,'finance_leases':structure['finance_leases'],
        'point_shares':structure['point_shares'],'eps_dilution_increment':structure['eps_dilution_increment'],
        'steps':{},'admissible':False,'per_share_range':None,
        'pending':['Operating/excess cash policy and restrictions require documented classification',
            'Investment valuation, restrictions, strategic status and tax basis not reconciled',
            'Finance-lease/debt inclusion and noncash lease investment not reconciled',
            'Noncontrolling, preferred and other economic claims: absence is not zero',
            'Point-in-time dilution, awards/strike prices and class economic rights not verified']}
    # Describe the actual issuer's evidence, never say the issuer failed to disclose
    # something merely because the current adapter cannot establish it.
    pending=['Caja excedente: la reserva es una hipótesis; disponibilidad y restricciones no certificadas.']
    pending.append('Deuda '+str(debt['value'])+' '+ccy+': '+structure['debt_scope']+'; falta certificar alcance completo y valor de mercado/inclusión de leases.')
    pending.append('Leases financieros '+str(structure['finance_leases']['value'])+' '+ccy+': conciliar inclusión en deuda e inversión no monetaria; no sumar dos veces.')
    restriction=metrics['restricted_investments_total']['value']
    pending.append('Inversiones: '+('restricción observada '+str(restriction)+' '+ccy+'; ' if restriction is not None else '')+'no se certifican valor económico, disponibilidad y tributación neta.')
    pending.append('Minoritarios, preferentes y otros derechos no certificados; un tag ausente no acredita cero.')
    pending.append('Dilución puntual no certificada: promedio EPS no sustituye inventario de RSU/opciones/strikes.'+(' Suma de clases observada; derechos económicos entre clases no verificados.' if structure['point_shares'].get('status')=='derived_class_sum_not_rights_equivalence' else ''))
    result['pending']=pending;result['cash_reconciliation']=structure['cash_reconciliation']
    result['identified_debt_and_leases_subtotal']=structure['identified_debt_and_leases_subtotal']
    result['lease_inclusion']=structure['debt_includes_finance_leases']
    for name,case in cases.items():
        ev=case.get('unlevered_ev')
        if ev is None:continue
        reserve=case.get('opening_operating_cash_reserve')
        # A partial sum is never labeled equity value. Unknown investments are not
        # silently added or omitted to produce a complete price per share.
        result['steps'][name]={'enterprise_value':ev,'cash_observed':cash,'operating_reserve_assumption':reserve,
            'cash_excess_conditional':max(0,cash-reserve) if cash is not None and reserve is not None else None,
            'investments_current_observed':invest,'restricted_investments_current':restricted,
            'debt_identified_carrying':debt['value'],'finance_leases_observed':structure['finance_leases']['value'],
            'identified_debt_and_leases_subtotal':structure['identified_debt_and_leases_subtotal'],
            'equity_value':None,'fair_value_per_share':None,'status':'incomplete_bridge'}
    return result
