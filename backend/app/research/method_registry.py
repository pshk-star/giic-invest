"""Economic routing by official SIC and observed performance, never ticker allowlists."""
from app.research.valuation_engine import SECTOR_METHOD


def select_method(issuer,ledger=None):
    try:sic=int(issuer.get('sic'))
    except (TypeError,ValueError):sic=None
    sector=None;kind='not_valuable';reason='Clasificación económica oficial ausente'
    if sic==6798:sector='reit';kind='ffo_nav';reason='REIT: inmuebles/FFO y derechos patrimoniales, no FCFF industrial'
    elif sic and 6000<=sic<=6199:sector='banks';kind='residual_income';reason='Intermediación financiera: common equity/ingreso residual; deuda es insumo operativo'
    elif sic and 6300<=sic<=6399:sector='insurance';kind='residual_income';reason='Seguros: solvencia, common equity e ingreso residual; reservas no son deuda industrial'
    elif sic and (6200<=sic<=6299 or 6700<=sic<=6799):reason='Vehículo/servicio financiero requiere identificación y método específico'
    elif sic and (1000<=sic<=1499 or 2900<=sic<=2999 or 3300<=sic<=3399 or sic in (3531,3532)):
        sector='energy' if sic<=1499 or sic//100==29 else 'cyclical';kind='normalized_fcff';reason='Actividad cíclica: normalizar márgenes/flujos sobre historia amplia'
    elif sic and (100<=sic<=5999 or 7000<=sic<=8999):kind='fcff';reason='Negocio operativo: FCFF por drivers, reinversión y descuento en su moneda'
    method=SECTOR_METHOD.get(sector,('FCFF',True))[0] if kind!='not_valuable' else 'diagnostic'
    if kind=='normalized_fcff':method='normalized FCFF'
    metrics=((ledger or {}).get('ttm') or {}).get('metrics',{})
    nopat=(metrics.get('nopat') or {}).get('value')
    recovery=nopat is not None and nopat<=0 and kind in ('fcff','normalized_fcff')
    if recovery:reason+='; NOPAT no positivo: recuperación requiere hipótesis prospectivas, no extrapolación automática'
    return {'method':method,'framework':kind,'official_sic':sic,'reason':reason,
        'recovery_required':recovery,'normalization_required':kind=='normalized_fcff',
        'factor_family':'operating' if kind in ('fcff','normalized_fcff') else 'specialized',
        'registry_version':'sic-economic-v1'}


def industry_for_sic(sic):
    try:sic=int(sic)
    except (TypeError,ValueError):return None
    if sic==6798:return 'R.E.I.T.'
    if 6000<=sic<=6099:return 'Bank (Money Center)'
    if 6300<=sic<=6399:return 'Insurance (Prop/Cas.)'
    if sic==3674:return 'Semiconductor'
    if sic==7372:return 'Software (System & Application)'
    if 7370<=sic<=7379:return 'Computer Services'
    if sic==2836:return 'Drugs (Biotechnology)'
    if 2830<=sic<=2839:return 'Drugs (Pharmaceutical)'
    if 2080<=sic<=2089:return 'Beverage (Soft)'
    if 2840<=sic<=2849:return 'Household Products'
    if 1300<=sic<=1399:return 'Oil/Gas (Production and Exploration)'
    if 2900<=sic<=2999:return 'Oil/Gas (Integrated)'
    if 3500<=sic<=3599:return 'Machinery'
    if 3570<=sic<=3579:return 'Computers/Peripherals'
    if 3600<=sic<=3699:return 'Electrical Equipment'
    if 3700<=sic<=3799:return 'Aerospace/Defense'
    if 1000<=sic<=1299 or 3300<=sic<=3399:return 'Metals & Mining'
    if 2800<=sic<=2829 or 2850<=sic<=2899:return 'Chemical (Specialty)'
    if 4900<=sic<=4999:return 'Utility (General)'
    if 4500<=sic<=4599:return 'Air Transport'
    if 5200<=sic<=5299:return 'Retail (Building Supply)'
    if 5800<=sic<=5899:return 'Restaurant/Dining'
    if 5900<=sic<=5999:return 'Retail (Special Lines)'
    if 7800<=sic<=7999:return 'Entertainment'
    if sic==7389:return 'Business & Consumer Services'
    if 2000<=sic<=2099:return 'Food Processing'
    if 5300<=sic<=5399:return 'Retail (General)'
    return None
