import React, { useRef, useEffect } from "react";
import { WebView } from "react-native-webview";

// Só o SDP passa pela ponte React Native. O WebView apresenta o vídeo diretamente.
const fonte = { html: `<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{margin:0;background:black}video{width:100vw;height:100vh;object-fit:fill}</style>
<video autoplay muted playsinline></video><audio autoplay></audio><script>
const video=document.querySelector("video");
const enviar=d=>window.ReactNativeWebView.postMessage(JSON.stringify(d));
let pc, canal, nivel=2, teto=2, bons=0, ruins=0, anterior, falhou=false;
function falhar(){
  if(falhou) return;
  falhou=true;
  if(pc) pc.close();
  enviar({erro:true});
}
function ajustar(n){
  nivel=n; bons=ruins=0;
  if(canal && canal.readyState==="open") canal.send(String(nivel));
}
function perfil(n){ teto=n; ajustar(n); }
const som=document.querySelector("audio");
function volume(ativo){
  som.muted=!ativo;
  if(ativo && som.srcObject) som.play().catch(()=>enviar({bloqueado:true}));
}
async function iniciar(n,comSom,ativo){
  try {
    perfil(n);
    pc=new RTCPeerConnection({iceServers:[]});
    const t=pc.addTransceiver("video",{direction:"recvonly"});
    if(t.setCodecPreferences && RTCRtpReceiver.getCapabilities){
      const codecs=RTCRtpReceiver.getCapabilities("video").codecs.filter(c=>c.mimeType.toLowerCase()==="video/h264");
      if(!codecs.length) return falhar();
      t.setCodecPreferences(codecs);
    }
    if(comSom) pc.addTransceiver("audio",{direction:"recvonly"});
    volume(ativo);
    // O PC confirma suporte antes de trocar o HTTP pelo canal ordenado.
    const mouse=pc.createDataChannel("mouse",{ordered:true});
    mouse.onmessage=e=>{if(e.data==="pronto") enviar({mouse:true})};
    mouse.onclose=()=>enviar({mouse:false});
    document.addEventListener("message",e=>{
      if(mouse.readyState==="open") mouse.send(e.data);
      else enviar({mouse:false,pendente:e.data});
    });
    canal=pc.createDataChannel("qualidade");
    canal.onopen=()=>ajustar(nivel);
    pc.onconnectionstatechange=()=>{if(pc.connectionState==="failed") falhar()};
    pc.ontrack=e=>{
      if(e.track.kind==="audio"){
        som.srcObject=new MediaStream([e.track]);
        som.play().catch(()=>enviar({bloqueado:true}));
        return;
      }
      video.srcObject=new MediaStream([e.track]);
      video.play().catch(falhar);
    };
    await pc.setLocalDescription(await pc.createOffer());
    if(pc.iceGatheringState!=="complete") await new Promise(resolve=>{
      pc.onicegatheringstatechange=()=>{if(pc.iceGatheringState==="complete") resolve()};
      setTimeout(resolve,1800);
    });
    enviar({sdp:pc.localDescription.sdp,nivel});
    setInterval(medir,1000);
  } catch(e){falhar()}
}
function responder(sdp){
  pc.setRemoteDescription({type:"answer",sdp}).catch(falhar);
}
async function medir(){
  if(falhou || !video.videoWidth) return;
  const stats=await pc.getStats();
  stats.forEach(s=>{
    if(s.type!=="inbound-rtp" || s.kind!=="video") return;
    const a=anterior; anterior=s;
    if(!a) return;
    const frames=s.framesDecoded-a.framesDecoded;
    if(frames>0) enviar({fps:Math.round(frames*1000/Math.max(1,s.timestamp-a.timestamp)),nivel});
    const perda=Math.max(0,s.packetsLost-a.packetsLost);
    const taxa=perda/Math.max(1,perda+s.packetsReceived-a.packetsReceived);
    const lento=taxa>0.025 || s.jitter>0.08 || frames<15;
    ruins=lento?ruins+1:0;
    bons=!lento && taxa<0.005 && frames>=18?bons+1:0;
    if(ruins>=2 && nivel>0) ajustar(nivel-1);
    else if(bons>=10 && nivel<teto) ajustar(nivel+1);
  });
}
window.addEventListener("pagehide",()=>pc && pc.close());
</script>` };

export default function TelaVideo({ comSom, somAtivo, setSomAtivo, mouseRTC, pc, pedir, qualidade, falha, fps }) {
  const ref = useRef(null);
  const iniciou = useRef(false);
  const limite = useRef(Date.now() + 13000);
  useEffect(() => {
    const id = setInterval(() => {
      if (Date.now() > limite.current) falha();
    }, 1000);
    return () => { clearInterval(id); mouseRTC.current = null; };
  }, [falha, mouseRTC]);
  useEffect(() => {
    if (iniciou.current) ref.current?.injectJavaScript("perfil(" + (qualidade + 1) + "); true;");
  }, [qualidade]);
  useEffect(() => {
    if (iniciou.current) ref.current?.injectJavaScript("volume(" + somAtivo + "); true;");
  }, [somAtivo]);
  const mensagem = async ({nativeEvent: {data}}) => {
    const d = JSON.parse(data);
    if (d.bloqueado) { setSomAtivo(false); return; }
    if (d.erro) { mouseRTC.current = null; return falha(); }
    if (typeof d.mouse === "boolean") {
      mouseRTC.current = d.mouse ? item => {
        if (!ref.current) return false;
        ref.current.postMessage(JSON.stringify(item));
        return true;
      } : null;
      if (d.pendente) {
        const item = JSON.parse(d.pendente);
        const rota = item.acao === "rolar" ? "/controle/rolagem" : "/controle/mouse";
        await pedir(pc, rota, {...item, token: pc.token}, 5000);
      }
      return;
    }
    if (d.sdp) {
      const r = await pedir(pc, "/controle/video", {token: pc.token, sdp: d.sdp, nivel: d.nivel}, 11000);
      if (!ref.current) return;
      if (!r.ok) return falha();
      ref.current.injectJavaScript("responder(" + JSON.stringify(r.sdp) + "); true;");
    } else if (d.fps) {
      limite.current = Date.now() + 5000;
      fps(d.fps);
    }
  };
  return <WebView ref={ref} source={fonte} scrollEnabled={false}
    style={{flex: 1, backgroundColor: "black"}} androidLayerType="hardware"
    mediaPlaybackRequiresUserAction={false} allowsInlineMediaPlayback
    onError={falha} onRenderProcessGone={falha} onMessage={mensagem}
    onLoad={() => {
      iniciou.current = true;
      ref.current?.injectJavaScript("iniciar(" + [qualidade + 1, !!comSom, !!somAtivo].join(",") + "); true;");
    }} />;
}
