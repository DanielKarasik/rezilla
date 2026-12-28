import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const html=readFileSync(new URL('../Rezilla.html',import.meta.url),'utf8');
const script=html.split('<script>')[1].split('</script>')[0];
const element=()=>({value:'',textContent:'',removeAttribute(){},replaceChildren(){},append(){},focus(){},closest(){return false}});
const nodes=Object.fromEntries([...html.matchAll(/id="(\w+)"/g)].map(m=>[m[1],element()]));
for(const [key,value] of Object.entries({fee:'15',extras:'8',goal:'20',itemCondition:'Used'}))nodes[key].value=value;
const document={getElementById:id=>nodes[id],querySelectorAll:()=>[],createElement:element,addEventListener(){}};
const {show,update,defectReserveForTest:unused}=vm.runInNewContext(script+';({show,update})',{document,window:{}});
const confirmed=(items,photoSearch=false,resultCount=items.length)=>show(items,photoSearch,resultCount,{name:'Test model',source:'Likely model'});
test.afterEach(()=>{
 nodes.itemCondition.value='Used';
 nodes.sales.value='';
 nodes.soldCount.value='';
 nodes.unsoldCount.value='';
});
test('automatic verdict uses buy price and rejects outliers and broken items',()=>{
 const items=[95,110,120,130,999].map(price=>({price:String(price),title:'Headphones',condition:'Used'}));
 confirmed([...items,{price:'20',title:'Headphones for parts',condition:'Used'}]);
 nodes.cost.value='45';
 update();
 assert.equal(nodes.verdict.textContent,'Yes');
 assert.equal(nodes.net.textContent,'$34.97');
 nodes.cost.value='60';
 update();
 assert.equal(nodes.verdict.textContent,'No');
 assert.equal(nodes.net.textContent,'$19.97');
 confirmed([items[3]]);
 update();
 assert.equal(nodes.verdict.textContent,'Yes');
 assert.equal(nodes.net.textContent,'$31.45');
 assert.match(nodes.status.textContent,/Low confidence: fewer than 3 matches/);
 confirmed([items[2],items[3]]);
 update();
 assert.equal(nodes.verdict.textContent,'Yes');
 assert.match(nodes.status.textContent,/2 used comps used for pricing/);
 assert.match(nodes.status.textContent,/Low confidence: fewer than 3 matches/);
});
test('a completed search reports uncertainty when profit cannot be estimated',()=>{
 nodes.cost.value='$1';
 confirmed([],true,0);
 update();
 assert.equal(nodes.verdict.textContent,'Unsure');
 assert.match(nodes.status.textContent,/received your photo/);
 nodes.cost.value='$45.00';
 assert.match(nodes.caption.textContent,/Too few/);
 assert.equal(nodes.net.textContent,'');
 confirmed([95,100,105].map(price=>({price:String(price),title:'Headphones',condition:'Used'})));
 update();
 assert.equal(nodes.verdict.textContent,'Yes');
 assert.equal(nodes.net.textContent,'$23.50');
});
test('an eBay visual fallback cannot produce a verdict before identity confirmation',()=>{
 nodes.cost.value='1';
 const items=Array.from({length:4},()=>({price:'100',title:'Apple iPhone 15',condition:'Used'}));
 show(items,true,4,{name:'Apple iPhone 15',source:'eBay visual suggestion'});
 update();
 assert.equal(nodes.net.textContent,'');
 assert.equal(nodes.verdict.textContent,'');
 assert.match(nodes.status.textContent,/visual suggestion/);
 assert.equal(nodes.matches.hidden,false);
});
test('a no-product result never says eBay received the photo',()=>{
 show([],true,0,{name:'No product detected',source:'No product detected'});
 assert.match(nodes.status.textContent,/No product detected/);
 assert.doesNotMatch(nodes.status.textContent,/eBay received/);
});
test('broad identity cannot produce a verdict, while a confirmed item can create an editable draft',()=>{
 const items=[95,110,120,130].map(price=>({price:String(price),title:'Sony WH-1000XM4',condition:'Used'}));
 nodes.cost.value='45';
 show(items,true,4,{name:'Headphones',source:'Category only'});
 update();
 assert.equal(nodes.net.textContent,'');
 assert.equal(nodes.listing.hidden,true);

 confirmed(items,true,4);
 update();
 assert.equal(nodes.verdict.textContent,'Yes');
 assert.equal(nodes.listing.hidden,false);
 nodes['makeDraft'].onclick();
 assert.equal(nodes.draftFields.hidden,false);
 assert.equal(nodes.draftTitle.value,'Test model');
 assert.equal(nodes.draftPrice.value,'103.50');
 assert.equal(nodes.draftCondition.value,'Used');
 assert.match(nodes.draftDescription.value,/review the photos/);
});
test('valuation only uses listings matching the condition being purchased',()=>{
 const items=[95,110,120].map(price=>({price:String(price),title:'Sony WH-1000XM4',condition:'Used'}))
   .concat([150,160,170].map(price=>({price:String(price),title:'Sony WH-1000XM4',condition:'New'})));
 nodes.cost.value='45';
 confirmed(items);
 update();
 assert.equal(nodes.median.textContent,'$110.00');
 nodes.itemCondition.value='New';
 nodes.itemCondition.onchange();
 assert.equal(nodes.median.textContent,'$160.00');
 assert.equal(nodes.net.textContent,'$69.40');
});
test('manual sold comps can produce a reviewed listing draft without active asks',()=>{
 nodes.cost.value='45';
 nodes.sales.value='85 100 120';
 confirmed([],false,0);
 update();
 assert.equal(nodes.verdict.textContent,'Yes');
 assert.equal(nodes.listing.hidden,false);
 nodes['makeDraft'].onclick();
 assert.equal(nodes.draftPrice.value,'100.00');
});
test('checks the full result page and handles scattered prices',()=>{
 const listings=values=>values.map(price=>({price:String(price),title:'Watch',condition:'Used'}));
 nodes.cost.value='1';
 const varied=[2,4,8,16,32,64,128,256,512,1024];
 confirmed(listings([...varied,...Array(14).fill(100)]),true);
 update();
 assert.equal(nodes.verdict.textContent,'Yes');
 assert.equal(nodes.median.textContent,'$100.00');
 confirmed(listings(varied),true);
 update();
 assert.match(nodes.caption.textContent,/Low confidence/);
 assert.equal(nodes.sale.textContent,'$7.20');
 assert.equal(nodes.verdict.textContent,'No');
 confirmed([],true,24);
 update();
 assert.match(nodes.status.textContent,/No used comps match after exclusions/);
 assert.equal(nodes.verdict.textContent,'Unsure');
});
test('vehicle photo pricing excludes merchandise, parts and different models',()=>{
 const car=(model,price)=>({categories:[model,'eBay Motors','Cars & Trucks','Lamborghini'],title:'Lamborghini '+model,condition:'Used',price:String(price)});
 const results=[{title:'Aventador poster',price:'20',categories:['Art Posters']},
   {title:'Bumper',price:'1200',categories:['Parts & Accessories']},
   car('Aventador',285000),car('Gallardo',150000),car('Huracan',220000),
   car('Aventador',449995),car('Aventador',1499000)];
 assert.equal(show(results,true),'Lamborghini Aventador');
 update();
 assert.match(nodes.status.textContent,/3 used/);
 assert.equal(nodes.net.textContent,'$285,000 – $1,499,000');
 assert.equal(nodes.verdict.textContent,'Asking prices');
 assert.equal(nodes.math.hidden,true);
});
test('sold inputs replace the discount and compute the ended-listing share',()=>{
 nodes.sandbox.hidden=true;
 nodes.cost.value='45';
 nodes.sales.value='85 100 120';
 nodes.soldCount.value='12';
 nodes.unsoldCount.value='4';
 confirmed([110,120,130].map(price=>({price:String(price),title:'Watch',condition:'Used'})));
 update();
 assert.equal(nodes.net.textContent,'$32.00');
 assert.equal(nodes.sale.textContent,'$100.00');
 assert.match(nodes.source.textContent,/75.0%/);
 nodes.sales.value='85 100';
 update();
 assert.equal(nodes.net.textContent,'');
 nodes.sales.value='';
 nodes.soldCount.value='0';
 nodes.unsoldCount.value='0';
 update();
 assert.equal(nodes.sale.textContent,'$108.00');
 assert.doesNotMatch(nodes.source.textContent,/%/);
});
test('spoken price supports currency, words and cents while rejecting unrelated speech',()=>{
 const parse=vm.runInNewContext(script+';spokenPrice',{document,window:{}});
 for(const [text,expected] of [['$12.50',1250],['twenty-five dollars',2500],['one hundred and five dollars and fifty cents',10550],['forty five dollars',4500],['nine point zero five',905],['75 cents',75],['$1,200.00',120000],['zero',0]]){
   assert.equal(parse(text),expected,text);
 }
 for(const text of ['twenty or thirty','-10','yes','one dollar and 120 cents',''])assert.ok(Number.isNaN(parse(text)),text);
});
test('frame movement resets stabilization',()=>{
 const diff=vm.runInNewContext(script+';difference',{document,window:{}});
 const a=[1,2,3,255],b=[41,42,43,255];
 assert.equal(diff(a,a),0);
 assert.equal(diff(a,b),40);
 assert.equal(diff(null,a),Infinity);
});

