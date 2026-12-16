import TelaVideo from "./TelaVideo";
import TelaContinua from "./TelaContinua";
import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  AppState,
  FlatList,
  Image,
  KeyboardAvoidingView,
  Linking,
  PanResponder,
  Platform,
  ScrollView,
  StatusBar,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  Vibration,
  View,
  useWindowDimensions,
} from "react-native";
import AsyncStorage from "@react-native-async-storage/async-storage";
import { CameraView, useCameraPermissions } from "expo-camera";
import * as DocumentPicker from "expo-document-picker";
import { Directory, File, Paths } from "expo-file-system";
import * as ImagePicker from "expo-image-picker";
import * as Network from "expo-network";

const CHAVE = "@controle-celular/computadores";
const PORTA_PADRAO = 8765;

const cor = {
  fundo: "#16181f",
  cartao: "#22252f",
  borda: "#33374a",
  texto: "#eceef4",
  mudo: "#8f96aa",
  primaria: "#4f8cff",
  perigo: "#e5575f",
  ok: "#3ecf8e",
  botao: "#2e3242",
};

const nomeDoCelular = () => {
  const c = Platform.constants || {};
  const marca = String(c.Brand || "").trim();
  const modelo = String(c.Model || "").trim();
  if (
    marca &&
    (modelo.toLocaleLowerCase() === marca.toLocaleLowerCase() ||
      modelo.toLocaleLowerCase().startsWith(`${marca.toLocaleLowerCase()} `))
  ) {
    return modelo;
  }
  return [marca, modelo].filter(Boolean).join(" ") || "Meu celular";
};

// Conversa com o programa do PC
async function pedir(pc, caminho, corpo, tempoMs = 10000) {
  const controle = new AbortController();
  const timer = setTimeout(() => controle.abort(), tempoMs);
  try {
    const resposta = await fetch(
      `http://${pc.host}:${pc.porta || PORTA_PADRAO}${caminho}`,
      {
        method: corpo ? "POST" : "GET",
        headers: { "Content-Type": "application/json" },
        body: corpo ? JSON.stringify(corpo) : undefined,
        signal: controle.signal,
      }
    );
    return await resposta.json();
  } catch (e) {
    return {
      ok: false,
      offline: true,
      mensagem:
        "Não consegui falar com o computador. Abra o programa no PC e confira se os dois estão no mesmo Wi-Fi.",
    };
  } finally {
    clearTimeout(timer);
  }
}

async function registrarNoPc({ host, porta, pin }) {
  const nome = nomeDoCelular();
  const r = await pedir({ host, porta }, "/registrar", { pin, nome, modelo: nome });
  if (!r.ok) throw new Error(r.mensagem || "Não foi possível registrar.");
  return {
    id: `${host}:${porta}`,
    nome: r.pc_nome || host,
    host,
    porta,
    token: r.token,
  };
}

async function descobrirComputadoresNaRede() {
  const ip = await Network.getIpAddressAsync();
  const octetos = ip.split(".").map(Number);
  const ipValido =
    octetos.length === 4 &&
    octetos.every((octeto) => Number.isInteger(octeto) && octeto >= 0 && octeto <= 255);
  const privado =
    ipValido &&
    (octetos[0] === 10 ||
      (octetos[0] === 172 && octetos[1] >= 16 && octetos[1] <= 31) ||
      (octetos[0] === 192 && octetos[1] === 168));
  if (!privado) {
    throw new Error("Conecte o celular à mesma rede Wi-Fi do PC e tente novamente.");
  }

  const rede = octetos.slice(0, 3).join(".");
  const encontrados = [];
  const tamanhoLote = 32;
  for (let inicio = 1; inicio <= 254; inicio += tamanhoLote) {
    const hosts = Array.from(
      { length: Math.min(tamanhoLote, 255 - inicio) },
      (_, indice) => `${rede}.${inicio + indice}`
    ).filter((host) => host !== ip);
    const respostas = await Promise.all(
      hosts.map(async (host) => {
        const resultado = await pedir(
          { host, porta: PORTA_PADRAO },
          "/descobrir",
          null,
          600
        );
        if (
          !resultado.ok ||
          resultado.app !== "controle-celular" ||
          !resultado.este_celular_conectado
        ) {
          return null;
        }
        return {
          id: `${host}:${PORTA_PADRAO}`,
          nome: resultado.pc_nome || host,
          host,
          porta: PORTA_PADRAO,
        };
      })
    );
    encontrados.push(...respostas.filter(Boolean));
  }
  return encontrados;
}

function Botao({ texto, onPress, estilo = "normal", desativado, carregando }) {
  const fundo =
    estilo === "primario" ? cor.primaria : estilo === "perigo" ? cor.perigo : cor.botao;
  return (
    <TouchableOpacity
      onPress={onPress}
      disabled={desativado || carregando}
      activeOpacity={0.75}
      style={[
        s.botao,
        { backgroundColor: estilo === "fantasma" ? "transparent" : fundo },
        (desativado || carregando) && { opacity: 0.5 },
      ]}
    >
      {carregando ? (
        <ActivityIndicator color="#fff" />
      ) : (
        <Text style={[s.botaoTexto, estilo === "fantasma" && { color: cor.mudo }]}>
          {texto}
        </Text>
      )}
    </TouchableOpacity>
  );
}

// ---------- Tela: lista de computadores salvos ----------
function TelaLista({
  computadores,
  computadoresEncontrados,
  buscandoComputadores,
  erroBusca,
  computadorAdicionando,
  onBuscarComputadores,
  onAdicionarComputador,
  onAbrir,
}) {
  return (
    <View style={s.tela}>
      <Text style={s.titulo}>Controle do Celular</Text>
      <Text style={s.sub}>Computadores salvos e encontrados na mesma rede Wi-Fi</Text>

      <ScrollView style={{ marginTop: 16 }} contentContainerStyle={{ gap: 10 }}>
        <Botao
          texto="Procurar computadores na rede"
          onPress={onBuscarComputadores}
          carregando={buscandoComputadores}
        />
        {!!erroBusca && <Text style={s.erro}>{erroBusca}</Text>}
        {computadores.length === 0 && (
          <View style={s.cartao}>
            <Text style={s.cartaoTitulo}>Nenhum computador salvo</Text>
            <Text style={s.mudo}>
              Abra o programa no PC e procure-o na rede. Confirme para adicioná-lo ou use
              “Adicionar computador” para ler o QR code.
            </Text>
          </View>
        )}
        {computadoresEncontrados.length > 0 && (
          <>
            <Text style={s.cartaoTitulo}>Computadores encontrados</Text>
            {computadoresEncontrados.map((pc) => (
              <View key={pc.id} style={s.cartao}>
                <Text style={s.cartaoTitulo}>🖥  {pc.nome}</Text>
                <Text style={s.mudo}>{pc.host}</Text>
                <View style={{ marginTop: 12 }}>
                  <Botao
                    texto="Confirmar e adicionar"
                    estilo="primario"
                    onPress={() => onAdicionarComputador(pc)}
                    carregando={computadorAdicionando === pc.host}
                    desativado={computadorAdicionando !== null}
                  />
                </View>
              </View>
            ))}
          </>
        )}
        {computadores.map((pc) => (
          <TouchableOpacity key={pc.id} style={s.cartao} onPress={() => onAbrir(pc.id)}>
            <Text style={s.cartaoTitulo}>🖥  {pc.nome}</Text>
            <Text style={s.mudo}>{pc.host}</Text>
          </TouchableOpacity>
        ))}
      </ScrollView>
    </View>
  );
}

// ---------- Tela: adicionar computador (QR ou código) ----------
function lerQrRegistro({ raw, data }) {
  let adb = false;
  for (const valor of [raw, data]) {
    if (typeof valor !== "string") continue;
    const texto = valor.replace(/\0+$/, "").trim();
    if (/^WIFI:T:ADB;/i.test(texto)) adb = true;
    let d;
    try { d = JSON.parse(texto); } catch { continue; }
    if (d?.app !== "controle-celular" || typeof d.host !== "string") continue;
    const host = d.host.trim();
    const porta = Number(d.porta ?? PORTA_PADRAO);
    const pin = String(d.pin);
    if (!/^\d{1,3}(\.\d{1,3}){3}$/.test(host) || host.split(".").some(n => Number(n) > 255)) continue;
    if (!Number.isInteger(porta) || porta < 1 || porta > 65535 || !/^\d{6}$/.test(pin)) continue;
    return { host, porta, pin };
  }
  throw new Error(adb
    ? "Esse QR é da depuração sem fio do Android. No PC, abra “Registrar com QR Code (app)”."
    : "Leia o QR de “Registrar com QR Code” no PC ou use a aba Código com o IP e os 6 dígitos.");
}

function TelaNovo({ onVoltar, onSalvar }) {
  const [modo, setModo] = useState("qr");
  const [permissao, pedirPermissao] = useCameraPermissions();
  const lido = useRef(false);
  const [ocupado, setOcupado] = useState(false);
  const [erro, setErro] = useState("");
  const [host, setHost] = useState("");
  const [pin, setPin] = useState("");

  const registrar = useCallback(
    async (dados) => {
      setOcupado(true);
      setErro("");
      try {
        const pc = await registrarNoPc(dados);
        await onSalvar(pc);
      } catch (e) {
        setErro(e.message);
        lido.current = false;
      } finally {
        setOcupado(false);
      }
    },
    [onSalvar]
  );

  const aoEscanear = (evento) => {
    if (lido.current || ocupado) return;
    lido.current = true;
    try {
      registrar(lerQrRegistro(evento));
    } catch (e) {
      setErro(e.message);
      setTimeout(() => { lido.current = false; }, 1500);
    }
  };

  const aoDigitar = () => {
    const [ip, portaDigitada, ...extras] = host.trim().split(":");
    const porta = Number(portaDigitada ?? PORTA_PADRAO);
    const codigo = pin.replace(/\D/g, "");
    if (!ip || codigo.length !== 6) {
      setErro("Informe o IP do PC e o código de 6 dígitos.");
      return;
    }
    if (extras.length || !Number.isInteger(porta) || porta < 1 || porta > 65535) {
      setErro("Confira a porta após o IP do PC.");
      return;
    }
    registrar({ host: ip, porta, pin: codigo });
  };

  return (
    <View style={s.tela}>
      <TouchableOpacity onPress={onVoltar}>
        <Text style={s.link}>‹ Voltar</Text>
      </TouchableOpacity>
      <Text style={s.titulo}>Adicionar computador</Text>

      <View style={s.abas}>
        {[
          ["qr", "QR code"],
          ["codigo", "Código"],
        ].map(([id, rotulo]) => (
          <TouchableOpacity
            key={id}
            style={[s.aba, modo === id && s.abaAtiva]}
            onPress={() => {
              setModo(id);
              setErro("");
            }}
          >
            <Text style={[s.abaTexto, modo === id && { color: "#fff" }]}>{rotulo}</Text>
          </TouchableOpacity>
        ))}
      </View>

      {modo === "qr" ? (
        !permissao ? (
          <ActivityIndicator color={cor.primaria} style={{ marginTop: 40 }} />
        ) : !permissao.granted ? (
          <View style={[s.cartao, { marginTop: 16 }]}>
            <Text style={s.cartaoTitulo}>Precisamos da câmera</Text>
            <Text style={[s.mudo, { marginBottom: 12 }]}>
              A câmera só é usada para ler o QR code mostrado no PC.
            </Text>
            <Botao texto="Permitir câmera" estilo="primario" onPress={pedirPermissao} />
          </View>
        ) : (
          <View style={s.camera}>
            <CameraView
              style={{ flex: 1 }}
              facing="back"
              barcodeScannerSettings={{ barcodeTypes: ["qr"] }}
              onBarcodeScanned={ocupado ? undefined : aoEscanear}
            />
            {ocupado && (
              <View style={s.cameraCarregando}>
                <ActivityIndicator size="large" color="#fff" />
                <Text style={{ color: "#fff", marginTop: 8 }}>Registrando...</Text>
              </View>
            )}
          </View>
        )
      ) : (
        <View style={{ marginTop: 16, gap: 10 }}>
          <Text style={s.mudo}>IP do PC (inclua a porta se aparecer após o IP)</Text>
          <TextInput
            style={s.campo}
            value={host}
            onChangeText={setHost}
            placeholder="192.168.0.15"
            placeholderTextColor={cor.mudo}
            keyboardType="url"
            autoCapitalize="none"
          />
          <Text style={s.mudo}>Código de 6 dígitos</Text>
          <TextInput
            style={s.campo}
            value={pin}
            onChangeText={setPin}
            placeholder="482 913"
            placeholderTextColor={cor.mudo}
            keyboardType="number-pad"
            maxLength={7}
          />
          <Botao texto="Registrar" estilo="primario" onPress={aoDigitar} carregando={ocupado} />
        </View>
      )}

      {!!erro && <Text style={s.erro}>{erro}</Text>}
    </View>
  );
}

