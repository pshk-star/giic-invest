/** Development-only real API client. No Supabase/session/transport interception. */
import React,{useState} from 'react';
import {createRoot} from 'react-dom/client';
import {CompanyResearch} from './components/CompanyResearch';
import {BrowserRouter} from 'react-router-dom';
import type {FundamentalsPayload} from './core/valuation';
import {isFinancialLedger,type FinancialLedger} from './core/financial-ledger';
import './index.css';
const API='http://127.0.0.1:8011';
function LocalResearch(){
 const [token,setToken]=useState('');const [user,setUser]=useState('research');const [password,setPassword]=useState('');const [error,setError]=useState('');const [tickers,setTickers]=useState<string[]>([]);const [ledger,setLedger]=useState<FinancialLedger>();const [snapshot,setSnapshot]=useState('');
 async function request(path:string,bearer=token){const r=await fetch(API+path,{headers:{Authorization:`Bearer ${bearer}`}});if(!r.ok)throw Error(`API ${r.status}`);return r.json();}
 async function login(e:React.FormEvent){e.preventDefault();setError('');try{const r=await fetch(API+'/auth/login',{method:'POST',body:new URLSearchParams({username:user,password})});if(!r.ok)throw Error(`Autenticación ${r.status}`);const data=await r.json();setToken(data.access_token);setPassword('');setTickers(await request('/research/companies',data.access_token));}catch(e){setError(String(e));}}
 async function open(t:string){setLedger(undefined);setError('');try{const data=await request('/research/'+t);if(!isFinancialLedger(data.research.financial_ledger,t))throw Error('Contrato financiero inválido');setLedger(data.research.financial_ledger);setSnapshot(data.snapshot_id);}catch(e){setError(String(e));}}
 if(!import.meta.env.DEV)return <p>Entrada exclusivamente local; no disponible en producción.</p>;
 return <main className="max-w-6xl mx-auto p-6 space-y-4"><h1 className="text-2xl">GIIC · Research financiero</h1><p>Entorno local: documentos oficiales → ingesta → SQLite persistente → API autenticada → Research → cálculo indicativo. No demuestra el recorrido productivo de Supabase ni autoriza inversiones.</p>
 {!token?<form onSubmit={login} className="flex gap-3"><label>Usuario <input aria-label="Usuario" value={user} onChange={e=>setUser(e.target.value)} className="bg-term-bg border"/></label><label>Contraseña <input aria-label="Contraseña" type="password" value={password} onChange={e=>setPassword(e.target.value)} className="bg-term-bg border"/></label><button>Ingresar</button></form>:<nav aria-label="Empresas">{tickers.map(t=><button className="border p-2 mr-2" key={t} onClick={()=>open(t)}>{t}</button>)}</nav>}
 {error&&<p role="alert">{error}</p>}{ledger&&<><p className="text-xs break-all">Snapshot persistido: {snapshot}</p><CompanyResearch key={ledger.ticker} ticker={ledger.ticker} researchOnly onRefresh={()=>{void open(ledger.ticker);}} fund={{financial_ledger:ledger,pe_ttm:null,pe_forward:null,ev_ebitda:null,fcf_yield:null,roic:null,roe:null,rev_growth_yoy:null,eps_growth_yoy:null,net_margin:null,debt_to_equity:null,market_cap:null} satisfies FundamentalsPayload}/></>}</main>;
}
createRoot(document.getElementById('root')!).render(<BrowserRouter><LocalResearch/></BrowserRouter>);
