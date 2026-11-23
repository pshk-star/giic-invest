import type {EodhdDetails} from '../components/ValuationLevels';
import type {Assessment} from '../components/UniverseResearch';
import type { FinancialLedger } from '../core/financial-ledger';
export interface ResearchQuote {
    price_usd: number | null;
    as_of: string | null;
    source: string;
}
export interface CatalogCompany {
    assessment?:Assessment;
    research_state?:string;
    ticker: string;
    snapshot_id: string;
    issuer: {
        name: string;
        industry?: string;
        source?: string;
    };
    currency: string;
    balance_date: string;
    ttm_start: string | null;
    ttm_end: string | null;
    revenue: number | null;
    net_income: number | null;
    cfo: number | null;
    capex: number | null;
    fcf: number | null;
    roic: number | null;
    debt: number | null;
    debt_scope: string;
    factors: Record<string, number | null>;
    growth_period: [
        string,
        string
    ] | null;
    quote: ResearchQuote | null;
    relative_score: number | null;
    comparison_count: number;
    factor_coverage: number;
    factor_percentiles: Record<string, number>;
    valuation_status: string;
    blocking_reasons: string[];
    actionable: false;
}
export interface Catalog {
    valuation_levels?:Record<string,number>;
    total?:number;universe_size?:number;documented_companies?:number;has_more?:boolean;offset?:number;limit?:number;
    companies: CatalogCompany[];
    policy: {
        definition: string;
        missing_policy: string;
        factor_weights: Record<string, number>;
    };
}
export interface ResearchResponse {
    valuation_assessment?:Assessment|null;research_state?:string;
    snapshot_id: string;
    research: {
        provider_eodhd?:EodhdDetails;
        financial_ledger: FinancialLedger;
        issuer?: CatalogCompany['issuer'];
        quote?: ResearchQuote;
    };
}
export interface ScenarioParams {
    wacc: number;
    growth_initial: number;
    growth_terminal: number;
    roiic_initial: number;
}
export interface ScenarioResult {
    sensitivity?: {
        wacc: number;
        growth_terminal: number;
        enterprise_value: number | null;
        reason: string | null;
    }[];
    assumptions: ScenarioParams;
    enterprise_value: number;
    equity_value: number | null;
    fair_value_per_listed_unit_usd: number | null;
    explicit_pv: number;
    terminal_pv: number;
    terminal_weight: number;
    terminal_roiic_assumed: number;
    projection: Record<string, number>[];
    currency: string;
    actionable: false;
    methodology_validated: false;
    blocking_reasons: string[];
    definition: string;
    snapshot_id: string;
}
export type ScenarioLoader = (params: ScenarioParams) => Promise<ScenarioResult>;
export interface Position {
    ticker: string;
    quantity: number;
    average_cost_usd: number | null;
    unrealized_pnl_usd?: number | null;
    quote: ResearchQuote | null;
    market_value_usd: number | null;
    equity_weight: number | null;
    portfolio_weight?: number | null;
}
export interface Portfolio {
    cash_weight?: number | null;
    industry_exposure?: Record<string, number> | null;
    positions: Position[];
    cash_usd: number | null;
    equity_value_usd: number | null;
    known_equity_subtotal_usd: number;
    nav_usd: number | null;
    unpriced_tickers: string[];
    max_equity_weight: number | null;
    equity_hhi: number | null;
    actionable: false;
}
export interface Impact {
    before: Portfolio;
    after: Portfolio;
    simulated_cost_usd: number;
    funding: string;
    persisted: false;
    actionable: false;
    valuation_authorized: false;
    limitations: string[];
}
export function amount(v: number | null | undefined, unit = 'USD') { return v == null || !Number.isFinite(v) ? 'No disponible' : new Intl.NumberFormat('es-MX', { maximumFractionDigits: 2 }).format(v) + ' ' + unit; }
export function percent(v: number | null | undefined) { return v == null || !Number.isFinite(v) ? 'No disponible' : new Intl.NumberFormat('es-MX', { style: 'percent', maximumFractionDigits: 2 }).format(v); }

export interface SavedHypothesis {id:string;label:string;snapshot_id:string;created_at:string;result:ScenarioResult;actionable:false;methodology_validated:false}
export interface Hypotheses {hypotheses:SavedHypothesis[];actionable:false}
