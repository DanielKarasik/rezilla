import test from 'node:test';
import assert from 'node:assert/strict';
import {matchingListings} from '../listing-filter.mjs';
import {reconcile} from '../recognition.mjs';

const guess={subject:'product',brand:'Makita',model:'XDT16',type:'impact driver',name:'Makita XDT16',evidence:'printed'};
const row=(title,category='Tools')=>({title,categories:[category],price:'80',condition:'Used'});
test('listing filter keeps exact models and rejects parts, wrong brands, and variants',()=>{
  const rows=[row('Makita XDT16'),row('Replacement Makita XDT16'),row('Makita XDT160'),row('Makita XDT16 Pro'),row('Bosch XDT16')];
  assert.deepEqual(matchingListings(rows,guess),[rows[0]]);
  assert.deepEqual(matchingListings(rows,{...guess,evidence:'unknown'}),[]);
});
test('match the identified product before considering the most common listing',()=>{
  const items=[row('Makita XDT16'),row('Makita XDT-16'),row('Makita XDT16 impact driver'),
    row('Makita XDT160'),row('Replacement Makita XDT16'),row('Makita XDT16 Pro'),row('Other XDT16'),
    ...Array(10).fill(row('Bosch GDR18'))];
  const result=reconcile(items,'',guess);
  assert.equal(result.identity.name,'Makita XDT16');
  assert.equal(result.items.length,3);
});
test('works with named products without a numeric model',()=>{
  const v={subject:'product',brand:'Patagonia',model:'Better Sweater',type:'fleece',name:'Patagonia Better Sweater',evidence:'visual'};
  const match=reconcile([row('Patagonia Better Sweater fleece'),row('Patagonia Better Sweater jacket'),row('Patagonia down jacket')],'',v);
  assert.equal(match.items.length,2);
  assert.equal(match.identity.name,'Patagonia Better Sweater');
});
test('keeps a legible book title as the item model for title-based comps',()=>{
  const title='The Seven Husbands of Evelyn Hugo';
  const book={subject:'product',brand:'',model:title,type:'book',name:title,evidence:'printed'};
  assert.equal(book.name,title);
  const rows=[row(title+' by Taylor Jenkins Reid','Books'),row(title+' Hardcover','Books'),row('The Seven Husbands of Evelyn Hugo novel','Books')];
  const result=reconcile(rows,'',book);
  assert.equal(result.identity.name,title);
  assert.equal(result.identity.source,'Possible model');
  assert.equal(result.items.length,3);
});
test('unconfirmed model does not inherit unrelated category prices',()=>{
  const res=reconcile([row('drill'),row('saw'),row('hammer')],'',guess);
  assert.equal(res.items.length,0);
  assert.deepEqual(res.identity.choices,['Makita XDT16']);
});
test('OCR label can defer to a legible model label',()=>{
  const res=reconcile([row('Makita XDT16'),row('Makita XDT17')],'XDT17',guess);
  assert.equal(res.identity.source,'Label match');
  assert.equal(res.items[0].title,'Makita XDT17');
});
test('a conflicting visual model never inherits a different drill price',()=>{
  const result=reconcile(Array(4).fill(row('Makita XDT17')),'',guess);
  assert.equal(result.items.length,0);
  assert.equal(result.identity.source,'Conflicting models');
  assert.ok(result.identity.choices.includes('Makita XDT17'));
});
test('different editions of one family are offered separately',()=>{
  const v={subject:'product',brand:'Nike',model:'Air Force 1',type:'shoe',name:'Nike Air Force 1',evidence:'printed'};
  const rows=['CW2288','CZ8065'].flatMap(code=>Array(3).fill(row('Nike Air Force 1 '+code,'Shoes')));
  const result=reconcile(rows,'',v);
  assert.equal(result.items.length,0);
  assert.equal(result.identity.choices.length,2);
});
test('numeric edition labels separated by punctuation are preserved',()=>{
  const v={subject:'product',brand:'Nike',model:'Air Force 1',type:'shoe',name:'Nike Air Force 1',evidence:'printed'};
  const rows=[row("Nike Air Force 1 '07 CW2288-111"),row('Nike Air Force 10')];
  assert.deepEqual(matchingListings(rows,v),[rows[0]]);
});

test('a hand or person cannot inherit products from visual marketplace results',()=>{
  const res=reconcile([row('Apple iPhone 16 Pro','Phones'),row('Apple iPhone 16 Pro','Phones')],'',
    {subject:'body_part',name:'',brand:'',model:'',type:'',evidence:'unknown'});
  assert.equal(res.identity.source,'No product detected');
  assert.equal(res.items.length,0);
});