function TelaPassoAPasso({ onVoltar }) {
  return (
    <ScrollView style={s.tela} contentContainerStyle={{ paddingBottom: 32, gap: 12 }}>
      <TouchableOpacity onPress={onVoltar}>
        <Text style={s.link}>‹ Voltar</Text>
      </TouchableOpacity>
      <Text style={s.titulo}>Passo a passo</Text>
      <Text style={s.sub}>Cadastre computadores e conecte o celular pelo Wi-Fi.</Text>

      <View style={s.cartao}>
        <Text style={s.cartaoTitulo}>1. Prepare o PC</Text>
        <Text style={[s.mudo, { lineHeight: 20 }]}>
          Abra o programa Controle do Celular no PC. Deixe o PC e o celular na mesma
          rede Wi-Fi e permita o acesso em redes privadas se o Windows perguntar.
        </Text>
      </View>

      <View style={s.cartao}>
        <Text style={s.cartaoTitulo}>2. Encontre e adicione o computador</Text>
        <Text style={[s.mudo, { lineHeight: 20 }]}>
          Com o PC aberto na mesma rede Wi-Fi, toque em “Procurar computadores na rede”
          e confirme para adicionar. Se não encontrar, no PC toque em “Registrar com QR
          Code” e leia o QR aqui. Sem câmera, escolha “Código” e informe o IP e o código
          de 6 dígitos mostrados no PC.
        </Text>
      </View>

      <View style={s.cartao}>
        <Text style={s.cartaoTitulo}>3. Escolha na lista</Text>
        <Text style={[s.mudo, { lineHeight: 20 }]}>
          Depois de confirmar, o computador fica salvo nesta lista. Para adicionar
          outros, repita a busca ou use o QR/código. Toque no nome de um computador
          para abrir as opções dele.
        </Text>
      </View>

      <View style={s.cartao}>
        <Text style={s.cartaoTitulo}>4. Conecte</Text>
        <Text style={[s.mudo, { lineHeight: 20 }]}>
          Toque em “Conectar este celular ao PC”. Na primeira vez, siga o pareamento
          indicado pelo app: ative “Depuração sem fio” nas Opções do desenvolvedor e
          leia com o celular o QR code de pareamento mostrado no PC. Depois, use o
          botão de conectar normalmente.
        </Text>
      </View>

      <View style={s.cartao}>
        <Text style={s.cartaoTitulo}>Conectar somente pelo cabo USB</Text>
        <Text style={[s.mudo, { lineHeight: 20 }]}>
          No Android, ative “Depuração USB” nas Opções do desenvolvedor, conecte o
          celular ao PC com um cabo que transmita dados e deixe a tela desbloqueada.
          Se aparecer “Permitir depuração USB?”, toque em “Permitir”. No programa do
          PC, clique em “Usar cabo USB”. Essa opção mantém a conexão pelo cabo e não
          precisa de Wi-Fi.{"\n\n"}
          “Conectar automaticamente” é diferente: ele começa pelo cabo, mas muda
          para Wi-Fi; nesse modo, PC e celular precisam estar na mesma rede.
        </Text>
      </View>

      <Text style={[s.mudo, { lineHeight: 20 }]}>
        Para a conexão sem fio pelo app, use Android 11 ou mais recente e mantenha os
        dois aparelhos na mesma rede Wi-Fi.
      </Text>
    </ScrollView>
  );
}

// ---------- Tela: um computador ----------
function TelaDetalhe({ pc, onVoltar, onEsquecer, onMensagens, onControle }) {
  const [online, setOnline] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const [mensagem, setMensagem] = useState("");
  const [sucesso, setSucesso] = useState(false);
  const [precisaParear, setPrecisaParear] = useState(false);
  const [aguardando, setAguardando] = useState(false);
  const [porta, setPorta] = useState("");

  const verificar = useCallback(async () => {
    setOnline(null);
    const r = await pedir(pc, "/ping", null, 4000);
    setOnline(!!r.ok);
  }, [pc]);

  useEffect(() => {
    verificar();
  }, [verificar]);

  // Enquanto o pareamento está em andamento, pergunta ao PC como está
  useEffect(() => {
    if (!aguardando) return;
    const id = setInterval(async () => {
      const r = await pedir(pc, "/estado", { token: pc.token }, 5000);
      if (r.mensagem) setMensagem(r.mensagem);
      if (r.conectado || r.fase === "ok") {
        setSucesso(true);
        setPrecisaParear(false);
        setAguardando(false);
      } else if (r.fase === "erro") {
        setSucesso(false);
        setAguardando(false);
      }
    }, 2500);
    const parar = setTimeout(() => setAguardando(false), 200000);
    return () => {
      clearInterval(id);
      clearTimeout(parar);
    };
  }, [aguardando, pc]);

  const conectar = async () => {
    setOcupado(true);
    setMensagem("");
    const r = await pedir(
      pc,
      "/conectar",
      { token: pc.token, porta: porta.trim() || undefined },
      45000
    );
    setSucesso(!!r.ok);
    setPrecisaParear(!!r.precisa_parear);
    setMensagem(r.mensagem || "");
    setOcupado(false);
  };

  const abrirOpcoesDeDesenvolvedor = () =>
    Linking.sendIntent("android.settings.APPLICATION_DEVELOPMENT_SETTINGS").catch(() =>
      Linking.openSettings()
    );

  const iniciarPareamento = async () => {
    const r = await pedir(pc, "/parear-adb", { token: pc.token });
    setMensagem(r.mensagem || "");
    if (!r.ok) {
      setSucesso(false);
      return;
    }
    setAguardando(true);
    abrirOpcoesDeDesenvolvedor();
  };

  const esquecer = () =>
    Alert.alert("Esquecer computador", `Remover ${pc.nome} deste celular?`, [
      { text: "Cancelar", style: "cancel" },
      { text: "Esquecer", style: "destructive", onPress: onEsquecer },
    ]);

  return (
    <ScrollView style={s.tela} contentContainerStyle={{ paddingBottom: 40 }}>
      <TouchableOpacity onPress={onVoltar}>
        <Text style={s.link}>‹ Voltar</Text>
      </TouchableOpacity>
      <Text style={s.titulo}>🖥  {pc.nome}</Text>
      <View style={s.linhaStatus}>
        <View
          style={[
            s.ponto,
            { backgroundColor: online === null ? cor.mudo : online ? cor.ok : cor.perigo },
          ]}
        />
        <Text style={s.mudo}>
          {pc.host} ·{" "}
          {online === null ? "verificando..." : online ? "programa aberto" : "sem resposta"}
        </Text>
        <TouchableOpacity onPress={verificar}>
          <Text style={[s.link, { marginLeft: 10 }]}>atualizar</Text>
        </TouchableOpacity>
      </View>

      <View style={{ marginTop: 20, gap: 10 }}>
        <Botao
          texto="📱  Conectar este celular ao PC"
          estilo="primario"
          onPress={conectar}
          carregando={ocupado}
        />
        <Botao texto="🖥  Controlar este PC" onPress={onControle} />
        <Botao texto="💬  Mensagens, fotos e arquivos" onPress={onMensagens} />
        {!!mensagem && (
          <Text style={[s.mensagem, { color: sucesso ? cor.ok : cor.texto }]}>{mensagem}</Text>
        )}
        {aguardando && (
          <View style={s.linhaStatus}>
            <ActivityIndicator color={cor.primaria} />
            <Text style={[s.mudo, { marginLeft: 8 }]}>Aguardando o pareamento...</Text>
          </View>
        )}
      </View>

      {precisaParear && (
        <View style={[s.cartao, { marginTop: 16 }]}>
          <Text style={s.cartaoTitulo}>Primeira vez? Faça o pareamento</Text>
          <Text style={[s.mudo, { lineHeight: 20 }]}>
            1. Toque no botão abaixo. O PC mostra um QR code.{"\n"}
            2. Nas Opções do desenvolvedor, ligue a “Depuração sem fio”.{"\n"}
            3. Toque em “Parear dispositivo com código QR” e escaneie o QR do PC.
          </Text>
          <View style={{ height: 12 }} />
          <Botao texto="🔗  Iniciar pareamento" onPress={iniciarPareamento} />
          <View style={{ height: 6 }} />
          <Botao
            texto="Abrir opções do desenvolvedor"
            estilo="fantasma"
            onPress={abrirOpcoesDeDesenvolvedor}
          />
        </View>
      )}

      <View style={[s.cartao, { marginTop: 16 }]}>
        <Text style={s.cartaoTitulo}>Avançado</Text>
        <Text style={[s.mudo, { marginBottom: 8 }]}>
          Se a conexão não achar o celular sozinha, digite a porta que aparece na tela
          “Depuração sem fio” (ao lado do IP).
        </Text>
        <TextInput
          style={s.campo}
          value={porta}
          onChangeText={setPorta}
          placeholder="Porta (opcional), ex.: 37215"
          placeholderTextColor={cor.mudo}
          keyboardType="number-pad"
        />
      </View>

      <View style={{ marginTop: 24 }}>
        <Botao texto="Esquecer este computador" estilo="fantasma" onPress={esquecer} />
      </View>
    </ScrollView>
  );
}

// ---------- Mensagens com o PC (texto, links, imagens e arquivos) ----------

// <api-mensagens>
const LIMITE_ENVIO_BYTES = 30 * 1024 * 1024;
const PADRAO_URL = /https?:\/\/[^\s<>"']+/gi;

const urlDoArquivo = (pc, id) =>
  `http://${pc.host}:${pc.porta || PORTA_PADRAO}/arquivo/${id}?token=${encodeURIComponent(pc.token)}`;
const urlDaMiniatura = (pc, id) =>
  `http://${pc.host}:${pc.porta || PORTA_PADRAO}/miniatura/${id}?token=${encodeURIComponent(pc.token)}`;
const MIME_POR_EXTENSAO = {
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".jfif": "image/jpeg",
  ".png": "image/png",
  ".gif": "image/gif",
  ".webp": "image/webp",
  ".bmp": "image/bmp",
  ".heic": "image/heic",
  ".mp4": "video/mp4",
  ".m4v": "video/x-m4v",
  ".mov": "video/quicktime",
  ".3gp": "video/3gpp",
  ".mkv": "video/x-matroska",
  ".webm": "video/webm",
  ".avi": "video/x-msvideo",
};

function mimeDaMidia(m) {
  const extensao = (/\.[a-z0-9]{1,8}$/i.exec(String(m.nome || "")) || [""])[0].toLowerCase();
  return MIME_POR_EXTENSAO[extensao] || (m.tipo === "video" ? "video/mp4" : m.tipo === "imagem" ? "image/jpeg" : "application/octet-stream");
}

function partirTextoComLinks(texto) {
  const partes = [];
  let posicao = 0;
  for (const achado of String(texto || "").matchAll(PADRAO_URL)) {
    const url = achado[0].replace(/[.,;:!?)]+$/, "");
    if (achado.index > posicao) partes.push({ texto: texto.slice(posicao, achado.index) });
    partes.push({ texto: url, url });
    posicao = achado.index + url.length;
  }
  if (posicao < String(texto || "").length) partes.push({ texto: texto.slice(posicao) });
  return partes;
}

