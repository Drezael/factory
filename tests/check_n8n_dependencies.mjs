// Offline runtime compatibility for targeted security dependency updates.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import net from 'node:net';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url),root='/opt/factory-security/node_modules';
const versions={'cross-spawn':'7.1.0','http-proxy-middleware':'3.0.11','ws':'8.23.0'};
const pnpm='/usr/local/lib/node_modules/n8n/node_modules/.pnpm';
for(const [name,version] of Object.entries(versions)){
 const dirs=fs.readdirSync(pnpm).filter(d=>d.startsWith(name+'@'));assert(dirs.length);
 for(const dir of dirs)assert.equal(JSON.parse(fs.readFileSync(path.join(pnpm,dir,'node_modules',name,'package.json'))).version,version);
}
const spawn=require(root+'/cross-spawn');
const spawned=spawn.sync(process.execPath,['-e','process.stdout.write(process.argv[1])','literal;$value'],{encoding:'utf8'});
assert.equal(spawned.status,0);assert.equal(spawned.stdout,'literal;$value');
const ws=require(root+'/ws');
const wss=new ws.WebSocketServer({host:'127.0.0.1',port:0});await new Promise(r=>wss.once('listening',r));
wss.on('connection',socket=>socket.on('message',data=>socket.send(data)));
const client=new ws.WebSocket('ws://127.0.0.1:'+wss.address().port);
await new Promise((resolve,reject)=>{client.once('open',()=>client.send('compatibility'));client.once('message',data=>{assert.equal(data.toString(),'compatibility');client.ping('ping');});client.once('pong',resolve);client.once('error',reject);});
client.close();await new Promise(r=>client.once('close',r));await new Promise(r=>wss.close(r));
const target=http.createServer((req,res)=>res.end('proxy-ok'));
await new Promise(r=>target.listen(0,'127.0.0.1',r));
const {createProxyMiddleware}=require(root+'/http-proxy-middleware');
const proxy=createProxyMiddleware({target:'http://127.0.0.1:'+target.address().port,pathFilter:'/allowed',ws:true});
const front=http.createServer((req,res)=>proxy(req,res,()=>{res.statusCode=404;res.end();}));
front.on('upgrade',proxy.upgrade);await new Promise(r=>front.listen(0,'127.0.0.1',r));
async function request(route){return await new Promise((resolve,reject)=>{http.get({host:'127.0.0.1',port:front.address().port,path:route},res=>{let body='';res.on('data',data=>body+=data);res.on('end',()=>resolve({status:res.statusCode,body}));}).on('error',reject);});}
assert.deepEqual(await request('/allowed/ok'),{status:200,body:'proxy-ok'});
assert.equal((await request('/outside')).status,404);
const reset=net.connect(front.address().port,'127.0.0.1');await new Promise(r=>reset.once('connect',r));
reset.write('GET /outside HTTP/1.1\r\nHost: localhost\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n\r\n');
await new Promise(r=>setTimeout(r,10));reset.resetAndDestroy();await new Promise(r=>setTimeout(r,30));
assert.equal((await request('/allowed/after-reset')).status,200);
front.closeAllConnections();target.closeAllConnections();await Promise.all([new Promise(r=>front.close(r)),new Promise(r=>target.close(r))]);
console.log(JSON.stringify({passed:true,versions,spawn_literal_args:true,websocket_echo_ping_pong:true,proxy_allowed_outside_and_reset:true}));
