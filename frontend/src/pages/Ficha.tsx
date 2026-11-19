import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Panel } from "../components/Panel";
import {
  getCorporateActions, getFundamentals, getInstruments, getInstrumentIdentity, getLatestRun,
  getLatestScan, getPrices, getPriceHistory, getPredictionsByTicker, getQuotes, getTransactions,
  type InstrumentIdentity, type PredictionRow, type PriceBar, type QuoteRow, type ScanRow,
} from "../data";
import { QuoteView } from "../components/Quote";
import { PriceChart } from "../components/PriceChart";
import type { FinancialQuality } from "../core/financial-quality";
import { CompanyResearch } from "../components/CompanyResearch";
import { PriceProjection } from "../components/PriceProjection";
import { derivePositions, portfolioTotals } from "../core/portfolio-tx";
import {
  type FundamentalsPayload, type ScanFactors, factorExplanation,
  impliedFcfGrowth, missingFundamentals, peerMedian, riskFlags,
} from "../core/valuation";
import { money, moneyScale, num, pct } from "../format";

const EMPTY_F: FundamentalsPayload = {
  pe_ttm: null, pe_forward: null, ev_ebitda: null, fcf_yield: null, roic: null, roe: null,
  rev_growth_yoy: null, eps_growth_yoy: null, net_margin: null, debt_to_equity: null, market_cap: null,
};

const todayISO = () => new Date().toISOString().slice(0, 10);

// Identidad del instrumento (vista; se enriquece con CIK/FIGI tras aplicar 0012 + job).
const COMMODITY_TK = ["GLD", "SLV", "IAU", "PPLT", "PALL", "SGOL", "SIVR"];
const ADR_SEED: Record<string, number> = { TSM: 5, ASML: 1, NVO: 1, TM: 5, BABA: 8, SONY: 1 };
function deriveInstrumentType(ticker: string, assetClass: string | null, quoteCcy: string | null, reportCcy: string | null | undefined): string {
  const t = ticker.toUpperCase(), ac = (assetClass ?? "").toLowerCase();
  if (COMMODITY_TK.includes(t) || ac === "commodity") return "Materia prima (ETF)";
  if (ac === "etf" || ac === "fund" || ac === "etn" || ac === "mutualfund") return "ETF";
  if (ac === "equity") return (reportCcy && quoteCcy && reportCcy !== quoteCcy) ? "ADR/GDR (emisor extranjero)" : "Acción";
  return "—";
}

function Bar({ v, tone = "bg-term-accent" }: { v: number; tone?: string }) {
  return (
    <div className="h-1.5 w-full rounded bg-term-panel2">
      <div className={`h-full rounded ${tone}`} style={{ width: `${Math.max(0, Math.min(100, v))}%` }} />
    </div>
  );
}