function formatarTamanho(bytes) {
  if (!bytes && bytes !== 0) return "";
  const unidades = ["B", "KB", "MB", "GB"];
  let valor = Number(bytes);
  let i = 0;
  while (valor >= 1024 && i < unidades.length - 1) {
    valor /= 1024;
    i += 1;
  }
  return i === 0 ? `${Math.round(valor)} B` : `${valor.toFixed(1).replace(".", ",")} ${unidades[i]}`;
}

function formatarHora(iso, agora = new Date()) {
  const achou = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(String(iso || ""));
  if (!achou) return "";
  const [, ano, mes, dia, hora, minuto] = achou;
  const hoje =
    Number(ano) === agora.getFullYear() &&
    Number(mes) === agora.getMonth() + 1 &&
    Number(dia) === agora.getDate();
  return hoje ? `${hora}:${minuto}` : `${dia}/${mes} ${hora}:${minuto}`;
}

function nomeDaUri(uri, padrao) {
  try {
    return decodeURIComponent(String(uri || "").split("/").pop() || "") || padrao;
  } catch (e) {
    return padrao;
  }
}

async function lerBase64(uri) {
  const resposta = await fetch(uri);
  const blob = await resposta.blob();
  return await new Promise((resolve, reject) => {
    const leitor = new FileReader();
    leitor.onerror = () => reject(new Error("Não consegui ler o arquivo."));
    leitor.onload = () => resolve(String(leitor.result).split(",")[1] || "");
    leitor.readAsDataURL(blob);
  });
}

const listarMensagens = (pc) => pedir(pc, "/mensagens", { token: pc.token });
const enviarTexto = (pc, texto) => pedir(pc, "/mensagem/texto", { token: pc.token, texto });
function enviarArquivo(pc, dados, progresso) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `http://${pc.host}:${pc.porta || PORTA_PADRAO}/mensagem/arquivo`);
    xhr.setRequestHeader("Content-Type", "application/json");
    xhr.timeout = 180000;
    xhr.upload.onprogress = e => {
      if (e.total > 0) progresso(e.loaded, e.total);
    };
    xhr.onload = () => {
      try { resolve(JSON.parse(xhr.responseText)); }
      catch { reject(new Error("Resposta inválida do PC.")); }
    };
    xhr.onerror = () => reject(new Error("Conexão interrompida."));
    xhr.ontimeout = () => reject(new Error("O PC demorou para responder."));
    xhr.onabort = () => reject(new Error("Envio cancelado."));
    xhr.send(JSON.stringify({ token: pc.token, ...dados }));
  });
}
const fixarMensagem = (pc, id, fixada) =>
  pedir(pc, "/mensagem/fixar", { token: pc.token, id, fixada });
const apagarMensagem = (pc, id) => pedir(pc, "/mensagem/apagar", { token: pc.token, id });
// </api-mensagens>

function Balao({ m, pc, onLongPress, onOpenMedia }) {
  const meu = m.de === "celular";
  const url = m.tem_arquivo ? urlDoArquivo(pc, m.id) : null;
  const segurar = () => onLongPress(m);
  return (
    <TouchableOpacity
      activeOpacity={0.9}
      onLongPress={segurar}
      delayLongPress={350}
      style={[sm.balao, meu ? sm.balaoMeu : sm.balaoDele]}
    >
      <Text style={sm.balaoCab}>
        {meu ? "Você" : pc.nome} · {formatarHora(m.hora)}
        {m.fixada ? "  📌" : ""}
      </Text>
      {m.tipo === "imagem" && url ? (
        <TouchableOpacity
          activeOpacity={0.85}
          onPress={() => onOpenMedia(m)}
          onLongPress={segurar}
        >
          <Image source={{ uri: url }} style={sm.imagem} resizeMode="cover" />
        </TouchableOpacity>
      ) : null}
      {m.tipo === "video" && url ? (
        <View>
          <TouchableOpacity
            activeOpacity={0.85}
            accessibilityRole="button"
            accessibilityLabel="Abrir vídeo"
            onPress={() => onOpenMedia(m)}
            onLongPress={segurar}
            style={sm.videoPreview}
          >
            <Image
              source={{ uri: urlDaMiniatura(pc, m.id) }}
              style={sm.videoImagem}
              resizeMode="cover"
            />
            <View pointerEvents="none" style={sm.videoPlay}>
              <Text style={sm.videoPlayTexto}>▶</Text>
            </View>
          </TouchableOpacity>
          <Text style={sm.videoNome} numberOfLines={1}>
            🎬 {m.nome} · {formatarTamanho(m.tamanho)}
          </Text>
        </View>
      ) : null}
      {m.tipo === "arquivo" && url ? (
        <TouchableOpacity
          activeOpacity={0.85}
          onPress={() => onOpenMedia(m, true)}
          onLongPress={segurar}
          style={sm.arquivo}
        >
          <Text style={sm.arquivoNome}>📎 {m.nome}</Text>
          <Text style={sm.arquivoSub}>
            {formatarTamanho(m.tamanho)} · toque para baixar
          </Text>
        </TouchableOpacity>
      ) : null}
      {url && (m.tipo === "imagem" || m.tipo === "video") && (
        <TouchableOpacity onPress={() => onOpenMedia(m, true)} style={{ paddingVertical: 8 }}>
          <Text style={sm.arquivoSub}>↓ Salvar no celular</Text>
        </TouchableOpacity>
      )}
      {m.tipo === "texto" || m.tipo === "link" ? (
        <Text style={sm.balaoTexto}>
          {partirTextoComLinks(m.texto).map((parte, i) =>
            parte.url ? (
              <Text key={i} style={sm.linkTexto} onPress={() => Linking.openURL(parte.url)}>
                {parte.texto}
              </Text>
            ) : (
              <Text key={i}>{parte.texto}</Text>
            )
          )}
        </Text>
      ) : null}
    </TouchableOpacity>
  );
}

