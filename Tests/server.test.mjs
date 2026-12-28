import test from 'node:test';
import assert from 'node:assert/strict';
import {app,normalizeAccessPath} from '../server.mjs';
import {once} from 'node:events';

test('Render base64 access secrets normalize into a valid URL path',()=>{
  const generated=Buffer.alloc(32,7).toString('base64');
  const normalized=normalizeAccessPath(generated);
  assert.match(normalized,/^[A-Za-z0-9_-]{32,}$/);
  assert.equal(normalizeAccessPath('a'.repeat(32)),'a'.repeat(32));
  assert.equal(normalizeAccessPath('short'),null);
});

test('visual and keyword searches use server-only credentials and filter comparables',async t=>{
  const calls=[];
  const row={itemId:'a',title:'Camera',price:{value:'99',currency:'USD'},buyingOptions:['FIXED_PRICE'],itemWebUrl:'javascript:alert(1)'};
  const server=app({EBAY_APP_ID:'example',EBAY_CERT_ID:'example'},async (url,options)=>{
    calls.push({url:new URL(url),options});
    if(calls.length===1)return Response.json({access_token:'temporary',expires_in:7200});
    return Response.json({itemSummaries:[row,row,{...row,itemId:'b',buyingOptions:['AUCTION']},{...row,itemId:'c',price:{value:'20',currency:'CAD'}}]});
  });
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  const send=(body,source=origin)=>fetch(origin+'/search',{method:'POST',headers:{origin:source,'Content-Type':'application/json'},body:JSON.stringify(body)});
  assert.equal((await send({},'https://example.com')).status,403);
  assert.equal((await send({image:'invalid'})).status,400);
  const result=await (await send({image:'/9j/AA=='})).json();
  assert.equal(result.photoSearch,true);
  assert.equal(result.resultCount,4);
  assert.equal(result.identity.source,'eBay visual suggestion');
  assert.deepEqual(result.items,[{title:'Camera',price:'99.00',condition:'Unknown'}]);
  assert.equal(result.allListings.length,1);
  assert.equal(calls[1].url.pathname,'/buy/browse/v1/item_summary/search_by_image');
  assert.equal(calls[1].url.searchParams.get('limit'),'100');
  assert.equal(calls[1].options.headers.Authorization,'Bearer temporary');
  assert.deepEqual(JSON.parse(calls[1].options.body),{image:'/9j/AA=='});
  await send({query:'A & B'});
  assert.equal(calls[2].url.searchParams.get('q'),'A & B');
});

test('sandbox keys use only sandbox endpoints',async t=>{
  const hosts=[];
  const server=app({EBAY_APP_ID:'example-SBX-test',EBAY_CERT_ID:'example'},async url=>{
    hosts.push(new URL(url).hostname);
    return Response.json(hosts.length===1?{access_token:'test',expires_in:7200}:{itemSummaries:[]});
  });
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  const response=await fetch(origin+'/search',{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify({query:'camera'})});
  assert.equal((await response.json()).sandbox,true);
  assert.deepEqual(hosts,['api.sandbox.ebay.com','api.sandbox.ebay.com']);
});

test('valid barcode skips vision and searches eBay by exact GTIN',async t=>{
  const calls=[];
  const server=app({EBAY_APP_ID:'example',EBAY_CERT_ID:'example'},async (url,options)=>{
    calls.push({url:new URL(url),options});
    if(calls.length===1)return Response.json({access_token:'temporary',expires_in:7200});
    return Response.json({itemSummaries:[{itemId:'gtin-item',title:'Fragrance 100ml',price:{value:'80',currency:'USD'},buyingOptions:['FIXED_PRICE']}]});
  },'',async()=>{throw Error('vision should be skipped')});
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  const post=(path,body)=>fetch(origin+path,{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify(body)});
  const checked=await (await post('/identify',{image:'/9j/AA==',gtin:'012345678905'})).json();
  const result=await (await post('/search',{image:'/9j/AA==',scanId:checked.scanId})).json();
  assert.equal(checked.gtinMatched,true);
  assert.equal(result.gtinMatched,true);
  assert.equal(result.identity.source,'GTIN match');
  assert.equal(calls[1].url.searchParams.get('gtin'),'012345678905');
  assert.equal(calls[1].url.searchParams.has('q'),false);
  assert.equal(calls[1].url.pathname,'/buy/browse/v1/item_summary/search');
});

