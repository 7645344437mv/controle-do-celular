# Controle do Celular: conectar sem cabo

Duas partes que conversam pelo Wi-Fi:

- **Programa do PC** (`comtrole_do_dispositivo.py`): mostra o QR code/código, guarda os celulares e abre o scrcpy.
- **App do celular** (`app-celular2/App.js`, roda no Expo Go): registra o celular no PC, guarda os computadores e pede a conexão.

## 1. No PC (uma vez)

Dê dois cliques em `Iniciar Programa PC.bat` para abrir o programa. Ele instala automaticamente as bibliotecas necessárias na primeira execução. Na primeira vez o Windows pergunta sobre o firewall: marque **Redes privadas** e permita. Isso libera a porta 8765, que o app usa.

Para gerar uma versão `.exe`, dê dois cliques em `Gerar EXE PC.bat`. A primeira compilação precisa de internet; o arquivo será criado em `EXE - Computador/Controle do Dispositivo.exe`, com o ícone do app e o scrcpy incluídos. Ao abrir o EXE, o aplicativo cria ou atualiza o atalho **Controle do Dispositivo** na Área de Trabalho. Copie o `.exe` para uma pasta gravável: configurações, celulares salvos e arquivos enviados/recebidos ficam nessa mesma pasta. Não distribua arquivos de configuração pessoais junto com o executável.

A lógica de controle remoto do PC está separada em `controle_remoto_pc.py`; você pode atualizar esse módulo sem editar o programa principal. Clique em **Sair** e abra o programa de novo para carregar a versão nova. A tela e os botões do celular continuam em `app-celular2/App.js`; mudanças nessa parte exigem gerar e instalar outro APK.

## 2. No celular (uma vez)

O projeto Expo já está preparado na pasta `app-celular2`. Não crie outro projeto nem copie um `App.js` antigo para lá. Para instalar ou restaurar as dependências, abra um terminal nessa pasta e rode:

```
npm install
```

Após a instalação inicial, dê dois cliques em `Iniciar Expo.bat` nesta pasta. Escaneie o QR code que aparece no terminal com o Expo Go e mantenha a janela aberta enquanto usa o app. No PowerShell, se os comandos `npx` forem bloqueados, use `npx.cmd`.

## 3. Registrar o celular

1. Deixe o PC e o celular na mesma rede Wi-Fi e abra o programa do PC. Na tela inicial do app, toque em **Procurar computadores na rede** e confirme para adicionar o PC encontrado.
2. Se o PC não aparecer, use o cadastro por QR: no PC, toque em **Registrar com QR Code**; no app, toque em **Adicionar computador** e escaneie. Sem câmera, use a aba **Código** e digite o IP do PC e o código de 6 dígitos.
3. Após confirmar o cadastro, o celular aparece em **Celulares salvos** no PC, e o computador fica salvo no app.
4. No app, toque em **Passo a passo** para abrir as instruções de cadastro e conexão.

Na aba **Controles** do programa do PC, use **Mensagens** para abrir a conversa com o celular selecionado e enviar textos, imagens, vídeos ou arquivos. Vídeos mostram o primeiro quadro com um botão de play. No celular, tocar em uma imagem ou vídeo baixa a mídia e a abre no app padrão do Android; use o botão 🎬 para enviar um vídeo ao PC.

Com o programa aberto e o celular conectado, os atalhos globais funcionam mesmo com a janela do scrcpy na frente. Use **Ctrl+Alt+1/2** para volume +/−, **3/4** para brilho +/−, **5** voltar, **6** início, **7** recentes e **8** bloquear. Os mesmos atalhos funcionam na fileira numérica principal e no **NumPad** (com Num Lock ligado). Ctrl+V continua disponível para colar.

Para controlar o PC pelo celular, abra o computador salvo no app e toque em **Controlar este PC**. Toque em **Solicitar transmissão**. No PC, confira o nome e o IP e clique em **Aceitar** ou **Recusar** em até 45 segundos. Aceitar libera a tela, o áudio de saída, o mouse e o teclado até você escolher **Controles → Encerrar transmissão e controle** ou **Sair** na bandeja. O recurso exige o celular registrado, o mesmo IP usado no cadastro e a mesma rede local. Não encaminhe a porta 8765 para a internet.

Fechar a janela do PC pelo **X** agora a oculta na bandeja do sistema e mantém a conexão do app ativa. Clique no ícone do Controle do Celular para reabrir; use o menu do ícone e escolha **Sair** para encerrar o programa. Depois de alterar o app, gere e instale um APK novo para receber os recursos no celular.

As janelas pretas de console do ADB e do scrcpy ficam ocultas; a janela espelhada do celular continua aparecendo normalmente.

Redimensione a janela para alternar entre uma e duas colunas. Use **Sair** no topo para encerrar o programa por completo.

## 4. Conectar sem cabo

No app, abra o computador e toque em **Conectar este celular ao PC**. O PC acha o celular na rede, conecta e abre a tela do celular.

**Primeira vez (pareamento)**: o app mostra o botão **Iniciar pareamento**. O PC exibe um QR code. No celular, em Opções do desenvolvedor > Depuração sem fio > *Parear dispositivo com código QR*, escaneie o QR do PC. O PC faz o resto sozinho. Depois disso, é só tocar em Conectar.