function TelaMensagens({ pc, onVoltar }) {
  const [lista, setLista] = useState([]);
  const [texto, setTexto] = useState("");
  const [offline, setOffline] = useState(false);
  const [carregou, setCarregou] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [soFixadas, setSoFixadas] = useState(false);
  const [aviso, setAviso] = useState("");
  const refLista = useRef(null);
  const perto = useRef(true);
  const buscando = useRef(false);
  const vivo = useRef(true);
  const ocupado = useRef(false);
  const [progresso, setProgresso] = useState(null);
  const medir = (feito, total) => {
    if (vivo.current && total > 0) setProgresso(Math.min(99, Math.floor(100 * feito / total)));
  };
  const pastaRef = useRef(null);

  const atualizar = useCallback(async () => {
    if (buscando.current) return;
    buscando.current = true;
    const r = await listarMensagens(pc);
    buscando.current = false;
    if (!vivo.current) return;
    setCarregou(true);
    if (r.ok) {
      setOffline(false);
      const nova = r.mensagens || [];
      setLista((antiga) => (JSON.stringify(antiga) === JSON.stringify(nova) ? antiga : nova));
    } else if (r.offline) {
      setOffline(true);
    } else {
      setAviso(r.mensagem || "Não foi possível buscar as mensagens.");
    }
  }, [pc]);

  useEffect(() => {
    vivo.current = true;
    atualizar();
    const id = setInterval(atualizar, 2500);
    return () => {
      vivo.current = false;
      clearInterval(id);
    };
  }, [atualizar]);

  const visiveis = soFixadas ? lista.filter((m) => m.fixada) : lista;

  const abrirMidia = async (m, salvar = false) => {
    if (ocupado.current) return;
    ocupado.current = true;
    let parcial;
    try {
      const mimeType = mimeDaMidia(m);
      const computador = String(pc.id || pc.host).replace(/[^a-zA-Z0-9_-]/g, "_");
      const pasta = new Directory(Paths.cache, "Controle do Celular", computador, String(Number(m.id)));
      pasta.create({ intermediates: true, idempotent: true });
      const nome = String(m.nome || "arquivo").replace(/[\\\/:*?"<>|\x00-\x1f]/g, "_").replace(/^\.+/, "_");
      const arquivo = new File(pasta, nome);
      if (!arquivo.exists) {
        setAviso(`Baixando ${nome}…`);
        setProgresso(0);
        parcial = new File(pasta, ".download-" + Date.now() + ".part");
        await File.downloadFileAsync(urlDoArquivo(pc, m.id), parcial, {
          onProgress: ({bytesWritten, totalBytes}) => medir(bytesWritten, totalBytes || m.tamanho),
        });
        if (m.tamanho > 0 && parcial.size !== Number(m.tamanho)) throw new Error("Download incompleto.");
        await parcial.move(arquivo);
        parcial = null;
      }
      setProgresso(100);
      if (salvar) {
        if (!pastaRef.current) {
          setAviso("Escolha onde guardar a pasta Controle do Celular.");
          const escolhida = await Directory.pickDirectoryAsync();
          const nomePasta = "Controle do Celular";
          const corresponde = d => decodeURIComponent(d.uri).split(/[/:]/).pop() === nomePasta;
          pastaRef.current = corresponde(escolhida) ? escolhida :
            escolhida.list().find(d => d instanceof Directory && corresponde(d)) ||
            escolhida.createDirectory(nomePasta);
        }
        setAviso("Salvando no celular…");
        await arquivo.copy(pastaRef.current, { overwrite: false });
        setAviso(`Salvo em Controle do Celular/${nome}`);
        return;
      }
      if (!(await File.canPreview(arquivo, { mimeType }))) {
        setAviso("A mídia foi baixada, mas não encontrei um app compatível para abri-la.");
        return;
      }
      setAviso("");
      await arquivo.preview({ title: m.nome || "Mídia", mimeType });
    } catch (e) {
      const detalhe = String(e?.message || e);
      if (salvar) pastaRef.current = null;
      if (/cancel/i.test(detalhe)) setAviso("Operação cancelada.");
      else if (/already exists/i.test(detalhe)) setAviso("Já existe um arquivo com esse nome na pasta.");
      else if (/\b404\b/.test(detalhe)) {
        setAviso(
          `O arquivo ${m.nome || "da mídia"} não está mais disponível no PC. Confira a pasta Recebidos e envie-o novamente pelo celular.`
        );
      } else {
        setAviso(`Não consegui abrir ${m.nome || "a mídia"}: ${detalhe}`);
      }
    } finally {
      try { if (parcial?.exists) parcial.delete(); } catch {}
      ocupado.current = false;
      setProgresso(null);
    }
  };

  const enviar = async () => {
    const t = texto.trim();
    if (!t || enviando) return;
    setEnviando(true);
    const r = await enviarTexto(pc, t);
    setEnviando(false);
    if (r.ok) {
      setTexto("");
      setAviso("");
      perto.current = true;
      atualizar();
    } else {
      setAviso(r.mensagem || "Não foi possível enviar.");
    }
  };

  const enviarArquivos = async (itens) => {
    if (ocupado.current) return;
    ocupado.current = true;
    let certos = 0;
    const erros = [];
    for (let i = 0; i < itens.length; i += 1) {
      const item = itens[i];
      setProgresso(0);
      setAviso(`Enviando ${i + 1} de ${itens.length}: ${item.nome}...`);
      try {
        if (item.tamanho && item.tamanho > LIMITE_ENVIO_BYTES) {
          erros.push(`${item.nome}: passa de ${LIMITE_ENVIO_BYTES / (1024 * 1024)} MB`);
          continue;
        }
        const base64 = item.base64 || (await lerBase64(item.uri));
        if (!base64) {
          erros.push(`${item.nome}: arquivo vazio`);
          continue;
        }
        if (base64.length * 0.75 > LIMITE_ENVIO_BYTES) {
          erros.push(`${item.nome}: passa de ${LIMITE_ENVIO_BYTES / (1024 * 1024)} MB`);
          continue;
        }
        const r = await enviarArquivo(pc, { nome: item.nome, mime: item.mime, base64 }, medir);
        if (r.ok) certos += 1;
        else erros.push(`${item.nome}: ${r.mensagem || "falhou"}`);
      } catch (e) {
        erros.push(`${item.nome}: ${e.message || "falhou"}`);
      }
    }
    ocupado.current = false;
    setProgresso(null);
    perto.current = true;
    setAviso(
      erros.length
        ? `${certos} enviado(s). Problemas: ${erros.join("; ")}`
        : `${certos} arquivo(s) enviado(s) para o PC.`
    );
    atualizar();
  };

  const escolherImagens = async () => {
    try {
      const r = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ["images"],
        allowsMultipleSelection: true,
        selectionLimit: 10,
        quality: 0.8,
        base64: true,
      });
      if (r.canceled) return;
      await enviarArquivos(
        r.assets.map((a) => ({
          uri: a.uri,
          nome: a.fileName || nomeDaUri(a.uri, "foto.jpg"),
          mime: a.mimeType || "image/jpeg",
          base64: a.base64,
          tamanho: a.fileSize,
        }))
      );
    } catch (e) {
      setAviso(`Não consegui abrir a galeria: ${e.message || e}`);
    }
  };

  const escolherVideos = async () => {
    try {
      const r = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ["videos"],
        allowsMultipleSelection: true,
        selectionLimit: 10,
      });
      if (r.canceled) return;
      await enviarArquivos(
        r.assets.map((a) => ({
          uri: a.uri,
          nome: a.fileName || nomeDaUri(a.uri, "video.mp4"),
          mime: a.mimeType || "video/mp4",
          tamanho: a.fileSize,
        }))
      );
    } catch (e) {
      setAviso(`Não consegui abrir os vídeos: ${e.message || e}`);
    }
  };

  const escolherArquivos = async () => {
    try {
      const r = await DocumentPicker.getDocumentAsync({
        type: "*/*",
        multiple: true,
        copyToCacheDirectory: true,
      });
      if (r.canceled) return;
      await enviarArquivos(
        r.assets.map((a) => ({
          uri: a.uri,
          nome: a.name || nomeDaUri(a.uri, "arquivo"),
          mime: a.mimeType,
          tamanho: a.size,
        }))
      );
    } catch (e) {
      setAviso(`Não consegui abrir os arquivos: ${e.message || e}`);
    }
  };

  const opcoes = (m) =>
    Alert.alert(m.tem_arquivo ? m.nome || "Arquivo" : "Mensagem", undefined, [
      {
        text: m.fixada ? "Desafixar" : "Fixar",
        onPress: async () => {
          await fixarMensagem(pc, m.id, !m.fixada);
          atualizar();
        },
      },
      {
        text: "Apagar",
        style: "destructive",
        onPress: async () => {
          await apagarMensagem(pc, m.id);
          atualizar();
        },
      },
      { text: "Cancelar", style: "cancel" },
    ]);

  const totalFixadas = lista.filter((m) => m.fixada).length;

  return (
    <KeyboardAvoidingView style={sm.tela} behavior="padding">
      <View style={sm.topo}>
        <TouchableOpacity onPress={onVoltar}>
          <Text style={s.link}>‹ Voltar</Text>
        </TouchableOpacity>
        <TouchableOpacity onPress={() => setSoFixadas((v) => !v)}>
          <Text style={[s.link, soFixadas && { fontWeight: "700" }]}>
            📌 {soFixadas ? "Mostrar todas" : `Fixadas (${totalFixadas})`}
          </Text>
        </TouchableOpacity>
      </View>
      <Text style={s.titulo}>💬  Mensagens</Text>
      <View style={s.linhaStatus}>
        <View
          style={[s.ponto, { backgroundColor: !carregou ? cor.mudo : offline ? cor.perigo : cor.ok }]}
        />
        <Text style={s.mudo}>
          {pc.nome} · {!carregou ? "conectando..." : offline ? "sem conexão" : "conectado"}
        </Text>
      </View>

      <FlatList
        ref={refLista}
        style={sm.lista}
        data={visiveis}
        keyExtractor={(m) => String(m.id)}
        renderItem={({ item }) => (
          <Balao m={item} pc={pc} onLongPress={opcoes} onOpenMedia={abrirMidia} />
        )}
        contentContainerStyle={{ paddingVertical: 12, flexGrow: 1 }}
        onContentSizeChange={() => {
          if (perto.current) refLista.current?.scrollToEnd({ animated: false });
        }}
        onScroll={(e) => {
          const { contentOffset, layoutMeasurement, contentSize } = e.nativeEvent;
          perto.current =
            contentOffset.y + layoutMeasurement.height >= contentSize.height - 80;
        }}
        scrollEventThrottle={100}
        ListEmptyComponent={
          carregou ? (
            <Text style={[s.mudo, sm.vazio]}>
              {soFixadas
                ? "Nenhuma mensagem fixada. Segure o dedo sobre uma mensagem para fixar."
                : "Nenhuma mensagem ainda. Escreva abaixo, envie uma foto (🖼), vídeo (🎬) ou arquivo (📎). O que o PC mandar aparece aqui."}
            </Text>
          ) : null
        }
      />

      {offline ? (
        <Text style={[s.erro, sm.aviso]}>
          Sem conexão com o PC. Confira se o programa está aberto e se os dois estão no mesmo Wi-Fi.
        </Text>
      ) : null}
      {progresso !== null && (
        <View style={{flexDirection: "row", alignItems: "center", gap: 10, paddingVertical: 6}}>
          <View style={{flex: 1, height: 7, borderRadius: 4, backgroundColor: cor.borda}}>
            <View style={{height: 7, borderRadius: 4, width: `${progresso}%`, backgroundColor: cor.ok}} />
          </View>
          <Text style={{color: cor.texto}}>{progresso}%</Text>
        </View>
      )}
      {!!aviso ? <Text style={[s.mudo, sm.aviso]}>{aviso}</Text> : null}

      <View style={sm.composer}>
        <TouchableOpacity style={sm.anexo} onPress={escolherImagens}>
          <Text style={sm.anexoTexto}>🖼</Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={sm.anexo}
          onPress={escolherVideos}
          accessibilityRole="button"
          accessibilityLabel="Enviar vídeo"
        >
          <Text style={sm.anexoTexto}>🎬</Text>
        </TouchableOpacity>
        <TouchableOpacity style={sm.anexo} onPress={escolherArquivos}>
          <Text style={sm.anexoTexto}>📎</Text>
        </TouchableOpacity>
        <TextInput
          style={[s.campo, sm.entrada]}
          value={texto}
          onChangeText={setTexto}
          placeholder="Mensagem ou link"
          placeholderTextColor={cor.mudo}
          multiline
        />
        <TouchableOpacity
          style={[sm.enviar, (!texto.trim() || enviando) && { opacity: 0.5 }]}
          onPress={enviar}
          disabled={!texto.trim() || enviando}
        >
          {enviando ? <ActivityIndicator color="#fff" /> : <Text style={sm.enviarTexto}>➤</Text>}
        </TouchableOpacity>
      </View>
    </KeyboardAvoidingView>
  );
}

// <controle-geometria>
const ZOOM_MAX = 6;
const LIMITE_TOQUE_PX = 10; // até aqui o dedo ainda conta como "toque parado"
const TEMPO_PRESSAO_MS = 450; // segurar assim vira clique direito ou arrasto
const QUALIDADES_TELA = [
  { id: "rapida", nome: "Rápida", w: 800, q: 40, intervalo: 25 },
  { id: "normal", nome: "Normal", w: 1280, q: 55, intervalo: 33 },
  { id: "nitida", nome: "Nítida", w: 1920, q: 70, intervalo: 50 },
];
const VP_TOTAL = { x0: 0, y0: 0, x1: 1, y1: 1 };

const limitar = (v, minimo, maximo) => Math.min(maximo, Math.max(minimo, v));
const vpEhTotal = (vp) => vp.x1 - vp.x0 > 0.999 && vp.y1 - vp.y0 > 0.999;

// Região visível da tela do PC (em 0..1). Largura e altura sempre variam juntas.
function ajustarVp(x0, y0, vw, vh) {
  const w = limitar(vw, 1 / ZOOM_MAX, 1);
  const h = limitar(vh, 1 / ZOOM_MAX, 1);
  const nx = limitar(x0, 0, 1 - w);
  const ny = limitar(y0, 0, 1 - h);
  return { x0: nx, y0: ny, x1: nx + w, y1: ny + h };
}

// Desloca um vetor da superfície (já girada) para o sistema do quadro sem giro.
function vetorDoGiro(dx, dy, giro) {
  if (giro === 90) return [dy, -dx];
  if (giro === 180) return [-dx, -dy];
  if (giro === 270) return [-dy, dx];
  return [dx, dy];
}

// Ponto tocado na superfície (pixels) -> posição na tela do PC (0..1).
function pontoDaSuperficie(px, py, sw, sh, giro, vp) {
  const dx = limitar(px / sw, 0, 1);
  const dy = limitar(py / sh, 0, 1);
  let a = dx;
  let b = dy;
  if (giro === 90) {
    a = dy;
    b = 1 - dx;
  } else if (giro === 180) {
    a = 1 - dx;
    b = 1 - dy;
  } else if (giro === 270) {
    a = 1 - dy;
    b = dx;
  }
  return { x: vp.x0 + a * (vp.x1 - vp.x0), y: vp.y0 + b * (vp.y1 - vp.y0) };
}

// Arrastar o conteúdo com o dedo move a região no sentido contrário.
function moverVp(vp, ddx, ddy, giro) {
  const [da, db] = vetorDoGiro(ddx, ddy, giro);
  const vw = vp.x1 - vp.x0;
  const vh = vp.y1 - vp.y0;
  return ajustarVp(vp.x0 - da * vw, vp.y0 - db * vh, vw, vh);
}

// Zoom mantendo parado o ponto (focoX, focoY) da tela do PC.
function zoomVp(vp, fator, focoX, focoY) {
  const vw = vp.x1 - vp.x0;
  const vh = vp.y1 - vp.y0;
  const novoW = limitar(vw / fator, 1 / ZOOM_MAX, 1);
  const novoH = limitar(vh / fator, 1 / ZOOM_MAX, 1);
  const rx = (focoX - vp.x0) / vw;
  const ry = (focoY - vp.y0) / vh;
  return ajustarVp(focoX - rx * novoW, focoY - ry * novoH, novoW, novoH);
}

// Como esticar um quadro (capturado para vpQuadro) para já refletir o zoom atual,
// enquanto o quadro novo, mais nítido, ainda está a caminho.
function transformacaoDoQuadro(vpQuadro, vpAgora, largura, altura) {
  const fw = vpQuadro.x1 - vpQuadro.x0;
  const fh = vpQuadro.y1 - vpQuadro.y0;
  const vw = vpAgora.x1 - vpAgora.x0;
  const vh = vpAgora.y1 - vpAgora.y0;
  return {
    sx: fw / vw,
    sy: fh / vh,
    tx: ((vpQuadro.x0 - vpAgora.x0) / vw) * largura,
    ty: ((vpQuadro.y0 - vpAgora.y0) / vh) * altura,
  };
}

// Maior caixa com a proporção `aspecto` (largura/altura) que cabe no espaço dado.
function caixaDaTela(maxW, maxH, aspecto) {
  const asp = aspecto > 0 ? aspecto : 16 / 9;
  let w = Math.max(1, maxW);
  let h = w / asp;
  if (h > maxH) {
    h = Math.max(1, maxH);
    w = h * asp;
  }
  return { w: Math.floor(w), h: Math.floor(h) };
}

// A primeira parte da pinça amplia a superfície. Só o excedente recorta a imagem.
function escalaDaPinca(escala, fator, limite) {
  const total = limitar(escala * fator, 1, limite * ZOOM_MAX);
  return { total, zoom: Math.max(1, total / limite) };
}

