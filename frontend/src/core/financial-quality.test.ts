import {it,expect} from 'vitest';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {FinancialQualityView} from '../components/FinancialQualityView';
import {isFinancialQuality,type FinancialQuality} from './financial-quality';
import evidence from '../../../docs/evidence/research-five-2026-11-19.json';

it.each(Object.entries(evidence.companies))('renders real official evidence for %s without hiding missing values',(ticker,company)=>{
 const report=company.financial_quality as unknown as FinancialQuality;
 expect(isFinancialQuality(report,ticker)).toBe(true);
 const html=renderToStaticMarkup(createElement(FinancialQualityView,{report}));
 expect(html).toContain(ticker);
 expect(html).toContain('https://www.sec.gov/Archives/edgar/data/');
 expect(html).toContain('Valoración bloqueada por datos');
 expect(html).toContain('La investigación documentada permanece disponible');
 expect(html).toContain('No disponible');
 expect(html).toContain('OCF − CAPEX');
 const c=report.metrics.revenue.official!;
 expect(html).toContain(c.period_end);
 expect(html).toContain(c.unit);
 expect(html).toContain(new Intl.NumberFormat('es-MX',{maximumFractionDigits:2}).format(c.value));
});
it('rejects malformed and cross-ticker evidence instead of treating it as verified',()=>{
 expect(isFinancialQuality({schema_version:'financial-quality-v1',ticker:'NVDA',metrics:null},'NVDA')).toBe(false);
 expect(isFinancialQuality(evidence.companies.TSM.financial_quality,'NVDA')).toBe(false);
});
