import React, { useEffect, useMemo, useRef, useState } from "react";
import { WebView } from "react-native-webview";

// Decodifica fora do React. Se o celular atrasar, guarda só o JPEG mais recente.
const html = `<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{margin:0;background:black}canvas{display:block;width:100vw;height:100vh}</style>
<canvas></canvas><script>
const canvas = document.querySelector("canvas"), ctx = canvas.getContext("2d");
let atual, ultimo, ocupado=false, total=0, inicio=performance.now();
function avisar(valor){ window.ReactNativeWebView.postMessage(String(valor)); }
async function desenhar(){
  if(ocupado) return;
  ocupado=true;
  try {
    while(ultimo){
      const {jpeg, fluxo}=ultimo;
      ultimo=null;
      const img=await createImageBitmap(new Blob([jpeg], {type:"image/jpeg"}));
      if(fluxo===atual){
        if(canvas.width!==img.width || canvas.height!==img.height){
          canvas.width=img.width; canvas.height=img.height;
        }
        ctx.drawImage(img,0,0);
        total++;
        const agora=performance.now();
        if(agora-inicio>=1000){
          avisar(Math.round(total*1000/(agora-inicio)));
          total=0; inicio=agora;
        }
      }
      img.close();
    }
  } catch(e){ avisar("erro"); }
  finally { ocupado=false; }
}
async function abrir(url){
  if(atual) atual.abort();
  const fluxo=atual=new AbortController();
  ultimo=null;
  try{
    const resposta=await fetch(url,{signal:fluxo.signal,cache:"no-store"});
    if(!resposta.ok || !resposta.body) throw Error();
    const leitor=resposta.body.getReader();
    let parte=new Uint8Array(4), pos=0, cabecalho=true;
    while(fluxo===atual){
      const {done,value}=await leitor.read();
      if(done) throw Error();
      for(let i=0;i<value.length;){
        const n=Math.min(parte.length-pos,value.length-i);
        parte.set(value.subarray(i,i+n),pos); i+=n; pos+=n;
        if(pos!==parte.length) continue;
        if(cabecalho){
          const tamanho=new DataView(parte.buffer).getUint32(0);
          if(!tamanho || tamanho>16777216) throw Error();
          parte=new Uint8Array(tamanho);
        }else{
          ultimo={jpeg:parte,fluxo}; desenhar();
          parte=new Uint8Array(4);
        }
        pos=0; cabecalho=!cabecalho;
      }
    }
  }catch(e){ if(fluxo===atual) avisar("erro"); }
}
</script>`;

export default function TelaContinua({ origem, url, falha, fps }) {
  const ref = useRef(null);
  const [pronto, setPronto] = useState(false);
  const fonte = useMemo(() => ({ html, baseUrl: origem }), [origem]);
  const ultimo = useRef(Date.now());
  useEffect(() => {
    const id = setInterval(() => {
      if (Date.now() - ultimo.current > 5000) falha();
    }, 1000);
    return () => clearInterval(id);
  }, [falha]);
  useEffect(() => {
    if (!pronto) return;
    ref.current?.injectJavaScript("abrir(" + JSON.stringify(url) + "); true;");
  }, [url, pronto]);
  return <WebView ref={ref} source={fonte} scrollEnabled={false}
    style={{ flex: 1, backgroundColor: "black" }}
    onLoad={() => setPronto(true)} onError={falha} onRenderProcessGone={falha}
    onMessage={({nativeEvent: {data}}) => {
      if (data === "erro") return falha();
      ultimo.current = Date.now();
      fps(Number(data));
    }} />;
}
