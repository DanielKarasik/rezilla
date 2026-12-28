import {identify,readLabel,reconcile,resolveStorage} from './recognition.mjs';
import {parseEnv} from 'node:util';
import http from 'node:http';
import {readFileSync} from 'node:fs';
import {createHash,randomBytes} from 'node:crypto';
import {networkInterfaces} from 'node:os';
import {pathToFileURL} from 'node:url';


const html=readFileSync(new URL('Rezilla.html',import.meta.url),'utf8');
export function normalizeAccessPath(value){
  if(typeof value!=='string')return null;
  if(/^[a-zA-Z0-9_-]{32,}$/.test(value))return value;
  if(!/^[A-Za-z0-9+/]+={0,2}$/.test(value))return null;
  const bytes=Buffer.from(value,'base64');
  if(bytes.length<24||bytes.toString('base64').replace(/=+$/,'')!==value.replace(/=+$/,''))return null;
  return bytes.toString('base64url');
}
const cleanURL=(value,domain)=>{
  try {
    const u=new URL(value);
    if(u.protocol==='https:' && (u.hostname===domain || u.hostname.endsWith('.'+domain))) return u.href;
  } catch {}
};
export function app(env=process.env,request=fetch,prefix='',vision=async()=>null,conditionClassifier=async()=>null){
  const hosted=env.REZILLA_HOSTED==='1';
  let windowStart=0, searches=0;
  let id,secret;
  const scans=new Map();
  let token,expires=0;
  async function authorize(base){
    if(token && Date.now()<expires) return token;
    const response=await request(base+'/identity/v1/oauth2/token',{
      method:'POST',signal:AbortSignal.timeout(15000),
      headers:{Authorization:'Basic '+Buffer.from(id+':'+secret).toString('base64')},
      body:new URLSearchParams({grant_type:'client_credentials',scope:'https://api.ebay.com/oauth/api_scope'})
    });
    if(!response.ok) return;
    const data=await response.json();
    expires=Date.now()+(data.expires_in-60)*1000;
    return token=data.access_token;
  }
  return http.createServer(async(req,res)=>{
    res.setHeader('Cache-Control','no-store');
    res.setHeader('Referrer-Policy','no-referrer');
    res.setHeader('X-Frame-Options','DENY');
    const send=(code,obj)=>{
      res.writeHead(code,{'Content-Type':'application/json'});
      res.end(JSON.stringify(obj));
    };
    if(hosted && req.method==='GET' && req.url==='/health') return send(200,{ok:true});
    if(req.method==='POST' && req.url===prefix+'/identify'){
      if(req.headers.origin!==(hosted||req.socket.encrypted?'https://':'http://')+req.headers.host || req.headers['content-type']!=='application/json')
        return send(403,{error:'Please open the app from its local address.'});
      try{
        let raw='';
        for await(const chunk of req){raw+=chunk;if(raw.length>4500000)return send(413,{error:'Photo too large.'})}
        const input=JSON.parse(raw);
        const image=input?.image;
        const gtin=typeof input?.gtin==='string'&&/^(?:\d{8}|\d{12,14})$/.test(input.gtin)?input.gtin:'';
        const crop=typeof input?.crop==='string'&&input.crop.startsWith('/9j/')&&!/[^A-Za-z0-9+/=]/.test(input.crop)?input.crop:'';
        if(typeof image!=='string'||!image.startsWith('/9j/')||/[^A-Za-z0-9+/=]/.test(image))
          return send(400,{error:'Choose a JPEG photo.'});
        // Apple Vision supplies OCR and barcode hints on the phone. eBay visual
        // search is the identification path; ambiguous results stay unconfirmed.
        const labelPromise=gtin||env!==process.env?Promise.resolve(''):readLabel(image);
        const guess=null;
        const fallback=true;
        const now=Date.now();
        for(const [key,value] of scans)if(now-value.created>120_000)scans.delete(key);
        while(scans.size>=100)scans.delete(scans.keys().next().value);
        const scanId=randomBytes(18).toString('hex');
        const imageHash=createHash('sha256').update(image).digest('hex');
        scans.set(scanId,{imageHash,guess,labelPromise,crop,fallback,gtin,created:now});
        return send(200,{scanId,vision:null,fallback,gtinMatched:Boolean(gtin),condition:'Unclear',visibleDefects:''});
      }catch{return send(400,{error:'Could not identify this photo.'})}
    }
    if(req.method==='POST' && req.url===prefix+'/condition'){
      if(req.headers.origin!==(hosted||req.socket.encrypted?'https://':'http://')+req.headers.host || req.headers['content-type']!=='application/json')
        return send(403,{error:'Invalid request origin.'});
      try{
        let raw='';
        for await(const chunk of req){raw+=chunk;if(raw.length>4096)return send(413,{error:'Description too long.'})}
        const description=JSON.parse(raw)?.description;
        if(typeof description!=='string'||description.length>500)return send(400,{error:'Enter a shorter defect description.'});
        const result=await conditionClassifier(description);
        return result?send(200,result):send(503,{error:'Automatic condition classification is unavailable.'});
      }catch{return send(400,{error:'Invalid condition description.'})}
    }
    if(req.method==='GET' && req.url===prefix+'/'){
      res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});
      return res.end(html);
    }
    if(req.method!=='POST'||req.url!==prefix+'/search') return send(404,{});
    if(req.headers.origin!==(hosted||req.socket.encrypted?'https://':'http://')+req.headers.host || req.headers['content-type']!=='application/json')
      return send(403,{error:'Please open the app from its local address.'});
    if(hosted){
      const now=Date.now();
      if(now-windowStart>=60_000){windowStart=now;searches=0}
      if(searches>=20)return send(429,{error:'Search limit reached. Try again in a minute.'});
      searches++;
    }
    if(env===process.env && !hosted){
      let file={};
      try{file=parseEnv(readFileSync(new URL('.env',import.meta.url),'utf8'))}catch{}
      const nextID=env.EBAY_APP_ID||file.EBAY_APP_ID;
      const nextSecret=env.EBAY_CERT_ID||file.EBAY_CERT_ID;
      if(id!==nextID||secret!==nextSecret) expires=0;
      id=nextID;secret=nextSecret;
    }else{
      id=env.EBAY_APP_ID;secret=env.EBAY_CERT_ID;
    }
    if(!id||!secret) return send(503,{error:'Add eBay keys to .env on the Mac, then retry.'});
    try{
      let raw='';
      for await(const chunk of req){
        raw+=chunk;
        if(raw.length>2500000) return send(413,{error:'Photo too large.'});
      }
      let input;
      try{input=JSON.parse(raw)}catch{return send(400,{error:'Invalid request.'})}
      const {image,query,scanId}=input??{};
      const photo=typeof image==='string' && image.startsWith('/9j/') && !/[^A-Za-z0-9+/=]/.test(image);
      if(!photo && (typeof query!=='string'||!query.trim()||query.length>100)) return send(400,{error:'Choose a JPEG or enter a shorter model name.'});
      let cached;
      if(scanId){
        cached=scans.get(scanId);
        if(!photo||!cached||Date.now()-cached.created>120_000||cached.imageHash!==createHash('sha256').update(image).digest('hex')){
          scans.delete(scanId);
          return send(400,{error:'Photo check expired. Please try the photo again.'});
        }
        scans.delete(scanId);
      }
      let guess=cached?.guess??null;
      const labelPromise=cached?.labelPromise??(photo&&env===process.env?readLabel(image):Promise.resolve(''));
      let label='';
      const gtin=cached?.gtin||'';
      let fallback=false;
      const sandbox=/-SBX-/i.test(id);
      const base=sandbox?'https://api.sandbox.ebay.com':'https://api.ebay.com';
      const key=await authorize(base);
      if(!key) return send(502,{error:'Check that both keys belong to the same eBay environment.'});
      async function browse(usePhoto,terms,code=''){
        const url=new URL(base+'/buy/browse/v1/item_summary/'+(usePhoto?'search_by_image':'search'));
        url.searchParams.set('limit','100');
        url.searchParams.set('filter','buyingOptions:{FIXED_PRICE},itemLocationCountry:US');
        if(code) url.searchParams.set('gtin',code);
        else if(!usePhoto) url.searchParams.set('q',terms.trim());
        const headers={Authorization:'Bearer '+key,'X-EBAY-C-MARKETPLACE-ID':'EBAY_US'};
        const options={headers,signal:AbortSignal.timeout(25000)};
        if(usePhoto){
          headers['Content-Type']='application/json';
          options.method='POST';
          options.body=JSON.stringify({image});
        }
        const result=await request(url,options);
        if(result.status===401) expires=0;
        if(!result.ok)return {error:'eBay search failed ('+result.status+'). Check Browse API access or retry by name.'};
        const rows=result.status===204?[]:(await result.json()).itemSummaries??[];
        const seen=new Set(),items=[];
        for(const row of rows){
          const price=Number(row.price?.value);
          if(!row.itemId||!row.title||seen.has(row.itemId)||row.price?.currency!=='USD'||!Number.isFinite(price)||price<=0||!row.buyingOptions?.includes('FIXED_PRICE')) continue;
          seen.add(row.itemId);
          items.push({title:row.title,categories:row.categories?.map(c=>c.categoryName),condition:row.condition||'Unknown',price:price.toFixed(2),
            link:cleanURL(row.itemWebUrl,'ebay.com'),image:cleanURL(row.image?.imageUrl,'ebayimg.com')});
        }
        return {items,count:rows.length};
      }
      // eBay visual search is the only image matching provider in this build.
      let first=await browse(gtin?'':photo,query,gtin);
      let allListings=[...(first.items||[])];
      label=photo?await labelPromise:'';
      let gtinFallback=false;
      if(gtin&&!first.error&&!first.items.length){first=await browse(true,'');allListings.push(...(first.items||[]));gtinFallback=true}
      if(first.error)return send(502,{error:first.error});
      let identified=photo?(gtin&&!gtinFallback?{...identify(first.items,label,query),identity:{name:first.items[0]?.title||'GTIN product',source:'GTIN match'}}:identify(first.items,label,query)):identify(first.items,'',query);
      const confidentVisualMatch=['Label match','Search model','Likely model'].includes(identified.identity?.source);
      if(photo&&(!gtin||gtinFallback)&&!confidentVisualMatch){
        guess=await vision(image,cached?.crop||'').catch(()=>null);
        fallback=!guess||Boolean(guess.subject&&!['product','accessory'].includes(guess.subject));
        if(guess&&!fallback)identified=reconcile(first.items,label,guess);
      } else if(photo&&!gtin&&!guess&&confidentVisualMatch) fallback=true;
      if(fallback){
        if(identified.identity?.source==='Likely model')
          identified={...identified,identity:{...identified.identity,source:'eBay visual suggestion'}};
        else if(identified.identity?.source==='Category only'||!identified.identity)
          identified={...identified,identity:{name:'Product not confirmed',source:'eBay visual suggestion'}};
      }
      identified=resolveStorage(identified,query,label);
      let resultCount=first.count;
      let refined=false;
      // Retry a sparse, corroborated match with a focused keyword search.
      // Never send raw label text or query an unconfirmed visual guess.
      const printedTitle=guess?.evidence==='printed'&&guess?.model&&guess?.name&&
        (guess?.brand||/\b(?:book|novel|textbook|cookbook|comic|manga|manual|hardcover|paperback)\b/i.test(guess?.type||''));
      const labelConfirmed=Boolean(printedTitle);
      const isPrintedBook=labelConfirmed&&/\b(?:book|novel|textbook|cookbook|comic|manga|manual|hardcover|paperback)\b/i.test(guess?.type||'');
      const sparseConfirmedModel=guess?.brand&&guess?.model&&identified.identity?.source==='Possible model';
      if(photo && ((isPrintedBook)||(labelConfirmed||sparseConfirmedModel)&&identified.items.length<3)){
        const second=await browse(false,guess.name).catch(()=>null);
        if(second?.items){
          allListings.push(...second.items);
          const narrowed=resolveStorage(reconcile(second.items,label,guess),guess.name,label);
          if(['Possible model','Label match','Search model'].includes(narrowed.identity?.source) &&
            narrowed.items.length>identified.items.length){
            identified=narrowed;
            resultCount=second.count;
            refined=true;
          }
        }
      }
      const uniqueListings=[...new Map(allListings.map(item=>[item.link||`${item.title}|${item.price}`,item])).values()];
      send(200,{...identified,allListings:uniqueListings,vision:guess,sandbox,photoSearch:photo&&(!gtin||gtinFallback),gtinMatched:Boolean(gtin&&!gtinFallback),resultCount,refined});
    }catch{send(502,{error:'Could not reach eBay. Try again.'})}
  });
}

if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href){
  const phone=process.argv.includes('--phone');
  const hosted=process.env.REZILLA_HOSTED==='1';
  const access=hosted?normalizeAccessPath(process.env.REZILLA_ACCESS_PATH):'';
  const phonePath=process.env.REZILLA_PHONE_PATH;
  if(hosted && !access)throw Error('Set a valid 32-byte REZILLA_ACCESS_PATH for hosted testing.');
  if(phonePath && (!phone || !/^[a-zA-Z0-9_-]{32,}$/.test(phonePath)))throw Error('REZILLA_PHONE_PATH must be a private 32-character path used with --phone.');
  const prefix=hosted?'/'+access:phone?'/'+(phonePath||randomBytes(18).toString('hex')):'';
  const port=hosted?Number(process.env.PORT||8787):8787;
  app(process.env,fetch,prefix).listen(port,hosted||phone?'0.0.0.0':'127.0.0.1',()=>{
    console.log(hosted?'Hosted Rezilla listening on port '+port+' at /'+access+'/':'http://127.0.0.1:'+port+prefix+'/');
    if(phone) for(const net of Object.values(networkInterfaces()).flat())
      if(net.family==='IPv4'&&!net.internal) console.log('http://'+net.address+':'+port+prefix+'/');
  });
}
