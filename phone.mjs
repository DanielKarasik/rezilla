import https from 'node:https';
import {app} from './server.mjs';
import {networkInterfaces} from 'node:os';
import {randomBytes} from 'node:crypto';
import {mkdtempSync,writeFileSync,readFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

const networks=Object.values(networkInterfaces()).flat().filter(n=>n.family==='IPv4'&&!n.internal&&/^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.)/.test(n.address));
const host=networks.find(n=>n.address===process.argv[2])?.address ?? networks[0]?.address;
if(!host)throw Error('Connect this Mac to private Wi-Fi first.');
const {REZILLA_TLS_CERT:cert,REZILLA_TLS_KEY:key}=process.env;
if(Boolean(cert)!==Boolean(key))throw Error('Set both TLS file paths.');
const port=cert?8790:8788;
const scheme=cert?'https:':'http:';
const previous=process.argv[3]?new URL(readFileSync(process.argv[3],'utf8')):null;
if(previous && (previous.protocol!==scheme || previous.host!==host+':'+port||!/^\/[a-f0-9]{36}\/$/.test(previous.pathname)))throw Error('Invalid phone link');
const prefix=previous?previous.pathname.slice(0,-1):'/'+randomBytes(18).toString('hex');
const web=app(process.env,fetch,prefix);
const server=cert?https.createServer({cert:readFileSync(cert),key:readFileSync(key)},
  (req,res)=>web.emit('request',req,res)):web;
server.listen(port,host,()=>{
  if(previous){console.log('Existing phone link restored');return}
  const dir=mkdtempSync(join(tmpdir(),'rezilla-phone-'));
  const url=scheme+'//'+host+':'+port+prefix+'/';
  writeFileSync(join(dir,'url'),url,{mode:0o600});
  console.log('Private phone link saved in '+dir+'/url');
  console.log('Use on trusted Wi-Fi only. Stop with Control-C.');
});
