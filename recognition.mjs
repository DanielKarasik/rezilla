import {matchingListings} from './listing-filter.mjs';
import {airpods} from './airpods.mjs';
import {execFile} from 'node:child_process';
import {fileURLToPath} from 'node:url';

// OCR is optional. Only an identifier also found in listings can affect pricing.
export function readLabel(image){
  return new Promise(resolve=>{
    const child=execFile(fileURLToPath(new URL('.rezilla-ocr',import.meta.url)),
      {timeout:5000,maxBuffer:32768},(error,text)=>resolve(error?'':text));
    child.stdin.on('error',()=>resolve(''));
    child.stdin.end(Buffer.from(image,'base64'));
  });
}

const normalize=s=>s.toLowerCase().replace(/[^a-z0-9]/g,'');
const accessories=/\b(?:ear ?pads?|ear cushions?|charging case only|carrying case|screen protector|protective case|replacement|box only|cover for|compatible with|for parts|defective|no power)\b/i;
const merchandise=/\b(?:posters?|art prints?|photographs|stickers?|decals?|diecast|bookmarks?|parts & accessories)\b/i;
const families=/\b(?:iphone\s*(?:\d{1,2}|se)|galaxy\s*[as]\d{2}|pixel\s*\d{1,2}a?|gopro\s*hero\s*\d{1,2})(?:\s*(?:pro\s*max|pro|mini|plus|ultra|fe|max))?\b/i;
function codes(title){
  const family=title.match(families);
  if(family)return [family[0]];
  const cleaned=title.replace(/[‐‑–—]/g,'-').replace(/\b(WH|WF|MDR|DSC|EOS|ILCE|DMC|RTX|GTX|RX|QC)\s*-?\s*(?=\d)/gi,'$1-');
  return cleaned.match(/\b[a-z]{1,6}-?\d{2,6}[a-z0-9]{0,6}\b/gi)??[];
}
function ranked(rows,keys){
  const map=new Map();
  rows.forEach((item,index)=>{
    const seen=new Set();
    for(const name of keys(item)){
      const key=normalize(name);
      if(!key||seen.has(key))continue;
      seen.add(key);
      const group=map.get(key)??{name,key,items:[],score:0};
      group.items.push(item);
      group.score+=1/Math.sqrt(1+index);
      map.set(key,group);
    }
  });
  return [...map.values()].sort((a,b)=>b.score-a.score);
}
export function identify(items,label='',query=''){
  const pods=airpods(items,label,query);
  if(pods)return pods;
  if(!items.length)return {items};
  const cars=items.filter(i=>i.categories?.includes('Cars & Trucks'));
  if(cars.length>=3||cars[0]===items[0])return {items}; // The browser groups vehicles by make and model.
  const main=items.filter(i=>!accessories.test(i.title)&&!merchandise.test(i.categories?.[0]||''));
  const categories=ranked(main,i=>[i.categories?.[0]||'']);
  const category=categories[0];
  const pool=category?category.items:main;
  const groups=ranked(pool,i=>codes(i.title));
  const requested=codes(query).map(normalize);
  const visible=codes(label).map(normalize);
  const exact=groups.find(g=>requested.includes(g.key));
  const read=groups.find(g=>visible.includes(g.key));
  const winner=exact||read||groups[0];
  if(requested.length && groups.length && !exact)
    return {items:[],identity:{name:query,source:'No exact match',choices:groups.slice(0,4).map(g=>g.items[0].title)}};
  if(winner && (exact||read||winner.items.length>=2)){
    const ambiguous=!exact&&!read&&groups[1]&&(groups[1].score>=winner.score*0.9 || groups[1].items.length===winner.items.length) &&
      !groups[1].items.some(i=>winner.items.includes(i));
    if(ambiguous)return {items:[],identity:{name:category?.name||'Product',source:'Multiple possible models',choices:groups.slice(0,4).map(g=>g.items[0].title)}};
    const brand=winner.items.map(i=>i.title.match(/\b(sony|bose|canon|nikon|panasonic|samsung|apple|google|fujifilm|olympus|jbl|logitech|dell|lenovo|asus|acer|nvidia)\b/i)?.[0]).find(Boolean);
    const name=[brand,winner.name].filter(Boolean).join(' ');
    return {items:winner.items,identity:{name,source:exact?'Search model':read?'Label match':'Likely model'}};
  }
  if(groups.length>=2)return {items:[],identity:{name:category?.name||'Product',source:'Multiple possible models',choices:groups.slice(0,4).map(g=>g.items[0].title)}};
  return {items:pool,identity:category?{name:category.name,source:'Category only'}:undefined};
}