test('profit range includes fees and flags verdicts near the goal',()=>{
  const calculate=vm.runInNewContext(script+';calculate',{document,window:{}});
  const result=calculate([9000,10000,11000,12000,13000],6000,1500,800,2000);
  assert.equal(result.low,9000);
  assert.equal(result.high,10800);
  assert.equal(result.profitLow,850);
  assert.equal(result.profitHigh,2380);
  assert.equal(result.sensitive,true);
  const sold=calculate([9000,10000,11000],0,0,0,2000,false,true);
  assert.equal(sold.low,9000);
  assert.equal(sold.high,11000);
  assert.equal(sold.sensitive,false);
});

test('typed defects add condition reserves to profit and profit range',()=>{
 const {calculate,defectReserveForTest}=vm.runInNewContext(script+';({calculate,defectReserveForTest:description=>defectReserve(description).amount})',{document,window:{}});
 nodes.defects.value='';
 const clear=calculate([10000,11000,12000],4500,1500,800,2000);
 nodes.defects.value='cracked screen and missing charger';
 const damaged=calculate([10000,11000,12000],4500,1500,800,2000);
 assert.equal(damaged.condition.amount,6500);
 assert.equal(damaged.net,clear.net-6500);
 assert.equal(damaged.profitLow,clear.profitLow-6500);
 assert.equal(defectReserveForTest('not working and scratches'),11000);
});

test('condition reserve still counts when base profit is already negative',()=>{
 const {calculate}=vm.runInNewContext(script+';({calculate})',{document,window:{}});
 nodes.defects.value='';
 const base=calculate([10000,11000,12000],16000,1500,800,2000);
 nodes.defects.value='cracked screen';
 const withReserve=calculate([10000,11000,12000],16000,1500,800,2000);
 assert.ok(base.net<0);
 assert.equal(withReserve.net,base.net-withReserve.condition.amount);
 assert.ok(withReserve.net<base.net);
});
