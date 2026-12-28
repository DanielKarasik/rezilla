import test from 'node:test';
import assert from 'node:assert/strict';
import {identify,resolveStorage} from '../recognition.mjs';
const rows=(title,n,category='Headphones')=>Array.from({length:n},()=>({title,categories:[category]}));
test('groups model spelling variants and excludes accessories',()=>{
  const items=[...rows('Replacement Sony WH1000XM3 ear pads',6),...rows('Sony WH1000XM4',3),...rows('Sony WH-1000XM4',3),...rows('Sony WH-1000XM3',3)];
  const result=identify(items);
  assert.equal(result.items.length,6);
  assert.equal(result.identity.source,'Likely model');
  const labeled=identify(items,'Model WH-1000XM3');
  assert.equal(labeled.identity.source,'Label match');
  assert.equal(labeled.items.length,3);
  assert.equal(identify(items,'','WH-1000XM5').items.length,0);
});
test('keeps distinct phone variants separate',()=>{
  const items=[...rows('Apple iPhone 15 Pro Max',4,'Phones'),...rows('Apple iPhone 15 Pro',4,'Phones'),...rows('Apple iPhone 15',4,'Phones')];
  const result=identify(items,'iPhone 15 Pro');
  assert.equal(result.items.length,4);
  assert.equal(result.identity.name,'Apple iPhone 15 Pro');
});
test('near tie produces no estimate',()=>{
 const items=Array.from({length:20},(_,i)=>({title:'Nikon D'+(i%2?'7100':'7200'),categories:['Cameras']}));
 assert.equal(identify(items).items.length,0);
});
test('AirPods are grouped across Headsets and Headphones, excluding spare parts',()=>{
  const items=[...rows('Apple AirPods Pro 2nd Gen with case',3,'Headsets'),
    ...rows('Apple Air Pods Pro A3047',2),...rows('Apple AirPods Pro 1',2),
    ...rows('Apple AirPods Pro 2 charging case only',3),
    ...rows('AirPods Pro 2 left earbud',3),...rows('Other headset',4)];
  const result=identify(items);
  assert.equal(result.identity.name,'Apple AirPods Pro 2');
  assert.equal(result.items.length,5);
  assert.equal(identify(items,'A2084').identity.name,'Apple AirPods Pro 1');
  assert.equal(identify(items,'','AirPods 4').items.length,0);
});
test('an ambiguous photo keeps the AirPods name without guessing a generation',()=>{
 const mixed=[...rows('Apple AirPods 3rd generation',4),...rows('Apple AirPods 4',4)];
 assert.equal(identify(mixed).identity.name,'Apple AirPods');
 assert.equal(identify(mixed).items.length,0);
 assert.equal(identify(rows('Sony headset',10)).identity.name,'Headphones');
});
test('generic headsets with mixed AirPods evidence offer a model choice',()=>{
 const result=identify([...rows('White earbuds',15,'Headsets'),...rows('Apple AirPods Pro 2',3),...rows('Apple AirPods Pro 3',4)]);
 assert.equal(result.identity.name,'Apple AirPods Pro');
 assert.equal(result.items.length,0);
 assert.ok(result.identity.choices.includes('Apple AirPods Pro 2'));
});
test('AirPods Pro 2 connector variants require a choice before mixing prices',()=>{
 const items=[...rows('Apple AirPods Pro 2 USB-C earbuds with charging case',4),
   ...rows('Apple AirPods Pro 2 Lightning earbuds with MagSafe case',4)];
 const ambiguous=identify(items,'','Apple AirPods Pro 2');
 assert.equal(ambiguous.identity.source,'Multiple variants');
 assert.equal(ambiguous.items.length,0);
 assert.ok(ambiguous.identity.choices.includes('Apple AirPods Pro 2 USB-C'));
 assert.ok(ambiguous.identity.choices.includes('Apple AirPods Pro 2 Lightning'));
 const usb=identify(items,'','Apple AirPods Pro 2 USB-C');
 assert.equal(usb.identity.source,'Search model');
 assert.equal(usb.items.length,4);
 assert.ok(usb.items.every(item=>/USB-C/i.test(item.title)));
});
test('phone storage variants require a match before mixing asking prices',()=>{
 const result={identity:{name:'Apple iPhone 15',source:'Search model'},items:[
   ...rows('Apple iPhone 15 128GB Unlocked',4,'Cell Phones & Smartphones'),
   ...rows('Apple iPhone 15 256GB Unlocked',4,'Cell Phones & Smartphones')
 ]};
 const ambiguous=resolveStorage(result,'Apple iPhone 15');
 assert.equal(ambiguous.identity.source,'Multiple variants');
 assert.equal(ambiguous.items.length,0);
 assert.ok(ambiguous.identity.choices.includes('Apple iPhone 15 128GB'));
 const matched=resolveStorage(result,'Apple iPhone 15 128GB');
 assert.equal(matched.items.length,4);
 assert.ok(matched.items.every(item=>/128GB/i.test(item.title)));
});
