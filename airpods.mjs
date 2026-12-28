// Earbud and headphone identifiers from https://support.apple.com/en-us/109525
const models = new Map();
for(const [name,codes] of [
  ['1','A1523 A1722'],['2','A2031 A2032'],['3','A2564 A2565'],
  ['4','A3050 A3053 A3054'],['4 ANC','A3055 A3056 A3057'],
  ['5','A3531 A3532 A3533 A3439 A3440 A3441'],
  ['Pro 1','A2083 A2084'],['Pro 2','A2931 A2699 A2698 A3047 A3048 A3049'],
  ['Pro 3','A3063 A3064 A3065'],['Max 1','A2096 A3184'],['Max 2','A3454']
])for(const code of codes.split(' '))models.set(code,name);

const named=/\bair[ -]?pods?\b/i;
function connector(text){
  if(/\b(?:usb[ -]?c|type[ -]?c)\b/i.test(text))return 'USB-C';
  if(/\blightning\b/i.test(text))return 'Lightning';
  return '';
}
const partial=/\b(?:case only|only case|left only|right only|left ear|right ear|single|one earbud|earbud only|earphone only|earpiece only|no (?:charging )?case|without case|case cover|silicone|protective|ear tips?|ear ?pads?|skin|replica|empty box|box only|replacement|compatible with|for (?:apple )?air[ -]?pods?|not working|broken|parts only|defective)\b/i;
function model(text){
  const version=connector(text);
  const code=text.toUpperCase().match(/\bA\d{4}\b/g)?.find(c=>models.has(c));
  let base=code?models.get(code):'';
  if(!base&&!named.test(text))return '';
  if(!base){
  const family=/\bmax\b/i.test(text)?'Max':/\bpro\b/i.test(text)?'Pro':'';
  const number=text.match(/\b([1-5])(?:st|nd|rd|th)?\s*gen(?:eration)?\b/i)?.[1] ??
    text.match(/\bair[ -]?pods?\s*(?:pro|max)?\s*(?:gen(?:eration)?\s*)?([1-5])(?:st|nd|rd|th)?\b/i)?.[1];
    if(!family&&number==='4'&&/\b(?:anc|active noise cancellation)\b/i.test(text))base='4 ANC';
    else base=[family,number].filter(Boolean).join(' ');
  }
  return [base,version].filter(Boolean).join(' ');
}
export function airpods(items,label,query){
  const requested=model(query);
  const visible=model(label);
  const requestedConnector=connector(query),visibleConnector=connector(label);
  const hits=items.filter(i=>named.test(i.title));
  const audio=items.filter(i=>/headsets?|headphones?|earbuds?/i.test(i.categories?.[0]||i.title));
  const evidence=hits.length>=3 && (hits.length>=items.length*0.5 ||
    (audio.length>=items.length*0.5 && hits.filter(i=>/\bapple\b/i.test(i.title)).length>=3));
  if(query&&!named.test(query)&&!requested)return;
  if(!named.test(query)&&!named.test(label)&&!requested&&!visible &&
    !evidence)return;
  const groups=new Map();
  for(const item of items){
    const t=item.title;
    if(!named.test(t)||partial.test(t)||/\b(?:cases|covers|parts|accessories)\b/i.test(item.categories?.[0]||''))continue;
    if(/\b(?:left|right)\b/i.test(t)&&!(/\bleft\b/i.test(t)&&/\bright\b/i.test(t)))continue;
    if(/\bcharging case\b/i.test(t)&&!/(?:\bwith|\bw\/|\+|earbuds|headphones|full set|complete)\s*/i.test(t))continue;
    const key=model(t);
    if(!key)continue;
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push(item);
  }
  const connectors=new Set(hits.map(i=>connector(i.title)).filter(Boolean));
  if(!requestedConnector&&!visibleConnector&&connectors.size>1){
    const choices=[...groups.keys()].filter(key=>connector(key));
    const proHits=hits.filter(i=>/\bpro\b/i.test(i.title)).length;
    const familyGuess=proHits>hits.length/2?'Pro':'';
    return {identity:{name:['Apple AirPods',requested||visible||familyGuess].filter(Boolean).join(' '),source:'Multiple variants',choices:choices.map(key=>'Apple AirPods '+key)},items:[]};
  }
  const preferred=requested||visible;
  const ranked=[...groups].filter(([key])=>!preferred||key===preferred||key.startsWith(preferred+' '))
    .sort((a,b)=>b[1].length-a[1].length);
  const exact=/\d/.test(preferred);
  const tie=!exact&&ranked.length>1&&(ranked[1][1].length>=ranked[0][1].length*0.8 ||
    ranked[0][1].length<ranked.reduce((n,group)=>n+group[1].length,0)*0.65);
  const key=exact&& (requestedConnector||visibleConnector)?preferred:
    tie||!ranked[0]||ranked[0][1].length<3?'':ranked[0][0];
  const family=hits.length&&hits.filter(i=>/\bpro\b/i.test(i.title)).length>hits.length/2?'Pro':'';
  const name=['Apple AirPods',key||preferred||family].filter(Boolean).join(' ');
  const source=exact?(requested?'Search model':'Label match'):key?'Likely model':'Generation uncertain';
  const choices=ranked.map(([model])=>'Apple AirPods '+model).filter(option=>/\d/.test(option)).slice(0,5);
  return {identity:{name,source,choices},items:key?groups.get(key)??[]:[]};
}