function urlDoQuadro(pc, vp, qualidade, instante) {
  const n = (v) => v.toFixed(4);
  return (
    `http://${pc.host}:${pc.porta || PORTA_PADRAO}/controle/tela` +
    `?token=${encodeURIComponent(pc.token)}` +
    `&x0=${n(vp.x0)}&y0=${n(vp.y0)}&x1=${n(vp.x1)}&y1=${n(vp.y1)}` +
    `&w=${qualidade.w}&q=${qualidade.q}&t=${instante}`
  );
}

// Envia os comandos do mouse um de cada vez, na ordem. Vários "mover" seguidos
// viram só o último, para o arrasto não ficar atrasado em relação ao dedo.
function criarFilaMouse(enviar) {
  const fila = [];
  let rodando = false;
  const processar = async () => {
    if (rodando) return;
    rodando = true;
    while (fila.length) {
      const item = fila.shift();
      try {
        await enviar(item);
      } catch (e) {
        // um comando perdido não pode travar a fila
      }
    }
    rodando = false;
  };
  return {
    adicionar(item) {
      const ultimo = fila[fila.length - 1];
      if (item.acao === "mover" && ultimo?.acao === "mover" && ultimo.relativo === item.relativo) {
        if (item.relativo) {
          ultimo.dx += item.dx;
          ultimo.dy += item.dy;
        } else fila[fila.length - 1] = item;
      }
      else if (item.acao === "rolar" && ultimo?.acao === "rolar") {
        const total = ultimo.linhas + item.linhas;
        ultimo.linhas = Math.max(-8, Math.min(8, total));
        if (!total) fila.pop();
        else if (total !== ultimo.linhas && fila.length < 3) {
          fila.push({ acao: "rolar", linhas: total - ultimo.linhas });
        }
      } else fila.push(item);
      processar();
    },
  };
}

// Interpreta os dedos na tela. Trabalha em pixels da superfície; quem chama
// converte para a tela do PC. Um dedo: toque = clique, segurar = clique direito,
// segurar e mover (ou modo ✋) = arrastar, deslizar = mover o cursor.
// Dois dedos: mover a imagem e aplicar zoom.
function criarGestos(cb) {
  const st = { modo: "livre", ini: null, ult: null, dist: 0, meio: null, timer: null };
  const limparTimer = () => {
    if (st.timer !== null) {
      cb.cancelar(st.timer);
      st.timer = null;
    }
  };
  const distancia = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  const pontoMedio = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });
  const comecarPinca = (toques) => {
    limparTimer();
    if (st.modo === "arrasto") cb.aoSoltar(st.ult);
    st.modo = "pinca";
    st.dist = Math.max(1, distancia(toques[0], toques[1]));
    st.meio = pontoMedio(toques[0], toques[1]);
  };
  return {
    inicio(toques) {
      limparTimer();
      if (toques.length >= 2) {
        comecarPinca(toques);
        return;
      }
      st.modo = "toque";
      st.ini = toques[0];
      st.ult = toques[0];
      st.timer = cb.agendar(() => {
        st.timer = null;
        if (st.modo === "toque") {
          st.modo = "pressao";
          cb.vibrar();
        }
      }, TEMPO_PRESSAO_MS);
    },
    mover(toques) {
      if (st.modo === "livre") return;
      if (toques.length >= 2) {
        if (st.modo !== "pinca") {
          comecarPinca(toques);
          return;
        }
        const d = Math.max(1, distancia(toques[0], toques[1]));
        const m = pontoMedio(toques[0], toques[1]);
        cb.aoZoom(d / st.dist, m.x, m.y);
        cb.aoPan(m.x - st.meio.x, m.y - st.meio.y);
        st.dist = d;
        st.meio = m;
        return;
      }
      const p = toques[0];
      if (!p) return;
      if (st.modo === "pinca" || st.modo === "pos-pinca") {
        st.modo = "pos-pinca"; // levantou um dedo da pinça: espera soltar tudo
        return;
      }
      if (st.modo === "toque" || st.modo === "pressao") {
        if (distancia(p, st.ini) <= (cb.limite ?? LIMITE_TOQUE_PX)) return;
        limparTimer();
        if (st.modo === "pressao" || cb.arrastarSempre()) {
          st.modo = "arrasto";
          cb.aoBaixar(st.ini);
          cb.aoMover(p);
        } else {
          st.modo = cb.aoDeslizar ? "cursor" : "pan";
          (cb.aoDeslizar || cb.aoPan)(p.x - st.ini.x, p.y - st.ini.y);
        }
        st.ult = p;
        return;
      }
      if (st.modo === "arrasto") {
        cb.aoMover(p);
      } else if (st.modo === "cursor") {
        cb.aoDeslizar(p.x - st.ult.x, p.y - st.ult.y);
      } else if (st.modo === "pan") {
        cb.aoPan(p.x - st.ult.x, p.y - st.ult.y);
      }
      st.ult = p;
    },
    fim() {
      limparTimer();
      if (st.modo === "toque") cb.aoClique(st.ini);
      else if (st.modo === "pressao") cb.aoDireito(st.ini);
      else if (st.modo === "arrasto") cb.aoSoltar(st.ult);
      st.modo = "livre";
    },
    cancelar() {
      limparTimer();
      if (st.modo === "arrasto") cb.aoSoltar(st.ult);
      st.modo = "livre";
    },
    modo: () => st.modo,
  };
}
// O primeiro dedo segura o botão. O segundo pode ser reposicionado sem soltar.
function criarBotaoMouse(enviar, destacar, acao, ocupado) {
  let dono = null, anterior = null, timer = null, movendo = false;
  const guardar = t => ({ id: t.identifier, x: t.pageX, y: t.pageY });
  const soltar = () => {
    if (dono === null) return;
    clearInterval(timer);
    dono = anterior = null;
    destacar(false);
    enviar("soltar");
  };
  const acompanhar = ({ nativeEvent: { touches } }) => {
    if (dono === null) return;
    const primeiro = touches.find(t => t.identifier === dono);
    if (!primeiro) return soltar();
    const dedo = touches.find(t => t.identifier !== dono) || primeiro;
    if (dedo.identifier !== anterior.id) {
      anterior = guardar(dedo);
      movendo = dedo !== primeiro;
      return;
    }
    const dx = dedo.pageX - anterior.x, dy = dedo.pageY - anterior.y;
    if (!movendo && Math.hypot(dx, dy) < 4) return;
    movendo = true;
    if (dx || dy) enviar("mover", dx, dy);
    anterior = guardar(dedo);
  };
  return {
    soltar,
    pressionado: () => dono !== null,
    config: {
      onStartShouldSetPanResponder: () => !ocupado(),
      onPanResponderTerminationRequest: () => false,
      onPanResponderGrant: e => {
        if (dono !== null) return;
        const dedo = e.nativeEvent.changedTouches[0];
        dono = dedo.identifier;
        anterior = guardar(dedo);
        movendo = false;
        destacar(true);
        enviar(acao);
        // Renova o prazo de segurança de 8 s enquanto o dedo está parado.
        timer = setInterval(() => enviar("mover", 0, 0), 3000);
      },
      onPanResponderStart: acompanhar,
      onPanResponderMove: acompanhar,
      onPanResponderEnd: acompanhar,
      onPanResponderRelease: soltar,
      onPanResponderTerminate: soltar,
    },
  };
}

// </controle-geometria>

// ---------- Controle local do PC ----------
const TECLAS_PC = [
  ["Enter", "enter"],
  ["Esc", "esc"],
  ["Tab", "tab"],
  ["↑", "up"],
  ["↓", "down"],
  ["PgUp", "pageup"],
  ["PgDn", "pagedown"],
];

function Chip({ texto, onPress, ativo }) {
  return (
    <TouchableOpacity onPress={onPress} style={[sc.chip, ativo && sc.chipAtivo]}>
      <Text style={sc.chipTexto}>{texto}</Text>
    </TouchableOpacity>
  );
}

