import https from 'node:https'; import http from 'node:http'; import fs from 'node:fs';
https.createServer({key:fs.readFileSync('k.pem'),cert:fs.readFileSync('c.pem')},(req,res)=>{
  const p=http.request({host:'127.0.0.1',port:8765,path:req.url,method:req.method,headers:{...req.headers,host:'localhost:8765'}},r=>{res.writeHead(r.statusCode,r.headers);r.pipe(res)});
  p.on('error',()=>{res.destroy()}); req.pipe(p);
}).listen(8443);
