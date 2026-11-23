"""Bounded free-source transport: persistent content cache, conditional requests, rate limit.
Expired data are never silently returned after a provider failure. No sample fallback.
"""
import hashlib,json,os,threading,time,urllib.request,urllib.error
from pathlib import Path
from datetime import datetime,timezone

_lock=threading.Lock();_next_request=0.


class OfficialHTTP:
    def __init__(self,root,force=False,transport=None,clock=time.time):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        self.force=force;self.clock=clock;self.transport=transport or urllib.request.urlopen
        self.network_requests=0;self.cache_hits=0;self.receipts=[]

    def get(self,url,ttl=86400,json_document=False):
        key=hashlib.sha256(url.encode()).hexdigest();meta=self.root/(key+'.json');body=self.root/(key+'.bin')
        old=json.loads(meta.read_text()) if meta.exists() and body.exists() else None
        if old and not self.force and self.clock()-old['checked_at']<ttl:
            data=body.read_bytes()
            if hashlib.sha256(data).hexdigest()!=old['sha256']:raise ValueError('Cache integrity failure')
            self.cache_hits+=1;self.receipts.append({**old,'transport':'fresh cache'});return data,self.receipts[-1]
        headers={'User-Agent':'GIIC investment research research@giic.local','Accept':'application/json,text/html,*/*'}
        if old and not self.force:
            if old.get('etag'):headers['If-None-Match']=old['etag']
            if old.get('last_modified'):headers['If-Modified-Since']=old['last_modified']
        global _next_request
        for attempt in range(3):
            with _lock:
                delay=max(0,_next_request-time.monotonic())
                if delay:time.sleep(delay)
                _next_request=time.monotonic()+.4
            self.network_requests+=1
            try:
                with self.transport(urllib.request.Request(url,headers=headers),timeout=25) as r:
                    data=r.read(32*1024*1024+1)
                    if len(data)>32*1024*1024:raise ValueError('Document exceeds 32 MiB')
                    if json_document:json.loads(data)
                    metadata={'url':url,'sha256':hashlib.sha256(data).hexdigest(),
                        'captured_at':datetime.now(timezone.utc).isoformat(),'checked_at':self.clock(),
                        'etag':r.headers.get('ETag'),'last_modified':r.headers.get('Last-Modified'),'transport':'live HTTPS'}
                # Atomic individual files; hash detects a crash between body and metadata replacement.
                tmp=self.root/(key+'.'+str(threading.get_ident())+'.tmp');tmp.write_bytes(data);os.replace(tmp,body)
                tmp.write_text(json.dumps(metadata));os.replace(tmp,meta)
                self.receipts.append(metadata);return data,metadata
            except urllib.error.HTTPError as e:
                if e.code==304 and old:
                    data=body.read_bytes()
                    if hashlib.sha256(data).hexdigest()!=old['sha256']:raise ValueError('Cache integrity failure')
                    old={**old,'checked_at':self.clock(),'transport':'HTTPS 304 validated'}
                    tmp=meta.with_suffix('.tmp');tmp.write_text(json.dumps(old));os.replace(tmp,meta)
                    self.receipts.append(old);return data,old
                if e.code not in (429,500,502,503,504) or attempt==2:raise
                time.sleep(min(10,max(1,int(e.headers.get('Retry-After','1')))))
            except (TimeoutError,urllib.error.URLError):
                if attempt==2:raise
                time.sleep(attempt+1)
        raise RuntimeError('Provider unavailable')