function TelaControlePC({ pc, onVoltar }) {
  const { width: larguraJanela, height: alturaJanela } = useWindowDimensions();
  const [ativo, setAtivo] = useState(false);
  const [mensagem, setMensagem] = useState("Verificando autorização no PC...");
  const [resolucao, setResolucao] = useState({ largura: 0, altura: 0 });
  const [texto, setTexto] = useState("");
  const [autorizando, setAutorizando] = useState(false);
  const [erroPedido, setErroPedido] = useState("");
  const [erroImagem, setErroImagem] = useState("");
  const [vp, setVp] = useState(VP_TOTAL);
  const [comSom, setComSom] = useState(false);
  const [somAtivo, setSomAtivo] = useState(true);
  const [rtc, setRtc] = useState(false);
  const [erroRtc, setErroRtc] = useState(false);
  const voltarAoFluxo = useCallback(() => setErroRtc(true), []);
  const [suportaFluxo, setSuportaFluxo] = useState(false);
  const [falhou, setFalhou] = useState(false);
  const [frente, setFrente] = useState(AppState.currentState !== "background");
  const [recorte, setRecorte] = useState(VP_TOTAL);
  const continuo = ativo && suportaFluxo && !falhou && Platform.OS === "android";
  const video = continuo && rtc && !erroRtc;
  const usarImagens = useCallback(() => setFalhou(true), []);
  useEffect(() => {
    const sub = AppState.addEventListener("change", estado => setFrente(estado === "active"));
    return () => sub.remove();
  }, []);
  useEffect(() => {
    if (!ativo) { setFalhou(false); setErroRtc(false); setExpandida(false); }
  }, [ativo]);
  useEffect(() => {
    if (!continuo || video) return;
    const id = setTimeout(() => setRecorte(vp), 160);
    return () => clearTimeout(id);
  }, [vp, continuo, video]);
  const [mais, setMais] = useState(false);
  const [teclado, setTeclado] = useState(false);
  const [giroManual, setGiro] = useState(0);
  const [expandida, setExpandida] = useState(false);
  const paisagem = larguraJanela > alturaJanela;
  const cheia = ativo && (paisagem || expandida);
  const aspectoTela = resolucao.altura ? resolucao.largura / resolucao.altura : 16 / 9;
  const imersiva = ativo && paisagem && expandida;
  const alturaComBarra = Math.max(80, alturaJanela - (StatusBar.currentHeight || 40) - 72
    - (teclado ? 60 : 0) - (mais ? 60 : 0));
  const alturaMaxima = paisagem ? alturaJanela : alturaComBarra;
  const alturaVideo = imersiva ? alturaMaxima : alturaComBarra;
  const aspectoManual = giroManual % 180 ? 1 / aspectoTela : aspectoTela;
  const normal = paisagem
    ? caixaDaTela(larguraJanela, alturaComBarra, aspectoManual)
    : caixaDaTela(larguraJanela - 40, Math.min(alturaJanela * 0.45, 440), aspectoManual);
  const direta = caixaDaTela(larguraJanela, alturaMaxima, aspectoManual);
  const rodada = caixaDaTela(larguraJanela, alturaMaxima, 1 / aspectoManual);
  const girarAoExpandir = !paisagem && rodada.w * rodada.h > direta.w * direta.h;
  const grande = girarAoExpandir ? rodada : direta;
  const caixa = expandida ? grande : normal;
  const giro = (giroManual + (expandida && girarAoExpandir ? 90 : 0)) % 360;
  const girado = giro === 90 || giro === 270;
  const pincaRef = useRef({ total: 1, limite: 1, mudou: false });
  const limite = Math.max(1.12, Math.sqrt(grande.w * grande.h / Math.max(1, normal.w * normal.h)));
  if (pincaRef.current.limite !== limite) {
    pincaRef.current = { limite, total: expandida ? limite / (vp.x1 - vp.x0) : 1, mudou: false };
  }

  const [qualidade, setQualidade] = useState(1);
  const [arrastar, setArrastar] = useState(false);
  const [fps, setFps] = useState(0);
  const [quadros, setQuadros] = useState([null, null, null]);
  const [slotVisivel, setSlotVisivel] = useState(0);

  const vpRef = useRef(VP_TOTAL);
  const giroRef = useRef(0);
  const qualRef = useRef(1);
  const arrastarRef = useRef(false);
  const caixaRef = useRef({ sw: 1, sh: 1 });
  pincaRef.current.aberta = expandida;
  const concluirRef = useRef(null);
  const filaRef = useRef(null);
  const mouseRTC = useRef(null);
  const gestosRef = useRef(null);
  const respRef = useRef(null);
  const padRef = useRef(null);
  const [usandoPad, setUsandoPad] = useState(false);
  const [padAntigo, setPadAntigo] = useState(false);
  const [arrasteDireito, setArrasteDireito] = useState(false);
  const [rolagemAntiga, setRolagemAntiga] = useState(false);
  const tamanhoRef = useRef(null);
  tamanhoRef.current = resolucao;

  giroRef.current = giro;
  qualRef.current = qualidade;
  arrastarRef.current = arrastar;

  const aplicarVp = (novo) => {
    vpRef.current = novo;
    setVp(novo);
  };

  // Estado da autorização e tamanho da tela do PC (a imagem tem o seu próprio ciclo).
  useEffect(() => {
    let montado = true;
    const verificar = async () => {
      const r = await pedir(pc, "/controle/estado", { token: pc.token }, 5000);
      if (!montado) return;
      setComSom(!!r.audio);
      setRtc(!!r.rtc);
      if (r.ok) setPadAntigo(!r.touchpad);
      if (r.ok) setArrasteDireito(r.versao >= 6);
      if (r.ok) setRolagemAntiga(!!r.touchpad && r.versao < 5);
      setSuportaFluxo(!!r.fluxo);
      setAtivo(!!r.ok && !!r.ativo);
      setMensagem(r.mensagem || (r.offline ? "Abra o programa no PC e confira a rede Wi-Fi." : ""));
      if (r.largura && r.altura) {
        setResolucao((antes) =>
          antes.largura === r.largura && antes.altura === r.altura
            ? antes
            : { largura: r.largura, altura: r.altura }
        );
      }
    };
    verificar();
    const id = setInterval(verificar, 3000);
    return () => {
      montado = false;
      clearInterval(id);
    };
  }, [pc]);

  // Um quadro visível e até dois carregando. O mais recente sempre vence.
  useEffect(() => {
    setQuadros([null, null, null]);
    setSlotVisivel(0);
    setErroImagem("");
    setFps(0);
    if (!ativo || continuo) return;
    const pendentes = new Map();
    const tempos = [];
    let visivel = 0;
    let ultimoExibido = 0;
    let proximo = 0;
    let timer;
    let pausado = AppState.currentState === "background";

    function pedirQuadro() {
      clearTimeout(timer);
      if (pausado || pendentes.size >= 2) return;
      const agora = Date.now();
      if (agora < proximo) {
        timer = setTimeout(pedirQuadro, proximo - agora);
        return;
      }
      const slot = [0, 1, 2].find((i) => i !== visivel && !pendentes.has(i));
      const perfil = QUALIDADES_TELA[qualRef.current];
      const vpAgora = vpRef.current;
      const url = urlDoQuadro(pc, vpAgora, perfil, agora);
      pendentes.set(slot, { url, inicio: agora });
      setQuadros((atuais) => {
        const novos = [...atuais];
        novos[slot] = { url, vp: vpAgora };
        return novos;
      });
      proximo = agora + perfil.intervalo;
      if (pendentes.size < 2) timer = setTimeout(pedirQuadro, perfil.intervalo);
    }

    concluirRef.current = (slot, url, sucesso) => {
      const pedido = pendentes.get(slot);
      if (!pedido || pedido.url !== url) return;
      pendentes.delete(slot);
      if (pedido.inicio > ultimoExibido) {
        if (sucesso) {
          ultimoExibido = pedido.inicio;
          visivel = slot;
          setSlotVisivel(slot);
          tempos.push(Date.now());
          setErroImagem("");
        } else if (!pendentes.size) {
          setErroImagem("Não consegui atualizar a tela do PC. Tentando de novo...");
          proximo = Date.now() + 1200;
        }
      }
      pedirQuadro();
    };

    const vigia = setInterval(() => {
      const agora = Date.now();
      for (const [slot, pedido] of pendentes) {
        if (agora - pedido.inicio > 10000) pendentes.delete(slot);
      }
      pedirQuadro();
      while (tempos.length && agora - tempos[0] > 3000) tempos.shift();
      const duracao = tempos[tempos.length - 1] - tempos[0];
      setFps(duracao > 0 ? Math.round(((tempos.length - 1) * 1000) / duracao) : 0);
    }, 1000);
    const assinatura = AppState.addEventListener("change", (estado) => {
      pausado = estado !== "active";
      if (pausado) pendentes.clear();
      pedirQuadro();
    });
    pedirQuadro();
    return () => {
      clearInterval(vigia);
      clearTimeout(timer);
      concluirRef.current = null;
      assinatura.remove();
    };
  }, [ativo, pc, continuo]);

  // Mouse: comandos em fila, na ordem; vários "mover" seguidos viram só o último.
  if (!filaRef.current) {
    filaRef.current = criarFilaMouse(async (item) => {
      if (mouseRTC.current?.(item)) return;
      const caminho = item.acao === "rolar" ? "/controle/rolagem" : "/controle/mouse";
      const r = await pedir(pc, caminho, { token: pc.token, ...item }, 5000);
      if (!r.ok && r.mensagem) setMensagem(r.mensagem);
    });
  }

  const relativo = (acao, dx = 0, dy = 0) => {
    const [x, y] = vetorDoGiro(dx, dy, giroRef.current);
    const { largura, altura } = tamanhoRef.current;
    const escala = Math.max(1.5, Math.max(largura || 0, altura || 0) / 380);
    filaRef.current.adicionar({ acao, relativo: true, dx: x * escala, dy: y * escala });
  };

  const [segurando, setSegurando] = useState(null);
  const botoesRef = useRef(null);
  const pressionado = () => Object.values(botoesRef.current).some(b => b.pressionado());
  if (!botoesRef.current) {
    const criar = (nome, acao) => {
      const controle = criarBotaoMouse(relativo, ativo => setSegurando(ativo ? nome : null), acao, pressionado);
      return { ...controle, ...PanResponder.create(controle.config) };
    };
    botoesRef.current = {
      esquerdo: criar("esquerdo", "baixar"),
      direito: criar("direito", "baixar_direito"),
    };
  }

  // A margem e a área cinza usam deslocamentos a partir da posição real do cursor.
  if (!padRef.current) {
    let anterior;
    const ponto = e => ({ x: e.nativeEvent.pageX, y: e.nativeEvent.pageY });
    const pad = criarGestos({
      limite: 4,
      aoClique: () => relativo("clique"),
      aoDireito: () => relativo("direito"),
      aoBaixar: p => { anterior = p; relativo("baixar"); },
      aoMover: p => {
        relativo("mover", p.x - anterior.x, p.y - anterior.y);
        anterior = p;
      },
      aoSoltar: () => relativo("soltar"),
      aoDeslizar: (dx, dy) => relativo("mover", dx, dy),
      arrastarSempre: () => arrastarRef.current,
      agendar: setTimeout, cancelar: clearTimeout, vibrar: () => Vibration.vibrate(25),
    });
    let yRolagem = null;
    const distanciaPorPasso = 18;
    const rolarComDedos = ({ nativeEvent: { touches } }) => {
      if (touches.length < 2) return;
      const y = (touches[0].pageY + touches[1].pageY) / 2;
      if (yRolagem === null) {
        pad.cancelar();
        yRolagem = y;
        return;
      }
      const passos = Math.trunc((y - yRolagem) / distanciaPorPasso);
      if (passos) {
        yRolagem += passos * distanciaPorPasso;
        filaRef.current.adicionar({ acao: "rolar", linhas: Math.max(-8, Math.min(8, passos)) });
      }
    };
    padRef.current = { pad, ...PanResponder.create({
      onStartShouldSetPanResponder: () => !pressionado(),
      onPanResponderGrant: e => { yRolagem = null; setUsandoPad(true); pad.inicio([ponto(e)]); },
      onPanResponderStart: rolarComDedos,
      onPanResponderMove: e => {
        if (e.nativeEvent.touches.length > 1) rolarComDedos(e);
        else if (yRolagem === null) pad.mover([ponto(e)]);
      },
      onPanResponderTerminationRequest: () => false,
      onPanResponderRelease: () => { setUsandoPad(false); pad.fim(); },
      onPanResponderTerminate: () => { setUsandoPad(false); pad.cancelar(); },
    }) };
  }

  if (!gestosRef.current) {
    const naTela = (p) => {
      const { sw, sh } = caixaRef.current;
      return pontoDaSuperficie(p.x, p.y, sw, sh, giroRef.current, vpRef.current);
    };
    const mouse = (acao, p) => {
      const t = naTela(p);
      filaRef.current.adicionar({ acao, x: t.x, y: t.y });
    };
    gestosRef.current = criarGestos({
      aoClique: (p) => mouse("clique", p),
      aoDireito: (p) => mouse("direito", p),
      aoBaixar: (p) => mouse("baixar", p),
      aoMover: (p) => mouse("mover", p),
      aoSoltar: (p) => mouse("soltar", p),
      aoDeslizar: (dx, dy) => relativo("mover", dx, dy),
      aoPan: (dx, dy) => {
        if (pincaRef.current.mudou) return;
        const { sw, sh } = caixaRef.current;
        aplicarVp(moverVp(vpRef.current, dx / sw, dy / sh, giroRef.current));
      },
      aoZoom: (fator, fx, fy) => {
        const estado = pincaRef.current;
        const { total, zoom } = escalaDaPinca(estado.total, fator, estado.limite);
        const abrir = total >= 1.08;
        estado.mudou = abrir !== estado.aberta;
        estado.aberta = abrir;
        estado.total = total;
        setExpandida(abrir);
        const atual = vpRef.current;
        if (zoom === 1) {
          if (!vpEhTotal(atual)) aplicarVp(VP_TOTAL);
          return;
        }
        const f = naTela({ x: fx, y: fy });
        aplicarVp(zoomVp(atual, zoom * (atual.x1 - atual.x0), f.x, f.y));
      },
      arrastarSempre: () => arrastarRef.current,
      agendar: (fn, ms) => setTimeout(fn, ms),
      cancelar: (id) => clearTimeout(id),
      vibrar: () => {
        try {
          Vibration.vibrate(25);
        } catch (e) {
          // sem vibração, sem problema
        }
      },
    });
  }

  if (!respRef.current) {
    const toques = (e) =>
      (e.nativeEvent.touches || []).map((t) => ({ x: t.locationX, y: t.locationY }));
    respRef.current = PanResponder.create({
      onStartShouldSetPanResponder: () => !pressionado(),
      onMoveShouldSetPanResponder: () => !pressionado(),
      onPanResponderTerminationRequest: () => false,
      onPanResponderGrant: (e) => gestosRef.current.inicio(toques(e)),
      onPanResponderMove: (e) => gestosRef.current.mover(toques(e)),
      onPanResponderRelease: () => gestosRef.current.fim(),
      onPanResponderTerminate: () => gestosRef.current.cancelar(),
    });
  }

  // Ao sair da tela, nunca deixa o botão do mouse apertado no PC.
  useEffect(() => () => {
    gestosRef.current.cancelar();
    padRef.current.pad.cancelar();
    Object.values(botoesRef.current).forEach(b => b.soltar());
  }, [ativo, frente]);

  const autorizar = async () => {
    if (autorizando) return;
    setErroPedido("");
    setAutorizando(true);
    const r = await pedir(pc, "/controle/autorizar", { token: pc.token }, 52000);
    setAutorizando(false);
    if (r.ok) setAtivo(true);
    else setErroPedido(r.mensagem || "Não consegui solicitar a transmissão.");
  };

  const enviarControle = async (caminho, dados) => {
    const r = await pedir(pc, caminho, { token: pc.token, ...dados }, 5000);
    if (!r.ok) setMensagem(r.mensagem || "Não consegui enviar o comando ao PC.");
    else if (r.mensagem) setMensagem(r.mensagem);
  };
  const enviarTexto = async () => {
    if (!texto.trim()) return;
    await enviarControle("/controle/texto", { texto });
    setTexto("");
  };
  const tecla = (nome) => enviarControle("/controle/tecla", { tecla: nome });

  const restaurarTela = () => {
    pincaRef.current.total = 1;
    setExpandida(false);
    aplicarVp(VP_TOTAL);
  };
  const larguraQuadro = girado ? caixa.h : caixa.w;
  const alturaQuadro = girado ? caixa.w : caixa.h;
  caixaRef.current = { sw: caixa.w, sh: caixa.h };

  const estiloQuadro = (q, slot) => {
    const t = transformacaoDoQuadro(q.vp, vp, larguraQuadro, alturaQuadro);
    return {
      position: "absolute",
      left: 0,
      top: 0,
      width: larguraQuadro,
      height: alturaQuadro,
      opacity: slotVisivel === slot ? 1 : 0,
      transformOrigin: [0, 0, 0],
      transform: [
        { translateX: t.tx },
        { translateY: t.ty },
        { scaleX: t.sx },
        { scaleY: t.sy },
      ],
    };
  };

  const superficie = (
    <View
      {...respRef.current.panHandlers}
      style={{
        width: caixa.w,
        height: caixa.h,
        backgroundColor: "#000",
        overflow: "hidden",
        borderRadius: cheia ? 0 : 6,
      }}
    >
      <View
        pointerEvents="none"
        style={{
          position: "absolute",
          left: (caixa.w - larguraQuadro) / 2,
          top: (caixa.h - alturaQuadro) / 2,
          width: larguraQuadro,
          height: alturaQuadro,
          transform: [{ rotate: `${giro}deg` }],
        }}
      >
        {video && frente && (
          <View style={estiloQuadro({ vp: VP_TOTAL }, slotVisivel)}>
            <TelaVideo key={String(comSom)} comSom={comSom} somAtivo={somAtivo} setSomAtivo={setSomAtivo} mouseRTC={mouseRTC} pc={pc} pedir={pedir} qualidade={qualidade}
              falha={voltarAoFluxo} fps={setFps} />
          </View>
        )}
        {continuo && !video && frente && (
          <View style={estiloQuadro({ vp: recorte }, slotVisivel)}>
            <TelaContinua
              origem={`http://${pc.host}:${pc.porta || PORTA_PADRAO}/`}
              url={urlDoQuadro(pc, recorte, QUALIDADES_TELA[qualidade], 0) + "&fluxo=1"}
              falha={usarImagens}
              fps={setFps}
            />
          </View>
        )}
        {!continuo && quadros.map((q, slot) =>
          q ? (
            <Image
              key={q.url}
              source={{ uri: q.url }}
              resizeMode="stretch"
              fadeDuration={0}
              onLoad={() => concluirRef.current?.(slot, q.url, true)}
              onError={() => concluirRef.current?.(slot, q.url, false)}
              style={estiloQuadro(q, slot)}
            />
          ) : null
        )}
      </View>
      {!continuo && !quadros.some(Boolean) ? (
        <ActivityIndicator color={cor.primaria} style={{ flex: 1 }} />
      ) : null}
    </View>
  );

  const botoesMouse = ["esquerdo", "direito"].map(nome => {
    const ativo = segurando === nome;
    const titulo = nome === "direito" ? "Direito" : "Esquerdo";
    const props = {
      accessibilityRole: "button",
      accessibilityLabel: "Botão " + nome + " do mouse",
      style: [sc.chip, !cheia && sc.botaoMouse, ativo && sc.chipAtivo],
    };
    if (nome === "direito" && !arrasteDireito) {
      return <TouchableOpacity key={nome} {...props} onPress={() => relativo("direito")}>
        <Text style={sc.chipTexto}>{titulo}</Text>
      </TouchableOpacity>;
    }
    return (
      <View key={nome} {...props} {...botoesRef.current[nome].panHandlers} accessible
        accessibilityState={{ selected: ativo }}
        onAccessibilityTap={() => relativo(nome === "direito" ? "direito" : "clique")}>
        <Text style={sc.chipTexto}>{titulo}</Text>
      </View>
    );
  });
  const barra = (
    <ScrollView
      horizontal
      scrollEnabled={!segurando}
      showsHorizontalScrollIndicator={false}
      style={{ flexGrow: 0 }}
      contentContainerStyle={sc.barra}
    >
      {cheia && <Chip texto="‹ Voltar" onPress={onVoltar} />}
      {(expandida || !vpEhTotal(vp)) && <Chip texto="1×" onPress={restaurarTela} />}
      {cheia && botoesMouse}
      {cheia && <Chip texto="Teclado" onPress={() => setTeclado(v => !v)} ativo={teclado} />}
      <Chip texto={mais ? "Fechar" : "Mais"} onPress={() => setMais(v => !v)} ativo={mais} />
      <Text style={sc.fps}>{fps ? `${fps} q/s · ${video ? "H.264" : "JPEG"}` : "..."}</Text>
    </ScrollView>
  );

  const campoTextoPC = (
      <View style={{ flexDirection: "row", gap: 8, marginTop: 8, paddingHorizontal: cheia ? 12 : 0 }}>
        <TextInput
          value={texto}
          onChangeText={setTexto}
          onSubmitEditing={enviarTexto}
          returnKeyType="send"
          placeholder="Digite no PC"
          placeholderTextColor={cor.mudo}
          style={sc.entrada}
        />
        <TouchableOpacity accessibilityRole="button" accessibilityLabel="Backspace no PC"
          style={sc.chip} onPress={() => tecla("backspace")}>
          <Text style={[sc.chipTexto, { fontSize: 22 }]}>⌫</Text>
        </TouchableOpacity>
        <Botao texto="Enviar" onPress={enviarTexto} />
      </View>
  );

  const opcoes = (
    <View style={{ flexDirection: "row", flexWrap: cheia ? "nowrap" : "wrap", gap: 8 }}>
      {video && comSom && <Chip texto={somAtivo ? "Silenciar" : "Ativar som"}
        onPress={() => setSomAtivo(v => !v)} />}
      <Chip texto={`Qualidade: ${QUALIDADES_TELA[qualidade].nome}`}
        onPress={() => setQualidade(q => (q + 1) % QUALIDADES_TELA.length)} />
      <Chip texto="Girar" onPress={() => { restaurarTela(); setGiro(g => (g + 90) % 360); }} ativo={giro !== 0} />
      <Chip texto="Arrastar" onPress={() => setArrastar(v => !v)} ativo={arrastar} />
      {TECLAS_PC.map(([rotulo, nome]) => (
        <Chip key={nome} texto={rotulo} onPress={() => tecla(nome)} />
      ))}
    </View>
  );

  return (
    <KeyboardAvoidingView style={[s.tela, cheia && sc.telaCheia,
      imersiva && { marginTop: -((StatusBar.currentHeight || 40) + 8), paddingBottom: 0 }]} behavior="padding">
      {imersiva && <StatusBar hidden />}
      {!cheia && (
        <>
          <TouchableOpacity onPress={onVoltar}>
            <Text style={s.link}>‹ Voltar</Text>
          </TouchableOpacity>
          <Text style={s.titulo}>🖥  Controle do PC</Text>
        </>
      )}

      {!ativo ? (
        <ScrollView contentContainerStyle={{ paddingBottom: 36 }}>
          <Text style={[s.mudo, { marginTop: 6, lineHeight: 20 }]}>
            Na mesma rede Wi-Fi, peça para ver a tela, ouvir o som e controlar o PC. O acesso
            continua até você encerrar a transmissão no PC ou sair do programa.
          </Text>
          <View style={[s.cartao, { marginTop: 14 }]}>
            <Text style={[s.mudo, { lineHeight: 20 }]}>
              {autorizando ? "Aguardando confirmação no PC por até 45 segundos..." : mensagem}
            </Text>
            <View style={{ marginTop: 12, gap: 8 }}>
              <Botao
                texto="Solicitar transmissão"
                estilo="primario"
                onPress={autorizar}
                carregando={autorizando}
                desativado={autorizando}
              />
              {!!erroPedido && <Text style={s.erro}>{erroPedido}</Text>}
            </View>
          </View>
        </ScrollView>
      ) : (
        <>
          <View {...padRef.current.panHandlers}
            style={{ alignItems: "center", justifyContent: "center", marginTop: cheia ? 0 : 8,
              height: cheia ? alturaVideo : caixa.h }}>
            {superficie}
          </View>
          {!imersiva && (!cheia || teclado) && campoTextoPC}
          {imersiva ? (
            <TouchableOpacity onPress={restaurarTela} accessibilityRole="button"
              accessibilityLabel="Restaurar tamanho e controles" style={sc.restaurar}>
              <Text style={sc.chipTexto}>1×</Text>
            </TouchableOpacity>
          ) : barra}
          {padAntigo && <Text style={s.erro}>PC sem suporte ao touchpad. Na bandeja do Windows, escolha Sair e abra o programa atualizado.</Text>}
          {!!erroImagem && <Text style={[s.mudo, sc.avisoImagem]}>{erroImagem}</Text>}
          {cheia ? (
            !imersiva && mais ? <ScrollView horizontal keyboardShouldPersistTaps="handled" style={{ flexGrow: 0 }} contentContainerStyle={sc.barra}>{opcoes}</ScrollView> : null
          ) : (
            <ScrollView scrollEnabled={!usandoPad && !segurando} keyboardShouldPersistTaps="handled" contentContainerStyle={{ paddingBottom: 36 }}>
              {mais && opcoes}
              <View {...padRef.current.panHandlers}
                style={[sc.touchpad, { height: Math.max(240, Math.min(360, alturaJanela * 0.34)) }]}
                accessibilityLabel="Touchpad do PC">
                <Text pointerEvents="none" style={{ color: "#f8fafc", fontWeight: "bold" }}>Touchpad</Text>
                <Text pointerEvents="none" style={{ color: "#e2e8f0", textAlign: "center" }}>
                  {rolagemAntiga
                    ? "Para atualizar a rolagem, escolha Sair na bandeja do Windows e abra novamente o programa do PC."
                    : "Deslize um dedo para mover a seta. Toque para clicar. Arraste dois dedos para rolar a página."}
                </Text>
              </View>
              <View style={sc.botoesMouse}>{botoesMouse}</View>
              <Text style={[s.mudo, { lineHeight: 19, marginBottom: 10 }]}>
                {arrasteDireito ? "Segure Esquerdo ou Direito e deslize no touchpad com outro dedo para arrastar." :
                  "Para arrastar com o botão direito, escolha Sair na bandeja do Windows e abra o programa do PC novamente."} Na imagem,
                toque para clicar no ponto ou use dois dedos para mover e ampliar.
              </Text>
              <Text style={[s.mudo, { marginTop: 12, lineHeight: 20 }]}>{mensagem}</Text>
            </ScrollView>
          )}
        </>
      )}
    </KeyboardAvoidingView>
  );
}

