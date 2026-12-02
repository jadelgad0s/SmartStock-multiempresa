const {test}=require('node:test');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const path=require('node:path');
const {JSDOM,VirtualConsole}=require('jsdom');
const fuente=readFileSync(path.resolve(__dirname,'../../static/js/sesion.js'),'utf8');
const tick=()=>new Promise(resolve=>setImmediate(resolve));

async function pantalla(t){
 const dom=new JSDOM('<form id="ss-cerrar-sesion" action="/cerrar-sesion/" method="post"><input name="csrfmiddlewaretoken" value="csrf-ensayo"><input name="refresh"></form>',
  {url:'http://localhost/dashboard/',runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:new VirtualConsole()});
 const w=dom.window,requests=[],envios=[];t.after(()=>w.close());
 w.setInterval=()=>1;
 w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
 w.HTMLDialogElement.prototype.close=function(){this.open=false;};
 const form=w.document.querySelector('form');
 form.requestSubmit=()=>{envios.push(Object.fromEntries(new w.FormData(form)));form.dispatchEvent(new w.Event('submit'));};
 w.localStorage.setItem('access_token','access-ensayo');w.localStorage.setItem('refresh_token','refresh-ensayo');
 w.localStorage.setItem('usuario','datos-ensayo');w.localStorage.setItem('smartstock-theme','dark');
 w.fetch=(url,options)=>new Promise(resolve=>requests.push({url,options,resolve}));
 w.eval(fuente);await tick();
 const responder=async(status=200)=>{requests[0].resolve({status,ok:status===200,json:async()=>({id:'familia-ensayo',ahora:1000,expira:1100,aviso_segundos:120})});await tick();};
 return{w,requests,envios,responder};
}

test('cierre explícito envía formulario con CSRF y refresh sin adelantarse al servidor',async t=>{
 const c=await pantalla(t);await c.responder();
 c.w.document.querySelector('[data-sesion-salir]').click();
 assert.deepEqual(c.envios,[{csrfmiddlewaretoken:'csrf-ensayo',refresh:'refresh-ensayo'}]);
 assert.equal(c.requests.length,1); // La navegación del formulario confirma el cierre.
 assert.equal(c.w.localStorage.getItem('access_token'),null);
 assert.equal(c.w.localStorage.getItem('refresh_token'),null);
 assert.equal(c.w.localStorage.getItem('smartstock-theme'),'dark');
});

test('sesión revocada por el servidor limpia credenciales y solicita cierre web',async t=>{
 const c=await pantalla(t);await c.responder(401);
 assert.equal(c.w.localStorage.getItem('access_token'),null);
 assert.equal(c.w.localStorage.getItem('refresh_token'),null);
 assert.equal(c.requests[1].options.method,'POST');
 assert.equal(c.requests[1].options.body.get('csrfmiddlewaretoken'),'csrf-ensayo');
 assert.equal(c.requests[1].options.keepalive,true);
});