export function StockFiche({ ticker: rawTicker, embedded = false }: { ticker: string; embedded?: boolean }) {
  const ticker = (rawTicker ?? "").toUpperCase();
  const [preds, setPreds] = useState<PredictionRow[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [sourceErrors, setSourceErrors] = useState<string[]>([]);
  const [researchQuality,setResearchQuality] = useState<FinancialQuality>();
  const [researchRefresh,setResearchRefresh] = useState(0);
  const [name, setName] = useState<string | null>(null);
  const [assetClass, setAssetClass] = useState<string | null>(null);
  const [exchange, setExchange] = useState<string | null>(null);
  const [sector, setSector] = useState<string | null>(null);
  const [quoteCcy, setQuoteCcy] = useState<string | null>(null);
  const [identity, setIdentity] = useState<InstrumentIdentity | null>(null);
  const [price, setPrice] = useState<number | null>(null);
  const [priceAsOf, setPriceAsOf] = useState<string | null>(null);
  const [quote, setQuote] = useState<QuoteRow | null>(null);
  const [hist, setHist] = useState<PriceBar[]>([]);
  const [spy, setSpy] = useState<PriceBar[]>([]);
  const [qqq, setQqq] = useState<PriceBar[]>([]);
  const [fund, setFund] = useState<FundamentalsPayload>(EMPTY_F);
  const [peers, setPeers] = useState<FundamentalsPayload[]>([]);
  const [peerCount, setPeerCount] = useState(0);
  const [companyScan, setCompanyScan] = useState<ScanRow | null>(null);
  const [scanAsOf, setScanAsOf] = useState<string | null>(null);
  const [held, setHeld] = useState<{ weight: number; qty: number } | null>(null);
  const [reqReturn, setReqReturn] = useState(0.09);

  useEffect(() => {
    let active = true;
    (async () => {
      setLoaded(false); setErr(null); setFund(EMPTY_F); setHeld(null); setSourceErrors([]); setResearchQuality(undefined);
      const failures:string[]=[];
      const read = async <T,>(name:string,promise:Promise<T>,fallback:T):Promise<T> => {
        try {return await promise;} catch(e){failures.push(`${name}: ${e instanceof Error?e.message:(e as {message?:string})?.message??String(e)}`);return fallback;}
      };
      const [scanAll, instMap, priceMap, quoteMap, run, txns, h, hSpy, hQqq, pr, identMap] = await Promise.all([
        read("Scanner",getLatestScan(),[]), read("Identidad básica",getInstruments([ticker]),{}), read("Precio",getPrices([ticker]),{}), read("Cotización",getQuotes([ticker]),{}),
        read("Corrida scanner",getLatestRun(),null), read("Transacciones",getTransactions(),[]),
        read("Historial",getPriceHistory(ticker),[]), read("Benchmark SPY",getPriceHistory("SPY"),[]), read("Benchmark QQQ",getPriceHistory("QQQ"),[]),
        read("Proyecciones",getPredictionsByTicker(ticker),[]), read("Identidad",getInstrumentIdentity([ticker]),{}),
      ]);
      if (!active) return;
      setPreds(pr);
      setIdentity(identMap[ticker] ?? null);
      setQuote(quoteMap[ticker] ?? null);
      setHist(h); setSpy(hSpy); setQqq(hQqq);
      const meta = instMap[ticker];
      const cScan = scanAll.find((r) => r.ticker.toUpperCase() === ticker) ?? null;
      const sec = meta?.sector ?? cScan?.sector ?? null;
      setName(meta?.name ?? null);
      setAssetClass(meta?.asset_class ?? null);
      setExchange(meta?.exchange ?? null);
      setQuoteCcy(meta?.currency ?? null);
      setSector(sec);
      setPrice(priceMap[ticker]?.close ?? null);
      setPriceAsOf(priceMap[ticker]?.as_of ?? null);
      setCompanyScan(cScan);
      setScanAsOf(run?.as_of ?? null);

      const peerTickers = scanAll.filter((r) => r.sector === sec && r.ticker.toUpperCase() !== ticker).map((r) => r.ticker);
      setPeerCount(peerTickers.length);
      const fundMap = await read("Fundamentales",getFundamentals([ticker, ...peerTickers]),{});
      if (!active) return;
      setFund(fundMap[ticker] ?? EMPTY_F);
      setPeers(peerTickers.map((t) => fundMap[t]).filter((x): x is FundamentalsPayload => !!x));

      // ¿Está en tu cartera? Peso real.
      if (txns.some((t) => t.ticker.toUpperCase() === ticker)) {
        const all = Array.from(new Set(txns.map((t) => t.ticker.toUpperCase())));
        const [pr, inst, ca] = await Promise.all([read("Precios de cartera",getPrices(all),{}), read("Instrumentos de cartera",getInstruments(all),{}), read("Splits de cartera",getCorporateActions(all),[])]);
        if (!active) return;
        const pos = derivePositions(txns, pr, inst, ca);
        const totals = portfolioTotals(pos);
        const mine = pos.find((p) => p.ticker === ticker && p.qty > 1e-9);
        if (mine) setHeld({ weight: totals.weights[ticker] ?? 0, qty: mine.qty });
      }
      setSourceErrors(failures);
      setLoaded(true);
    })().catch((e) => {if(active)setErr(String(e));});
    return () => {active=false;};
  }, [ticker,researchRefresh]);

  const isEtf = ["etf", "fund", "etn", "mutualfund"].includes((assetClass ?? "").toLowerCase());

  const peerPE = useMemo(() => peerMedian(peers, "pe_ttm"), [peers]);
  const peerFcf = useMemo(() => peerMedian(peers, "fcf_yield"), [peers]);
  const peerRoe = useMemo(() => peerMedian(peers, "roe", false), [peers]);
  const peerMargin = useMemo(() => peerMedian(peers, "net_margin", false), [peers]);
  const peerGrowth = useMemo(() => peerMedian(peers, "rev_growth_yoy", false), [peers]);

  const scanFactors: ScanFactors | null = companyScan
    ? {
        composite: companyScan.composite,
        value: companyScan.factor_value, quality: companyScan.factor_quality,
        growth: companyScan.factor_growth, momentum: companyScan.factor_momentum,
        low_risk: companyScan.factor_low_risk, tags: companyScan.tags ?? [],
      }
    : null;

  const impliedG = impliedFcfGrowth(fund.fcf_yield, reqReturn);
  const risks = [...riskFlags(fund, peerPE, scanFactors), ...(researchQuality?.blocking_reasons??[]).map(r=>`Calidad financiera: ${r}`)];
  const missing = missingFundamentals(fund);

  if (err) return <p className="text-sm text-term-crit">{err}</p>;
  if (!loaded) return <p className="text-sm text-term-muted">Cargando {ticker}…</p>;

  const factors: Array<[string, number | null]> = [
    ["value", companyScan?.factor_value ?? null], ["quality", companyScan?.factor_quality ?? null],
    ["growth", companyScan?.factor_growth ?? null], ["momentum", companyScan?.factor_momentum ?? null],
    ["low_risk", companyScan?.factor_low_risk ?? null],
  ];

  return (
    <div className="grid gap-4">
      {!!sourceErrors.length&&<div role="alert" className="text-sm text-term-warn">Algunas fuentes no están disponibles; los datos restantes siguen accesibles.<ul>{sourceErrors.map(s=><li key={s}>{s}</li>)}</ul></div>}
      {!embedded && <Link to="/research" className="text-xs text-term-muted hover:text-term-fg">← Research</Link>}

      <Panel title="Ficha de la empresa">
        <div className="flex flex-wrap items-baseline justify-between gap-3">
          <div>
            <div className="font-mono text-2xl font-bold text-term-fg">{ticker}</div>
            <div className="text-sm text-term-muted">
              {name ?? "Nombre no disponible"} · {sector ?? "sector n/d"} · {assetClass ?? "?"}{exchange ? ` · ${exchange}` : ""}
            </div>
          </div>
          <div className="text-right">
            {quote
              ? <QuoteView q={quote} />
              : <>
                  <div className="font-mono text-xl tabnum text-term-fg">{price !== null ? money(price) : <span className="text-term-warn">pendiente</span>}</div>
                  <div className="text-[10px] text-term-faint">{priceAsOf ? `precio de mercado · al ${priceAsOf}` : "sin precio aún"}</div>
                </>}
          </div>
        </div>
        {held && (
          <p className="mt-2 text-xs text-term-good">
            En tu cartera: {num(held.qty, 2)} unidades · peso {pct(held.weight)} del total.
          </p>
        )}
      </Panel>

      <Panel title="Identificación del instrumento"
        right={identity ? <span className="text-xs text-term-faint">persistido · {identity.identity_as_of ?? "s/f"}</span> : <span className="text-xs text-term-warn">no persistido aún</span>}>
        {(() => {
          // Prefiere datos PERSISTIDOS (0012); si faltan, deriva (sin inventar).
          const typeMap: Record<string, string> = {
            stock: "Acción", adr: "ADR/GDR (emisor extranjero)", gdr: "GDR",
            etf: "ETF", commodity_etf: "Materia prima (ETF)", reit: "REIT", cash: "Efectivo", unknown: "—",
          };
          const t = identity?.instrument_type ? (typeMap[identity.instrument_type] ?? identity.instrument_type)
            : deriveInstrumentType(ticker, assetClass, quoteCcy, fund.currency);
          const quote = identity?.quote_currency ?? quoteCcy;
          const report = identity?.report_currency ?? fund.currency ?? null;
          const adr = identity?.adr_ratio ?? ADR_SEED[ticker.toUpperCase()] ?? null;
          const idj = identity?.identity ?? {};
          const idStat = (k: string): string => {
            const e = idj[k]; if (!e) return "—";
            if (e.value) return `${String(e.value)}${e.source ? ` · ${e.source}` : ""}`;
            return e.status === "unavailable" ? "no disponible" : (e.status ?? "—");
          };
          const issuerSrc = idj["country_issuer"]?.source;
          const row = (k: string, v: string | JSX.Element) => (
            <div className="flex justify-between gap-3 border-b border-term-border py-1 last:border-0">
              <span className="text-term-muted">{k}</span><span className="text-right text-term-fg">{v}</span>
            </div>
          );
          return (
            <div className="grid gap-2 text-sm sm:grid-cols-2">
              <div>
                {row("Nombre", name ?? "—")}
                {row("Tipo", t)}
                {row("País del emisor", identity?.country_issuer ? `${identity.country_issuer}${issuerSrc ? ` · ${issuerSrc}` : ""}` : "no disponible")}
                {row("Mercado de cotización", `${identity?.country_listing ?? "—"}${exchange ? ` · ${exchange}` : ""}`)}
                {row("Relación ADR", adr != null ? `1 ADR = ${adr} ordinaria(s)` : (t.startsWith("ADR") ? "no verificada" : "no aplica"))}
              </div>
              <div>
                {row("Moneda de cotización", quote ?? "—")}
                {row("Moneda de reporte", report ?? (assetClass === "equity" ? "—" : "n/a"))}
                {row("CIK", idStat("cik"))}
                {row("FIGI", idStat("figi"))}
                {row("ISIN / LEI", `${idStat("isin")} / ${idStat("lei")}`)}
              </div>
            </div>
          );
        })()}
        <p className="mt-2 text-[11px] text-term-faint">
          Identidad resuelta automáticamente (Yahoo meta + SEC EDGAR + OpenFIGI), sin listas fijas, y persistida en
          Supabase. País del <b>emisor</b> (domicilio) distinto del <b>mercado de cotización</b>. Lo no disponible
          (p. ej. ISIN/LEI sin fuente gratuita fiable) se marca como tal; nunca se inventa.
        </p>
      </Panel>

      <Panel title="Precio histórico">
        <PriceChart
          primary={{ label: ticker, bars: hist, color: "#5eead4" }}
          benchmarks={[
            { label: "S&P 500 (SPY)", bars: spy, color: "#94a3b8" },
            { label: "Nasdaq-100 (QQQ)", bars: qqq, color: "#fbbf24" },
          ]}
        />
        {hist.length > 0 && (
          <p className="mt-1 text-[10px] text-term-faint">
            Cierre ajustado (splits y dividendos). Último punto: {money(hist[hist.length - 1].close)} al {hist[hist.length - 1].as_of}.
            El «precio de mercado» de arriba es la cotización del día ({priceAsOf ?? "s/f"}); por eso puede diferir del último cierre del gráfico.
          </p>
        )}
      </Panel>

      <Panel title="Proyecciones del modelo (experimental)">
        {preds.length === 0 ? (
          <div className="text-sm">
            <p className="text-term-warn">Sin cobertura del modelo experimental A/B/C para {ticker}.</p>
            <p className="mt-1 text-term-muted">
              No hay una proyección disponible y validada para este instrumento. El histórico y los
              fundamentales se muestran únicamente cuando las fuentes los aportan; no se fabrican predicciones.

            </p>
          </div>
        ) : (
          <>
            <div className="mb-2 rounded-lg border border-term-warn/40 bg-term-warn/10 px-3 py-2 text-xs text-term-warn">
              <strong>EXPERIMENTAL · NO VALIDADO.</strong> El retorno es <b>relativo</b> al universo equiponderado,
              no el retorno absoluto del activo. Por eso <b>no se deriva un precio objetivo</b>.
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[520px] text-sm">
                <thead>
                  <tr className="text-left text-xs uppercase text-term-muted">
                    <th className="py-1.5">Horizonte</th><th>Modelo</th>
                    <th className="text-right">Retorno rel. previsto</th>
                    <th className="text-right">Percentil</th><th>Evalúa en</th><th>Estado</th>
                  </tr>
                </thead>
                <tbody>
                  {preds.map((p) => {
                    const matured = p.evaluate_on <= todayISO();
                    const rr = p.prediction?.rel_return;
                    const prc = p.prediction?.pct_rank;
                    return (
                      <tr key={`${p.model_version}-${p.horizon_sessions}`} className="border-b border-term-border last:border-0">
                        <td className="py-2 tabnum">{p.horizon_sessions} ses.</td>
                        <td className="text-term-muted">{p.model_name} <span className="text-term-faint">{p.model_version}</span></td>
                        <td className={`text-right tabnum ${rr != null && rr >= 0 ? "text-term-good" : "text-term-crit"}`}>
                          {rr != null ? `${rr >= 0 ? "+" : ""}${(rr * 100).toFixed(2)}%` : "—"}
                        </td>
                        <td className="text-right tabnum">{prc != null ? num(prc * 100, 0) : "—"}</td>
                        <td className="tabnum">{p.evaluate_on}</td>
                        <td>{matured
                          ? <span className="text-term-good">madura</span>
                          : <span className="text-term-muted">pendiente</span>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="mt-2 grid gap-1 text-xs text-term-faint">
              <p><b className="text-term-muted">Cómo leerlo:</b> "+2%" quiere decir que el modelo prevé que {ticker} rinda ~2 puntos porcentuales por encima del promedio del universo en ese horizonte — no que suba 2% en absoluto.</p>
              <p><b className="text-term-muted">Sin precio objetivo:</b> una estimación relativa no define un precio absoluto; convertirla lo sería incorrecto.</p>
              <p><b className="text-term-muted">Percentil:</b> posición del activo dentro del universo ese día (100 = mejor previsto).</p>
              <p><b className="text-term-muted">Limitaciones:</b> modelos A/B experimentales, sin ventaja estadística demostrada sobre el equiponderado; universo con sesgo de supervivencia; evaluación prospectiva aún sin madurar.</p>
            </div>
          </>
        )}
      </Panel>

      {isEtf ? (
        <Panel title="Instrumento diversificado (ETF)">
          <p className="text-sm text-term-muted">
            Es un ETF: no aplican fundamentales por empresa (EDGAR no los publica). La valoración
            relativa por múltiplos no corresponde. Abajo sí ves los factores del scanner y el precio.
          </p>
        </Panel>
      ) : (
        <>
          <CompanyResearch ticker={ticker} fund={fund} onQuality={setResearchQuality} onRefresh={()=>setResearchRefresh(n=>n+1)} />
          <div className="text-[11px] text-term-faint px-1">
            Market cap {moneyScale(fund.market_cap)} (USD; para ADR = precio × acciones ordinarias / ratio ADR).
            {fund.currency && fund.currency !== "USD" && " Márgenes/ROE/crecimientos son adimensionales; P/E y market cap en USD."}
          </div>


          <PriceProjection ticker={ticker} price={price} bars={hist} hasModelSignal={preds.length > 0} />

          <Panel title="Valoración relativa por múltiplos (complementaria · comparables del sector)">
            {peerCount === 0 ? (
              <p className="text-sm text-term-muted">Sin pares en el universo del scanner para este sector: no se puede comparar.</p>
            ) : (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[480px] text-sm">
                    <thead>
                      <tr className="border-b border-term-border text-left text-xs uppercase text-term-muted">
                        <th className="py-2">Métrica</th><th className="text-right">{ticker}</th>
                        <th className="text-right">Mediana sector</th>
                      </tr>
                    </thead>
                    <tbody>
                      <CompRow label="P/E ttm" a={fund.pe_ttm} b={peerPE} suffix="×" />
                      <CompRow label="FCF yield" a={fund.fcf_yield} b={peerFcf} isPct />
                      <CompRow label="ROE" a={fund.roe} b={peerRoe} isPct />
                      <CompRow label="Margen neto" a={fund.net_margin} b={peerMargin} isPct />
                      <CompRow label="Crec. ingresos" a={fund.rev_growth_yoy} b={peerGrowth} isPct />
                    </tbody>
                  </table>
                </div>
                <p className="mt-1 text-[10px] text-term-faint">Pares: {peerCount} empresas del sector {sector} en el universo del scanner.</p>

                <div className="mt-3 grid gap-2">
                  <p className="text-sm text-term-muted">El Fair Value procede exclusivamente del motor gobernante mostrado arriba.</p>
                </div>

                <div className="mt-3 rounded-lg border border-term-border bg-term-panel2 p-3">
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <span className="text-term-muted">Lectura inversa — retorno requerido</span>
                    <input type="number" min={1} max={30} step={0.5} value={Math.round(reqReturn * 1000) / 10}
                      onChange={(e) => setReqReturn((Number(e.target.value) || 9) / 100)}
                      className="w-16 rounded border border-term-border bg-term-panel px-2 py-1 text-sm" />
                    <span className="text-term-faint">%</span>
                  </div>
                  <p className="mt-1 text-xs text-term-fg">
                    {impliedG !== null
                      ? `Con FCF yield ${pct(fund.fcf_yield)} y retorno requerido ${pct(reqReturn)}, el precio implica un crecimiento de FCF de ~${pct(impliedG)} (modelo Gordon, aproximación).`
                      : "No calculable: falta el FCF yield."}
                  </p>
                </div>
              </>
            )}
          </Panel>
        </>
      )}

      <Panel title="Factores del scanner (explicados)">
        {!companyScan ? (
          <p className="text-sm text-term-muted">Este instrumento no está en el último universo evaluado por el scanner.</p>
        ) : (
          <div className="grid gap-2">
            <div className="flex items-center gap-2 text-sm">
              <span className="w-24 text-term-muted">Compuesto</span>
              <span className="w-9 tabnum">{num(companyScan.composite, 0)}</span>
              <Bar v={companyScan.composite} />
            </div>
            {factors.map(([n, v]) => (
              <div key={n} className="grid gap-0.5">
                <div className="flex items-center gap-2 text-sm">
                  <span className="w-24 capitalize text-term-muted">{n.replace("_", " ")}</span>
                  <span className="w-9 tabnum">{v !== null ? num(v, 0) : "—"}</span>
                  <Bar v={v ?? 0} tone="bg-term-muted" />
                </div>
                <div className="pl-24 text-[11px] text-term-faint">{factorExplanation(n, v)}</div>
              </div>
            ))}
            <p className="text-[10px] text-term-faint">El score es atractivo relativo (percentil del universo), no una predicción de retorno.</p>
          </div>
        )}
      </Panel>

      <section id="risks"><Panel title="Riesgos (determinísticos)">
        {risks.length === 0 ? (
          <p className="text-sm text-term-muted">No se identificaron señales adicionales con las fuentes disponibles; esto no significa ausencia de riesgo.</p>
        ) : (
          <ul className="flex flex-col gap-1 text-sm text-term-warn">
            {risks.map((r, i) => <li key={i}>• {r}</li>)}
          </ul>
        )}
      </Panel>

      </section>
      <Panel title="Datos y procedencia">
        <ul className="flex flex-col gap-1 text-xs text-term-muted">
          <li>• Precio: {priceAsOf ? `al ${priceAsOf}` : "no disponible"} (Yahoo/Stooq vía el job).</li>
          <li>• Fundamentales: SEC EDGAR (último reporte anual). {missing.length ? `Faltantes: ${missing.join(", ")}.` : ""}</li>
          <li>• Scanner: {scanAsOf ? `corrida del ${scanAsOf}` : "sin fecha"} · percentiles multifactor.</li>
          <li>• Proyecciones: {preds.length ? `${preds.length} horizonte(s), emitidas ${preds[0].as_of} (origin=production, inmutable)` : "sin cobertura del modelo"}.</li>
          <li className="text-term-faint">• Modelos A/B experimentales, retorno relativo al universo; sin validación económica.</li>
        </ul>
      </Panel>
    </div>
  );
}

// Ruta con deep-link (/research/:ticker) — reutiliza la ficha.
export function CompanyFicha() {
  const { ticker } = useParams();
  return <StockFiche ticker={(ticker ?? "").toUpperCase()} />;
}

function CompRow({ label, a, b, isPct = false, suffix = "" }:
  { label: string; a: number | null; b: number | null; isPct?: boolean; suffix?: string }) {
  const fmt = (x: number | null) =>
    x === null ? "—" : isPct ? pct(x) : `${num(x, suffix === "×" ? 1 : 2)}${suffix}`;
  return (
    <tr className="border-b border-term-border last:border-0">
      <td className="py-2 text-term-muted">{label}</td>
      <td className="text-right tabnum">{fmt(a)}</td>
      <td className="text-right tabnum text-term-muted">{fmt(b)}</td>
    </tr>
  );
}