// ---------- App ----------
export default function App() {
  const [computadores, setComputadores] = useState([]);
  const [computadoresEncontrados, setComputadoresEncontrados] = useState([]);
  const [buscandoComputadores, setBuscandoComputadores] = useState(false);
  const [computadorAdicionando, setComputadorAdicionando] = useState(null);
  const [erroBusca, setErroBusca] = useState("");
  const [carregado, setCarregado] = useState(false);
  const [tela, setTela] = useState("lista");
  const [telaAnterior, setTelaAnterior] = useState("lista");
  const [selecionado, setSelecionado] = useState(null);
  const computadoresRef = useRef(computadores);
  computadoresRef.current = computadores;
  const buscaEmAndamento = useRef(false);
  const appAtivo = useRef(true);

  useEffect(() => {
    AsyncStorage.getItem(CHAVE)
      .then((v) => v && setComputadores(JSON.parse(v)))
      .catch(() => {})
      .finally(() => setCarregado(true));
  }, []);

  const buscarComputadores = useCallback(async () => {
    if (buscaEmAndamento.current) return;
    buscaEmAndamento.current = true;
    setBuscandoComputadores(true);
    setErroBusca("");
    try {
      const encontrados = await descobrirComputadoresNaRede();
      const salvos = computadoresRef.current;
      setComputadoresEncontrados(
        encontrados.filter((encontrado) =>
          !salvos.some((pc) => pc.host === encontrado.host)
        )
      );
    } catch (e) {
      setComputadoresEncontrados([]);
      setErroBusca(e.message || "Não foi possível procurar computadores na rede.");
    } finally {
      buscaEmAndamento.current = false;
      setBuscandoComputadores(false);
    }
  }, []);

  useEffect(() => {
    if (!carregado || tela !== "lista") return undefined;
    let ativo = true;
    const buscar = () => {
      if (ativo && appAtivo.current) buscarComputadores();
    };
    buscar();
    const intervalo = setInterval(buscar, 30000);
    const assinatura = AppState.addEventListener("change", (estado) => {
      appAtivo.current = estado === "active";
      if (appAtivo.current) buscar();
    });
    return () => {
      ativo = false;
      clearInterval(intervalo);
      assinatura.remove();
    };
  }, [carregado, tela, buscarComputadores]);

  const gravar = async (lista) => {
    await AsyncStorage.setItem(CHAVE, JSON.stringify(lista));
    setComputadores(lista);
  };

  const salvarNovo = async (pc) => {
    await gravar([
      ...computadoresRef.current.filter((c) => c.id !== pc.id && c.host !== pc.host),
      pc,
    ]);
    setSelecionado(null);
    setTela("lista");
  };

  const adicionarComputadorEncontrado = (encontrado) => {
    Alert.alert(
      "Adicionar computador?",
      `Confirma que deseja conectar este celular a ${encontrado.nome} (${encontrado.host})?`,
      [
        { text: "Cancelar", style: "cancel" },
        {
          text: "Confirmar",
          onPress: async () => {
            setComputadorAdicionando(encontrado.host);
            try {
              const nome = nomeDoCelular();
              const resposta = await pedir(
                encontrado,
                "/registrar-detectado",
                { nome, modelo: nome },
                15000
              );
              if (!resposta.ok) {
                Alert.alert(
                  "Não foi possível adicionar",
                  resposta.mensagem || "Verifique se o programa do PC continua aberto."
                );
                return;
              }
              const pc = {
                ...encontrado,
                nome: resposta.pc_nome || encontrado.nome,
                token: resposta.token,
              };
              await salvarNovo(pc);
              setComputadoresEncontrados((lista) =>
                lista.filter((item) => item.host !== encontrado.host)
              );
            } catch (e) {
              Alert.alert("Não foi possível adicionar", e.message || "Tente novamente.");
            } finally {
              setComputadorAdicionando(null);
            }
          },
        },
      ]
    );
  };

  const esquecer = async () => {
    try {
      await gravar(computadores.filter((c) => c.id !== selecionado));
      setSelecionado(null);
      setTela("lista");
    } catch (e) {
      Alert.alert("Não foi possível esquecer o computador", e.message || "Tente novamente.");
    }
  };

  const atual = computadores.find((c) => c.id === selecionado);
  const abrirPassoAPasso = () => {
    setTelaAnterior(tela);
    setTela("ajuda");
  };

  return (
    <View style={s.raiz}>
      <StatusBar barStyle="light-content" backgroundColor={cor.fundo} />
      {!carregado ? (
        <ActivityIndicator color={cor.primaria} style={{ marginTop: 80 }} />
      ) : tela === "novo" ? (
        <TelaNovo onVoltar={() => setTela("lista")} onSalvar={salvarNovo} />
      ) : tela === "ajuda" ? (
        <TelaPassoAPasso onVoltar={() => setTela(telaAnterior)} />
      ) : tela === "detalhe" && atual ? (
        <TelaDetalhe
          pc={atual}
          onVoltar={() => setTela("lista")}
          onEsquecer={esquecer}
          onMensagens={() => setTela("mensagens")}
          onControle={() => setTela("controle")}
        />
      ) : tela === "mensagens" && atual ? (
        <TelaMensagens pc={atual} onVoltar={() => setTela("detalhe")} />
      ) : tela === "controle" && atual ? (
        <TelaControlePC pc={atual} onVoltar={() => setTela("detalhe")} />
      ) : (
        <TelaLista
          computadores={computadores}
          computadoresEncontrados={computadoresEncontrados}
          buscandoComputadores={buscandoComputadores}
          computadorAdicionando={computadorAdicionando}
          erroBusca={erroBusca}
          onBuscarComputadores={buscarComputadores}
          onAdicionarComputador={adicionarComputadorEncontrado}
          onAbrir={(id) => {
            setSelecionado(id);
            setTela("detalhe");
          }}
        />
      )}
      {carregado && tela !== "novo" && tela !== "ajuda" && tela !== "mensagens" && tela !== "controle" && (
        <View style={s.rodape}>
          <Botao
            texto="+  Adicionar computador"
            estilo="primario"
            onPress={() => setTela("novo")}
          />
          <View style={{ height: 8 }} />
          <Botao
            texto="Passo a passo"
            estilo="fantasma"
            onPress={abrirPassoAPasso}
          />
        </View>
      )}
    </View>
  );
}

