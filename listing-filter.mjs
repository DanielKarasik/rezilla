const normalize=s=>String(s||'').toLowerCase().replace(/[^a-z0-9]/g,'');
const spare=/\b(?:for parts|parts only|not working|replacement|compatible with|box only|case only|manual only|poster|keychain|replica|diecast|screen protector|cover for|defective|broken|untested)\b/i;

export function matchingListings(items,guess){
  if(!guess?.model||guess.evidence==='unknown')return [];
  const brand=normalize(guess.brand);
  const model=normalize(guess.model);
  if(model.length<3||!/[a-z]/i.test(model)&&!brand)return [];
  return items.filter(item=>{
    if(spare.test(item.title)||item.categories?.includes('Parts & Accessories'))return false;
    const title=normalize(item.title);
    if(brand&&!title.includes(brand))return false;
    if(!title.includes(model))return false;
    const tail=title.slice(title.indexOf(model)+model.length);
    if(/\d$/.test(model)&&/^\d/.test(tail)){
      const pattern=[...model].join('[^\\p{L}\\p{N}]*')+'(?![0-9])';
      if(!new RegExp(pattern,'iu').test(item.title))return false;
    }
    if(/^(pro|max|plus|ultra|mini|lite|fe\d)/.test(tail))return false;
    return true;
  });
}
