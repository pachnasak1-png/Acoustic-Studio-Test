import { chromium } from 'playwright';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { extname, join, normalize } from 'node:path';
const root=process.cwd();
const mime={'.html':'text/html','.js':'text/javascript','.map':'application/json'};
const server=createServer(async(req,res)=>{
 try{
  const pathname=decodeURIComponent(new URL(req.url,'http://127.0.0.1').pathname);
  const file=normalize(join(root,pathname));
  if(!file.startsWith(root))throw new Error('bad path');
  const body=await readFile(file);res.writeHead(200,{'content-type':mime[extname(file)]||'application/octet-stream','cache-control':'no-store'});res.end(body);
 }catch(e){res.writeHead(404);res.end(String(e))}
});
await new Promise(resolve=>server.listen(4173,'127.0.0.1',resolve));
let browser;
try{
 browser=await chromium.launch({headless:true,args:['--autoplay-policy=no-user-gesture-required']});
 const page=await browser.newPage();
 page.on('console',msg=>{if(msg.type()==='error')process.stderr.write(msg.text()+'\\n')});
 page.on('pageerror',error=>process.stderr.write(String(error)+'\\n'));
 await page.goto('http://127.0.0.1:4173/stagemix-ai-live-stream-v1/tests/soundtouch-audio-test.html');
 await page.waitForFunction(()=>window.__soundtouchTestResult!==undefined,null,{timeout:120000});
 const result=await page.evaluate(()=>window.__soundtouchTestResult);
 if(!result.ok)throw new Error(JSON.stringify(result));
 process.stdout.write(JSON.stringify(result,null,2)+'\\n');
}finally{if(browser)await browser.close();server.close()}