const s = StyleSheet.create({
  raiz: { flex: 1, backgroundColor: cor.fundo, paddingTop: (StatusBar.currentHeight || 40) + 8 },
  rodape: { paddingHorizontal: 20, paddingTop: 10, paddingBottom: 20 },
  tela: { flex: 1, paddingHorizontal: 20, paddingBottom: 20 },
  titulo: { color: cor.texto, fontSize: 24, fontWeight: "700", marginTop: 8 },
  sub: { color: cor.mudo, fontSize: 14, marginTop: 4 },
  mudo: { color: cor.mudo, fontSize: 14 },
  link: { color: cor.primaria, fontSize: 15, paddingVertical: 6 },
  cartao: {
    backgroundColor: cor.cartao,
    borderColor: cor.borda,
    borderWidth: 1,
    borderRadius: 12,
    padding: 16,
  },
  cartaoTitulo: { color: cor.texto, fontSize: 16, fontWeight: "600", marginBottom: 6 },
  botao: {
    minHeight: 50,
    borderRadius: 12,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 16,
  },
  botaoTexto: { color: cor.texto, fontSize: 16, fontWeight: "600" },
  campo: {
    backgroundColor: cor.cartao,
    borderColor: cor.borda,
    borderWidth: 1,
    borderRadius: 10,
    color: cor.texto,
    fontSize: 16,
    paddingHorizontal: 14,
    paddingVertical: 12,
  },
  abas: {
    flexDirection: "row",
    backgroundColor: cor.cartao,
    borderRadius: 10,
    padding: 4,
    marginTop: 16,
  },
  aba: { flex: 1, paddingVertical: 10, borderRadius: 8, alignItems: "center" },
  abaAtiva: { backgroundColor: cor.primaria },
  abaTexto: { color: cor.mudo, fontWeight: "600" },
  camera: {
    height: 340,
    borderRadius: 14,
    overflow: "hidden",
    marginTop: 16,
    borderColor: cor.borda,
    borderWidth: 1,
  },
  cameraCarregando: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: "rgba(0,0,0,0.6)",
    alignItems: "center",
    justifyContent: "center",
  },
  erro: { color: cor.perigo, marginTop: 14, fontSize: 14 },
  mensagem: { fontSize: 15, lineHeight: 21 },
  linhaStatus: { flexDirection: "row", alignItems: "center", marginTop: 8 },
  ponto: { width: 10, height: 10, borderRadius: 5, marginRight: 8 },
});

const sm = StyleSheet.create({
  tela: { flex: 1, paddingHorizontal: 20 },
  topo: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  lista: { flex: 1, marginTop: 8 },
  vazio: { textAlign: "center", marginTop: 40, lineHeight: 21, paddingHorizontal: 16 },
  aviso: { marginTop: 6, marginBottom: 2, fontSize: 13 },
  balao: { maxWidth: "86%", borderRadius: 14, padding: 10, marginBottom: 8 },
  balaoMeu: { alignSelf: "flex-end", backgroundColor: "#2f5fb3" },
  balaoDele: {
    alignSelf: "flex-start",
    backgroundColor: cor.cartao,
    borderColor: cor.borda,
    borderWidth: 1,
  },
  balaoCab: { color: "rgba(255,255,255,0.6)", fontSize: 11, marginBottom: 4 },
  balaoTexto: { color: cor.texto, fontSize: 16, lineHeight: 22 },
  linkTexto: { color: "#9cc2ff", textDecorationLine: "underline" },
  imagem: { width: 220, height: 220, borderRadius: 10, backgroundColor: cor.fundo },
  videoPreview: {
    width: 220,
    height: 124,
    borderRadius: 10,
    overflow: "hidden",
    backgroundColor: cor.fundo,
    alignItems: "center",
    justifyContent: "center",
  },
  videoImagem: { width: "100%", height: "100%" },
  videoPlay: {
    position: "absolute",
    width: 50,
    height: 50,
    borderRadius: 25,
    backgroundColor: "rgba(0,0,0,0.65)",
    alignItems: "center",
    justifyContent: "center",
  },
  videoPlayTexto: { color: "#fff", fontSize: 22, marginLeft: 3 },
  videoNome: { color: cor.texto, fontSize: 12, marginTop: 4, maxWidth: 220 },
  arquivo: {
    backgroundColor: "rgba(0,0,0,0.25)",
    borderRadius: 10,
    paddingVertical: 8,
    paddingHorizontal: 10,
  },
  arquivoNome: { color: cor.texto, fontSize: 15, fontWeight: "600" },
  arquivoSub: { color: "rgba(255,255,255,0.6)", fontSize: 12, marginTop: 2 },
  composer: { flexDirection: "row", alignItems: "flex-end", paddingTop: 8, paddingBottom: 16, gap: 8 },
  anexo: {
    width: 44,
    height: 46,
    borderRadius: 12,
    backgroundColor: cor.botao,
    alignItems: "center",
    justifyContent: "center",
  },
  anexoTexto: { fontSize: 20 },
  entrada: { flex: 1, maxHeight: 120, minHeight: 46 },
  enviar: {
    width: 46,
    height: 46,
    borderRadius: 12,
    backgroundColor: cor.primaria,
    alignItems: "center",
    justifyContent: "center",
  },
  enviarTexto: { color: "#fff", fontSize: 18 },
});

const sc = StyleSheet.create({
  botoesMouse: { flexDirection: "row", gap: 8, marginBottom: 12 },
  botaoMouse: { flex: 1, alignItems: "center", minHeight: 52 },
  touchpad: { backgroundColor: "#414956", borderRadius: 14, marginTop: 14, padding: 14,
    alignItems: "center", justifyContent: "center", gap: 8, marginBottom: 12 },
  restaurar: { position: "absolute", right: 12, top: 8, width: 44, height: 44,
    borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: "#111827aa" },
  telaCheia: { paddingHorizontal: 0, paddingBottom: 8 },
  barra: { gap: 8, paddingHorizontal: 12, paddingVertical: 8, alignItems: "center" },
  chip: {
    minHeight: 44,
    paddingHorizontal: 14,
    justifyContent: "center",
    backgroundColor: cor.botao,
    borderRadius: 10,
  },
  chipAtivo: { backgroundColor: cor.primaria },
  chipTexto: { color: cor.texto, fontSize: 15, fontWeight: "600" },
  fps: { color: cor.mudo, fontSize: 13, minWidth: 52, textAlign: "center" },
  avisoImagem: { marginHorizontal: 12, marginBottom: 4 },
  entrada: {
    flex: 1,
    minHeight: 48,
    color: cor.texto,
    backgroundColor: cor.cartao,
    borderColor: cor.borda,
    borderWidth: 1,
    borderRadius: 10,
    paddingHorizontal: 12,
  },
  tecla: {
    minWidth: 62,
    paddingVertical: 10,
    paddingHorizontal: 12,
    alignItems: "center",
    backgroundColor: cor.botao,
    borderRadius: 8,
  },
});