test('photo detail crop is retained for vision fallback after the visual search',async t=>{
  let seen;
  const server=app({EBAY_APP_ID:'example',EBAY_CERT_ID:'example'},async url=>String(url).includes('oauth2')?Response.json({access_token:'fake',expires_in:7200}):Response.json({itemSummaries:[]}),'',async(image,crop)=>{
    seen={image,crop};
    return {subject:'product',brand:'',model:'',type:'book',name:'book',evidence:'unknown'};
  });
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  const response=await fetch(origin+'/identify',{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify({image:'/9j/full==',crop:'/9j/crop=='})});
  assert.equal(response.status,200);
  assert.equal(seen,undefined);
  await fetch(origin+'/search',{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify({image:'/9j/full==',scanId:(await response.json()).scanId})});
  assert.deepEqual(seen,{image:'/9j/full==',crop:'/9j/crop=='});
});

test('eBay visual search runs before optional fallback and refinement',async t=>{
  const order=[];
  const guess={brand:'Makita',model:'XDT16',type:'driver',name:'Makita XDT16',evidence:'visual'};
  const row={title:'Makita XDT16',price:{value:'65',currency:'USD'},buyingOptions:['FIXED_PRICE']};
  const server=app({EBAY_APP_ID:'example',EBAY_CERT_ID:'example'},async url=>{
    if(String(url).includes('oauth2'))return Response.json({access_token:'fake',expires_in:7200});
    const query=url.searchParams.get('q');
    order.push(query??'image');
    return Response.json({itemSummaries:Array.from({length:query?4:1},(_,i)=>({...row,itemId:String(i+1)}))});
  },'',async()=>{order.push('vision');return guess});
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  const response=await fetch(origin+'/search',{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify({image:'/9j/AA=='})});
  const result=await response.json();
  assert.deepEqual(order,['image','vision','Makita XDT16']);
  assert.equal(result.items.length,4);
  assert.equal(result.refined,true);
});

test('a legible book title uses image search then refines by title',async t=>{
  const requests=[];
  const title='The Seven Husbands of Evelyn Hugo';
  const book={subject:'product',brand:'',model:title,type:'book',name:title,evidence:'printed',condition:'Used'};
  const row={title:title+' by Taylor Jenkins Reid',price:{value:'8.99',currency:'USD'},condition:'Used',categories:[{categoryName:'Books'}],buyingOptions:['FIXED_PRICE']};
  const server=app({EBAY_APP_ID:'example',EBAY_CERT_ID:'example'},async url=>{
    requests.push(new URL(url));
    return requests.length===1?Response.json({access_token:'fake',expires_in:7200}):Response.json({itemSummaries:Array.from({length:3},(_,i)=>({...row,itemId:String(i)}))});
  },'',async()=>book);
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  const response=await fetch(origin+'/search',{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify({image:'/9j/AA=='})});
  const result=await response.json();
  assert.equal(requests[1].pathname,'/buy/browse/v1/item_summary/search_by_image');
  assert.equal(requests[2].searchParams.get('q'),title);
  assert.equal(result.photoSearch,true);
  assert.equal(result.identity.name,title);
  assert.equal(result.items.length,3);
});

test('printed fragrance label retries empty visual results by the exact product name',async t=>{
  const order=[];
  const guess={brand:'Ibiza',model:'Sunset Cafe',type:'perfume bottle',name:'Ibiza Sunset Cafe',evidence:'printed',subject:'product'};
  const row={title:'Ramon Monegal Ibiza Sunset Cafe 100 ml Eau De Parfum',price:{value:'119',currency:'USD'},buyingOptions:['FIXED_PRICE'],categories:[{categoryName:'Unisex Fragrances'}]};
  const server=app({EBAY_APP_ID:'example',EBAY_CERT_ID:'example'},async url=>{
    if(String(url).includes('oauth2'))return Response.json({access_token:'fake',expires_in:7200});
    if(url.searchParams.get('q')){order.push('name');return Response.json({itemSummaries:Array.from({length:3},(_,i)=>({...row,itemId:String(i),itemWebUrl:'https://www.ebay.com/itm/'+i}))})}
    order.push('image');return Response.json({itemSummaries:[{...row,itemId:'visual',itemWebUrl:'https://www.ebay.com/itm/visual'}]});
  },'',async()=>{order.push('vision');return guess});
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  const response=await fetch(origin+'/search',{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify({image:'/9j/AA=='})});
  const result=await response.json();
  assert.deepEqual(order,['image','vision','name']);
  assert.equal(result.identity.source,'Possible model');
  assert.equal(result.items.length,3);
  assert.equal(result.allListings.length,4);
  assert.equal(result.refined,true);
});

test('condition endpoint accepts a configured classifier provider',async t=>{
  const descriptions=[];
  const server=app({EBAY_APP_ID:'example',EBAY_CERT_ID:'example'},fetch,'',undefined,async description=>{
    descriptions.push(description);
    return {severity:'moderate',summary:'Display intermittently flickers',reserve:5000};
  });
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  const send=(description)=>fetch(origin+'/condition',{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify({description})});
  const response=await send('the screen goes dark randomly, but it is not cracked');
  assert.equal(response.status,200);
  assert.deepEqual(await response.json(),{severity:'moderate',summary:'Display intermittently flickers',reserve:5000});
  assert.deepEqual(descriptions,['the screen goes dark randomly, but it is not cracked']);
  assert.equal((await send('x'.repeat(501))).status,400);
});