// Treat vision as a hypothesis. Corroborate with listing titles or a printed code.
export function reconcile(items,label,guess){
  if(guess?.subject && !['product','accessory'].includes(guess.subject))
    return {items:[],identity:{name:'No product detected',source:'No product detected'}};
  const baseline=identify(items,label);
  if(!guess?.name)return baseline;
  if(baseline.identity?.source==='Label match')return baseline;
  const cars=items.filter(item=>item.categories?.includes('Cars & Trucks'));
  if(cars.length>=3||cars[0]&&cars[0]===items[0]){
    const carsByModel=matchingListings(cars,guess);
    return carsByModel.length?{items:carsByModel,identity:{name:guess.name,source:'Possible vehicle'}}:baseline;
  }
  // One generation can look identical to another. Preserve the variant picker.
  if(/\bair[ -]?pods?\b/i.test(guess.name)||baseline.identity?.name?.startsWith('Apple AirPods')){
    const pods=airpods(items,label+' AirPods','')||baseline;
    if(pods.identity?.source==='Generation uncertain'&&guess.model && !/\d/.test(guess.model))
      pods.identity.name=guess.name;
    return pods;
  }
  const matches=matchingListings(items,guess);
  const coded=/[a-z]/i.test(guess.model)&&/\d{2}/.test(guess.model);
  if(coded && !matches.length && baseline.identity?.source==='Likely model' &&
    !normalize(baseline.identity.name).includes(normalize(guess.model))){
    const alt=baseline.identity.name;
    const brand=guess.brand && baseline.items.some(item=>normalize(item.title).includes(normalize(guess.brand))) &&
      !normalize(alt).includes(normalize(guess.brand))?guess.brand+' ':'';
    return {items:[],identity:{name:guess.name,source:'Conflicting models',choices:[brand+alt,guess.name]}};
  }
  if(matches.length){
    const category=ranked(matches,i=>[i.categories?.[0]||''])[0];
    const same=(category?.items||matches).filter(i=>!accessories.test(i.title));
    if(!coded){
      // Distinguish editions when several titles repeat different manufacturer codes.
      const editions=ranked(matches,item=>codes(item.title).filter(code=>/\d{3}/.test(code)))
        .filter(g=>g.items.length>=2 && !normalize(guess.name).includes(g.key));
      const distinct=editions.filter((group,i)=>!editions.slice(0,i).some(other=>
        other.items.some(row=>group.items.includes(row))));
      if(distinct.length>=2){
        const choices=distinct.slice(0,4).map(g=>guess.name+' '+g.name);
        return {items:[],identity:{name:guess.name,source:'Multiple editions',choices}};
      }
      if(distinct[0]?.items.length>=3){
        const group=distinct[0];
        return {items:group.items,identity:{name:guess.name+' '+group.name,source:'Likely edition'}};
      }
    }
    return {items:same,identity:{name:guess.name,source:'Possible model'}};
  }
  if(baseline.identity?.source==='Likely model'){
    if(!guess.brand||normalize(baseline.identity.name).includes(normalize(guess.brand))||
       baseline.items.some(item=>normalize(item.title).includes(normalize(guess.brand))))return baseline;
  }
  // Never produce an automatic profit from an entire generic category.
  const choices=[guess.name,...[baseline.identity?.name].filter(n=>n&&baseline.identity.source==='Likely model')];
  return {items:[],identity:{name:guess.name,source:'Confirm model',choices:[...new Set(choices)]}};
}

function capacity(text){
  const match=text.match(/\b(\d{1,4})\s*(GB|TB)\b/i);
  if(!match)return '';
  const amount=Number(match[1])*(match[2].toUpperCase()==='TB'?1000:1);
  return amount>=8&&amount<=8000?amount+'GB':'';
}

export function resolveStorage(result,query='',label=''){
  const identity=result.identity;
  if(!identity||!result.items.length)return result;
  const device=/\b(?:iphone|ipad|galaxy\s*[asfz]|pixel|macbook|surface|thinkpad|laptop|tablet|steam deck)\b/i.test(identity.name)||
    result.items.some(item=>item.categories?.some(category=>/phones|tablets|laptops|notebooks/i.test(category)));
  if(!device)return result;
  const requested=capacity(query)||capacity(label);
  const groups=new Map();
  for(const item of result.items){
    const value=capacity(item.title);
    if(value){if(!groups.has(value))groups.set(value,[]);groups.get(value).push(item)}
  }
  const alternatives=[...groups.entries()].filter(([,items])=>items.length>=3);
  if(requested){
    const exact=groups.get(requested)||[];
    if(exact.length)return {...result,items:exact};
    if(alternatives.length){
      return {items:[],identity:{name:identity.name,source:'No exact match',choices:alternatives.map(([value])=>identity.name+' '+value)}};
    }
    return {...result,items:[]};
  }
  if(alternatives.length>=2){
    return {items:[],identity:{name:identity.name,source:'Multiple variants',choices:alternatives.map(([value])=>identity.name+' '+value)}};
  }
  if(alternatives.length===1 && groups.size===1)return {...result,items:alternatives[0][1]};
  return result;
}
