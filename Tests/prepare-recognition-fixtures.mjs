import {mkdirSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

const root=fileURLToPath(new URL('.',import.meta.url));
const out=root+'recognition-fixtures/';
mkdirSync(out,{recursive:true});
function crop(source,id,size,x,y){
  execFileSync('sips',['-s','format','jpeg','-s','formatOptions','88','-c',String(size),String(size),
    '--cropOffset',String(y),String(x),root+source,'--out',out+id+'.jpg'],{stdio:'ignore'});
}

// Generated product grid: top three rows are clear views; bottom three are difficult views.
const size=185,pitch=208,start=15;
for(let index=0;index<18;index++){
  const row=Math.floor(index/6),col=index%6;
  const even=String(index*2+1).padStart(2,'0');
  const odd=String(index*2+2).padStart(2,'0');
  crop('recognition-grid.png','R'+even,size,start+col*pitch,start+row*pitch);
  crop('recognition-grid.png','R'+odd,size,start+col*pitch,start+(row+3)*pitch);
}

// Four negative/held-item controls in a 2-by-2 generated grid.
const negativeSize=575,offset=[20,655];
for(let row=0;row<2;row++)for(let col=0;col<2;col++)
  crop('recognition-negative-grid.png','N'+String(row*2+col+1).padStart(2,'0'),negativeSize,offset[col],offset[row]);
console.log('Prepared 40 recognition fixtures in Tests/recognition-fixtures/.');
