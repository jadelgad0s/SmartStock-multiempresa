const {test}=require('node:test');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const path=require('node:path');
const {JSDOM}=require('jsdom');
const root=path.resolve(__dirname,'../..');
const source=p=>readFileSync(path.join(root,p),'utf8');
const tick=()=>new Promise(resolve=>setImmediate(resolve));

async function pantalla(t,options={}) {
 const dialog=source('templates/base.html').match(/<dialog id="ss-carga"[\s\S]*?<\/dialog>/)[0];
 const route=options.route||'/dashboard/';
 const dom=new JSDOM(dialog+source('templates/usuarios/bienvenida_inicio.html'),{url:'https://la-fragua.example'+route,runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window;t.after(()=>w.close());
 let now=0,sequence=0,loaded=options.loaded!==false;
 const timers=new Map();
 w.setTimeout=(fn,ms=0)=>{const id=++sequence;timers.set(id,{at:now+ms,fn});return id;};
 w.clearTimeout=id=>timers.delete(id);
 Object.defineProperty(w.HTMLImageElement.prototype,'complete',{get:()=>loaded});
 Object.defineProperty(w.HTMLImageElement.prototype,'naturalWidth',{get:()=>loaded?320:0});
 w.HTMLImageElement.prototype.decode=options.decode||(()=>Promise.resolve());
 const el=w.document.getElementById('ss-carga');let openings=0;
 el.showModal=()=>{el.open=true;openings++;};el.close=()=>{el.open=false;};
 await tick();
 w.eval(source('static/js/transicion_acceso.js'));
 const helpers=w.SSAccesoTransicion;
 if(options.storageError)w.Storage.prototype.setItem=()=>{throw new w.DOMException('No disponible','SecurityError');};
 const saved=helpers.prepararInicio({nombre:options.name||'Ferretería La Fragua',logo:options.logo||'/static/branding/empresas/la-fragua.hash.png'},route);
 if(options.before)options.before(w);
 w.eval(source('static/js/carga.js'));await tick();
 async function advance(ms) {
  const end=now+ms;
  while(true) {
   const entry=[...timers.entries()].filter(([,v])=>v.at<=end).sort((a,b)=>a[1].at-b[1].at)[0];
   if(!entry)break;
   now=entry[1].at;timers.delete(entry[0]);entry[1].fn();await tick();
  }
  now=end;await tick();
 }
 return {w,el,helpers,saved,advance,openings:()=>openings,load:async()=>{loaded=true;el.querySelector('img').dispatchEvent(new w.Event('load'));await tick();}};
}

test('la bienvenida se muestra una vez, con el logo decodificado y al menos 1,2 segundos de visibilidad',async t=>{
 const c=await pantalla(t);
 assert.equal(c.el.open,true);assert.match(c.el.textContent,/Bienvenido a Ferretería La Fragua/);
 assert.equal(c.el.querySelector('img').hidden,false);
 assert.equal(c.w.sessionStorage.getItem('smartstock:bienvenida-inicio'),null);
 await c.advance(1199);assert.equal(c.el.open,true);
 await c.advance(301);assert.equal(c.el.open,false);assert.equal(c.openings(),1);
 assert.ok(c.w.document.getElementById('ss-carga-texto'));
});

test('la bienvenida acompaña todas las solicitudes iniciales sin abrir otro indicador',async t=>{
 const c=await pantalla(t);let finishAccess,finishData;
 const access=c.w.SmartStockCarga('Comprobando acceso…',()=>new Promise(resolve=>{finishAccess=resolve;}));
 await c.advance(1800);assert.equal(c.el.open,true);
 finishAccess();await access;
 const data=c.w.SmartStockCarga('Cargando inventario…',()=>new Promise(resolve=>{finishData=resolve;}));
 await c.advance(500);assert.equal(c.el.open,true);assert.equal(c.openings(),1);
 assert.match(c.el.textContent,/Bienvenido/);assert.doesNotMatch(c.el.textContent,/Cargando inventario/);
 finishData();await data;await c.advance(120);assert.equal(c.el.open,false);
 let finishLater;const later=c.w.SmartStockCarga('Guardando movimiento…',()=>new Promise(resolve=>{finishLater=resolve;}));
 await c.advance(120);assert.equal(c.el.open,true);assert.equal(c.el.classList.contains('ss-bienvenida'),false);
 assert.match(c.el.textContent,/Guardando movimiento/);finishLater();await later;assert.equal(c.el.open,false);
});

test('una imagen lenta usa un respaldo visible y un decode tardío no vuelve a cambiarla',async t=>{
 let decode;const c=await pantalla(t,{decode:()=>new Promise(resolve=>{decode=resolve;})});
 await c.advance(800);const image=c.el.querySelector('img'),fallback=c.el.querySelector('[data-bienvenida-respaldo]');
 assert.equal(image.hidden,true);assert.equal(fallback.hidden,false);
 decode();await tick();assert.equal(image.hidden,true);
 await c.advance(1199);assert.equal(c.el.open,true);
 await c.advance(301);assert.equal(c.el.open,false);
});

test('el mínimo comienza al terminar la carga de la imagen y un fallo nunca deja un icono roto',async t=>{
 const c=await pantalla(t,{loaded:false});await c.advance(300);await c.load();
 await c.advance(1199);assert.equal(c.el.open,true);await c.advance(301);assert.equal(c.el.open,false);
 const broken=await pantalla(t,{loaded:false});
 broken.el.querySelector('img').dispatchEvent(new broken.w.Event('error'));await tick();
 assert.equal(broken.el.querySelector('img').hidden,true);
 assert.equal(broken.el.querySelector('[data-bienvenida-respaldo]').hidden,false);
 await broken.advance(1500);assert.equal(broken.el.open,false);
});

test('un error de datos permite mostrar el resultado de la pantalla después del mínimo',async t=>{
 const c=await pantalla(t);let reject;
 const request=c.w.SmartStockCarga('Cargando existencias…',()=>new Promise((_,r)=>{reject=r;}));
 reject(new Error('Sin conexión'));await assert.rejects(request,/Sin conexión/);
 assert.equal(c.el.open,true);await c.advance(1500);assert.equal(c.el.open,false);
});

test('salir de la página cancela la bienvenida y volver no la reproduce',async t=>{
 const c=await pantalla(t,{loaded:false});c.w.dispatchEvent(new c.w.Event('pagehide'));
 assert.equal(c.el.open,false);await c.advance(3000);assert.equal(c.el.open,false);
 c.w.dispatchEvent(new c.w.PageTransitionEvent('pageshow',{persisted:true}));assert.equal(c.el.open,false);
});

test('las marcas externas se descartan y el nombre se trata como texto',async t=>{
 const c=await pantalla(t,{name:'<img src=x onerror=alert(1)>',logo:'https://otra.example/foto.png'});
 assert.equal(c.el.querySelector('h2 img'),null);assert.match(c.el.querySelector('h2').textContent,/<img/);
 assert.equal(c.el.querySelector('img').hidden,true);assert.equal(c.el.querySelector('img').getAttribute('src'),null);
 await c.advance(1500);assert.equal(c.el.open,false);
});

test('datos vencidos, corruptos o de otra ruta no abren la bienvenida y se descartan',async t=>{
 for(const value of ['no es JSON',JSON.stringify({nombre:'La Fragua',destino:'/otra/',expira:Date.now()+5000}),JSON.stringify({nombre:'La Fragua',destino:'/dashboard/',expira:Date.now()-1})]){
  const c=await pantalla(t,{before:w=>w.sessionStorage.setItem('smartstock:bienvenida-inicio',value)});
  assert.equal(c.el.open,false);assert.equal(c.w.sessionStorage.getItem('smartstock:bienvenida-inicio'),null);
 }
 const blocked=await pantalla(t,{storageError:true});assert.equal(blocked.saved,false);assert.equal(blocked.el.open,false);
});

test('la cuenta de contacto recibe la misma bienvenida en su ruta inicial anidada',async t=>{
 const c=await pantalla(t,{route:'/contacto/bandeja/',name:'Atención de SmartStock'});
 assert.equal(c.saved,true);assert.equal(c.el.open,true);
 assert.match(c.el.textContent,/Bienvenido a Atención de SmartStock/);
 for(const route of ['//otra.example/','/../sistema/','/dashboard/?dato=1'])assert.equal(c.helpers.prepararInicio({},route),false);
 await c.advance(1500);assert.equal(c.el.open,false);
});
