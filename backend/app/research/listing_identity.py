"""Registered security title evidence. ADR ratios never inferred from reporting currency."""
from html.parser import HTMLParser
import re,hashlib

class Titles(HTMLParser):
    def __init__(self):super().__init__();self.current=None;self.titles=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='ix:nonnumeric' and a.get('name','').lower()=='dei:security12btitle':self.current=[]
    def handle_data(self,text):
        if self.current is not None:self.current.append(text)
    def handle_endtag(self,tag):
        if tag=='ix:nonnumeric' and self.current is not None:
            self.titles.append(' '.join(' '.join(self.current).split()));self.current=None


def listing_identity(content,url,symbols):
    parser=Titles();parser.feed(content.decode('utf-8-sig'));titles=list(dict.fromkeys(parser.titles))
    source={'url':url,'sha256':hashlib.sha256(content).hexdigest(),'titles':titles}
    result={'ordinary_per_listed_unit':None,'verified':False,'source':source,'reason':'Título registrado/ratio ADR no acreditado'}
    if len(symbols)!=1:return {**result,'reason':'Emisor con varias clases/tickers: requiere conciliar derechos y cantidades por clase'}
    words={'one':1,'two':2,'three':3,'four':4,'five':5,'ten':10,'twenty':20}
    for title in titles:
        text=title.lower()
        if re.search(r'depositary|\bads\b|\badr\b',text):
            m=re.search(r'each\s+(?:of\s+which\s+)?represent(?:s|ing)\s+(\d+(?:\.\d+)?|'+ '|'.join(words)+r')\s+(?:ordinary|common)',text)
            if m:
                n=words[m[1]] if m[1] in words else float(m[1])
                if n>0:return {**result,'ordinary_per_listed_unit':n,'verified':True,'reason':'Ratio explícito en título de ADS registrado'}
            return result
        if re.search(r'common stock|ordinary shares',text):
            return {**result,'ordinary_per_listed_unit':1.,'verified':True,'reason':'Acción ordinaria/común registrada directamente; no se deduce de la moneda'}
    return result