**Conectar somente pelo cabo USB**: ative a Depuração USB no celular, conecte-o ao PC com um cabo de dados e aceite a autorização que aparecer no aparelho. No programa do PC, clique em **Usar cabo USB**. Essa opção mantém a conexão no cabo e não exige Wi-Fi. O botão **Conectar automaticamente** tenta o favorito ou, se não houver um, o último IP salvo; se não conseguir, tenta pelo cabo USB e então muda para Wi-Fi.

Para conectar pelo PC, selecione o aparelho pelo nome e IP em **Celulares salvos** e clique em **Conectar celular salvo**. Se nenhum aparelho estiver selecionado, esse botão tenta conectar ao último IP usado.

Em **Conexão → Celulares salvos → Histórico de IPs**, selecione um endereço e clique em **Conectar**, ou dê dois cliques na linha. O painel guarda as conexões Wi-Fi bem-sucedidas em `historico_ips.json`, da mais recente para a mais antiga. Uma porta nova atualiza a linha do mesmo IP. Remover um endereço do histórico mantém o cadastro do celular. Se você voltar a conectar, o endereço reaparece.

## 5. Conexão e controles no Windows

Para assistir a vídeos pelo Wi-Fi, escolha **Séries** na aba **Conexão**. O modo limita a imagem a 1280 px, 4 Mb/s e 60 fps e mantém uma pequena reserva de vídeo e áudio para suavizar oscilações da rede. A reserva de vídeo começa em 300 ms e sobe para 500, 800 e 1200 ms quando há três ocorrências de falta de áudio ou descarte de quadros em 35 segundos. O áudio acompanha os ajustes. Cada aumento reabre o espelhamento, com um intervalo de pelo menos 90 segundos entre aumentos. Durante uma gravação, a reserva permanece fixa. Para voltar a 300 ms, selecione outro modo e volte a Séries. Para jogos ou comandos rápidos, volte a **Equilibrado**.

Em **Controles → Amplificar som do celular**, comece em 150% se o som do celular estiver baixo. O padrão é 100%. As outras opções são 200% e 300%. Você pode ajustar a amplificação durante a reprodução sem reiniciar o espelhamento. O limitador suaviza os picos, mas volumes altos ainda podem distorcer. O ajuste vale para a sessão e usa o scrcpy 5 com SDL3 incluído no EXE.

- Selecione um aparelho e clique em **Favoritar** para priorizá-lo em **Conectar automaticamente**. Só um celular pode ser favorito por vez.
- **Buscar no Wi-Fi** atualiza a lista dos celulares salvos que anunciam a depuração sem fio no IP registrado. O painel também consulta esses anúncios a cada 30 segundos. O indicador Wi-Fi não confirma o pareamento.
- **Reconectar se o Wi-Fi cair** faz até seis tentativas se o scrcpy informar que perdeu a conexão com o aparelho principal. O programa consulta a porta novamente no mesmo IP. **Desconectar** ou desmarcar a opção cancela a recuperação. Fechar o espelho normalmente não inicia a reconexão.
- Ao conectar, confira modelo, Android, resolução e bateria no painel. O indicador de estabilidade resume as últimas oito consultas de ping. Alguns aparelhos bloqueiam o ping mesmo com o espelho funcionando.
- Para ver dois aparelhos, conecte o primeiro e depois selecione o segundo em **Celulares salvos** e clique em **Conectar celular salvo**. A janela anterior continua aberta. O último celular conectado recebe os comandos do painel. Para voltar ao anterior, selecione-o e conecte novamente.
- Em **Controles → Arquivos → Gravar tela**, escolha um nome novo para o MP4. A gravação é sem áudio e usa uma segunda prévia do scrcpy. Para salvar, use **Parar gravação** ou feche a prévia. Alguns celulares não conseguem codificar dois vídeos ao mesmo tempo.
- O **×** da barra flutuante fecha apenas os atalhos, inclusive quando a barra está recolhida. Reabra em **Controles → Ativar barra flutuante**.
- **Receber** abre o navegador de arquivos do celular. Para transferir texto, copie no Android ou use Ctrl+V na janela do scrcpy. A sincronização da área de transferência depende do suporte do Android.

## 6. Transferir arquivos

- Em **Controles → Arquivos → Enviar**, escolha um arquivo. O programa cria a pasta **Download/Controle do Celular** no aparelho principal conectado por USB ou Wi-Fi. Se o nome já existir, o novo arquivo recebe um número.
- Em **Receber**, use o atalho **Do PC** para voltar à pasta de envios ou navegue até outro arquivo ou pasta. Escolha o destino no computador.
- O painel mostra a quantidade copiada e a porcentagem quando o tamanho é conhecido. Se o Android não informar o tamanho, a barra mostra atividade até a conclusão.
- No chat, toque em **Salvar no celular** numa imagem ou vídeo, ou toque no nome de um arquivo. Autorize a pasta desejada no seletor do Android. O app usa **Controle do Celular** dentro dela. A prévia de uma mídia, por si só, usa apenas o cache.

## Limites (do Android, não do app)

- Precisa de **Android 11 ou mais novo**, com as Opções do desenvolvedor ativadas.
- Celular e PC precisam estar **no mesmo Wi-Fi**.
- A Depuração sem fio **desliga sozinha** ao trocar de rede ou reiniciar. O Expo Go não consegue ligá-la por você: o app abre a tela certa, mas o toque no botão é seu.
- O Android muda a porta de conexão a cada vez que a Depuração sem fio é ligada. O PC descobre a nova porta sozinho; se não achar, digite em **Avançado** no app.
- Se o IP do celular mudar, conecte uma vez pelo app para o PC atualizar o endereço salvo.