test('condition endpoint reports unavailable classifier for client fallback',async t=>{
  const server=app({EBAY_APP_ID:'example',EBAY_CERT_ID:'example'},fetch,'',undefined,async()=>null);
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  const response=await fetch(origin+'/condition',{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify({description:'screen goes dark sometimes'})});
  assert.equal(response.status,503);
});


test('explicit no-product photo sent through direct search uses unconfirmed eBay fallback',async t=>{
  const calls=[];
  const server=app({EBAY_APP_ID:'example',EBAY_CERT_ID:'example'},async url=>{
    calls.push(String(url));
    return Response.json({access_token:'fake',expires_in:7200});
  },'',async()=>({subject:'body_part',brand:'',model:'',type:'',name:'',evidence:'unknown'}));
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  const response=await fetch(origin+'/search',{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify({image:'/9j/AA=='})});
  const result=await response.json();
  assert.equal(response.status,200);
  assert.equal(result.identity.source,'eBay visual suggestion');
  assert.ok(result.resultCount>=0);
  assert.equal(calls.length,2);
});


test('photo identification is a separate step and its scan token is reused for eBay search',async t=>{
  const calls=[];
  let visionCalls=0;
  const row={itemId:'cam',title:'Makita XDT16 driver',price:{value:'65',currency:'USD'},buyingOptions:['FIXED_PRICE']};
  const server=app({EBAY_APP_ID:'example',EBAY_CERT_ID:'example'},async url=>{
    calls.push(new URL(url));
    return calls.length===1?Response.json({access_token:'fake',expires_in:7200}):Response.json({itemSummaries:[row]});
  },'',async()=>{visionCalls++;return {brand:'Makita',model:'XDT16',type:'driver',name:'Makita XDT16',evidence:'visual',subject:'product',condition:'Used',visibleDefects:'worn grip'}});
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  const post=(path,body)=>fetch(origin+path,{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify(body)});
  const image='/9j/AA==';
  const identified=await (await post('/identify',{image})).json();
  assert.ok(identified.scanId);
  assert.equal(identified.condition,'Unclear');
  assert.equal(identified.visibleDefects,'');
  assert.equal(visionCalls,0);
  assert.deepEqual(calls,[]);
  const result=await (await post('/search',{image,scanId:identified.scanId})).json();
  assert.equal(result.items.length,1);
  assert.equal(visionCalls,1);
  assert.equal(calls.length,3); // OAuth, image search, and focused refinement.
});

test('no-product identification issues a fallback token without contacting eBay yet',async t=>{
  const calls=[];
  const server=app({EBAY_APP_ID:'example',EBAY_CERT_ID:'example'},async url=>{calls.push(String(url));return Response.json({})},'',async()=>({subject:'body_part',brand:'',model:'',type:'',name:'',evidence:'unknown'}));
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  const response=await fetch(origin+'/identify',{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify({image:'/9j/AA=='})});
  const result=await response.json();
  assert.equal(result.fallback,true);
  assert.ok(result.scanId);
  assert.deepEqual(calls,[]);
});


test('uncertain photo recognition yields a fallback token without contacting eBay yet',async t=>{
  const calls=[];
  const server=app({EBAY_APP_ID:'example',EBAY_CERT_ID:'example'},async url=>{calls.push(String(url));return Response.json({})},'',async()=>null);
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  const response=await fetch(origin+'/identify',{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify({image:'/9j/AA=='})});
  const result=await response.json();
  assert.equal(result.fallback,true);
  assert.ok(result.scanId);
  assert.deepEqual(calls,[]);
});


test('eBay-only fallback model suggestions require confirmation',async t=>{
  const row={title:'Apple iPhone 15 128GB Used',price:{value:'300',currency:'USD'},condition:'Used',categories:[{categoryName:'Phones'}],buyingOptions:['FIXED_PRICE']};
  const server=app({EBAY_APP_ID:'example',EBAY_CERT_ID:'example'},async url=>
    String(url).includes('oauth2')?Response.json({access_token:'fake',expires_in:7200}):Response.json({itemSummaries:Array.from({length:4},(_,i)=>({...row,itemId:String(i)}))}),
    '',async()=>null);
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  const post=(path,body)=>fetch(origin+path,{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify(body)});
  const image='/9j/AA==';
  const identified=await (await post('/identify',{image})).json();
  const result=await (await post('/search',{image,scanId:identified.scanId})).json();
  assert.equal(result.identity.source,'eBay visual suggestion');
  assert.equal(result.identity.name,'Apple iPhone 15');
  assert.equal(result.items.length,4);
});
