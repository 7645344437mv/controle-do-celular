# Controle do Celular

Controle um Android pelo Windows ou use o celular como tela, mouse e teclado do PC. Os dois aplicativos conversam pela rede local.

## Baixar e usar

[Windows · Baixar EXE](https://github.com/7645344437mv/controle-do-celular/releases/latest/download/Controle-do-Dispositivo.exe)  |  [Android · Baixar APK](https://github.com/7645344437mv/controle-do-celular/releases/latest/download/Controle-do-Celular.apk)

1. Coloque o EXE em uma pasta própria no PC e abra apenas uma cópia. Instale o APK no Android. Não é preciso instalar Python nem Expo Go para usar os aplicativos prontos.
2. Conecte os aparelhos à mesma rede Wi-Fi de confiança. No Windows, permita o acesso somente em redes privadas.
3. No PC, clique em **Registrar com QR Code (app)**. No celular, abra **Adicionar computador** e leia o código. O QR da depuração sem fio é exclusivo das configurações do Android.

Veja os [detalhes da versão e as somas SHA-256](https://github.com/7645344437mv/controle-do-celular/releases/latest).

![Painel de conexão com um aparelho fictício](docs/conexao.png)

## Onde ficam os aplicativos

Cada gerador também salva uma cópia em `Prontos para baixar`. Para distribuir, compartilhe apenas o EXE e o APK. Abra o EXE em outra pasta para manter os dados pessoais fora da pasta de distribuição.

| Execute | Arquivo gerado |
| --- | --- |
| `Gerar EXE PC.bat` | `EXE - Computador/Controle do Dispositivo.exe` |
| `Gerar APK.bat` | `APK - Celular/Controle do Celular.apk` |

O gerador do Android usa sua conta do Expo e baixa o APK quando a compilação termina. Mantenha a janela aberta até o download terminar.

## O que dá para fazer

- **Android no PC** — espelhe a tela com scrcpy por USB ou Wi-Fi, ajuste o volume e o brilho e tire capturas.
- **Séries** — assista a até 60 FPS com reserva automática de áudio e vídeo. Quando a reserva aumenta, o espelhamento reabre e volta à tela cheia se ela já estava ativa.
- **Amplificar som do celular** — escolha de 100% a 300% em **Controles**. O ajuste afeta apenas o som do celular reproduzido no PC.
- **PC no Android** — solicite acesso pelo celular e confirme no computador. Com WebRTC, o app transmite vídeo H.264 e o áudio da saída padrão do Windows. O modo JPEG alternativo não inclui som.
- **Touchpad** — mova a seta com um dedo, role com dois e segure o botão esquerdo ou direito para arrastar.
- **Mensagens e arquivos** — troque textos e arquivos entre os aparelhos cadastrados.

## Executar a partir do código-fonte

1. No Windows, instale Python e Node.js com npm. O projeto foi testado com Python 3.15 e Node.js 24.
2. Extraia o scrcpy para a pasta `scrcpy-win64-v5.0.1` ao lado do programa. Ela deve conter `adb.exe`, `scrcpy.exe` e os demais arquivos do pacote. O programa também procura os executáveis no PATH.
3. Abra `Iniciar Programa PC.bat`. Na primeira execução, ele instala as bibliotecas Python.
4. Dentro de `app-celular2`, execute `npm.cmd install`. Na raiz, abra `Iniciar Expo.bat`. O iniciador cria a configuração local a partir de `app.example.json` se necessário.
5. Abra o projeto no Expo Go. Na tela inicial do app, procure o PC na mesma rede Wi-Fi e confirme para adicionar. Se não aparecer, use **Conexão → Registrar com QR Code** no PC e **Adicionar computador** no Android.

Para transmitir o PC, toque em **Controlar este PC → Solicitar transmissão**. Confira o nome e o endereço do aparelho antes de aceitar. Para espelhar o Android, consulte as instruções de depuração USB ou sem fio no [guia de uso](LEIA-ME.md).

## Conexão e controles

Escolha um favorito, consulte a bateria e acompanhe a estabilidade do Wi-Fi no painel. O aplicativo pode recuperar a conexão após uma queda, manter vários espelhos abertos e gravar a tela do aparelho principal em MP4 sem áudio. Veja [como usar esses recursos](LEIA-ME.md#5-conexão-e-controles-no-windows).


![Aba de controles com dados de demonstração](docs/controles.png)

O **X** mantém o programa aberto na bandeja. Use **Sair** para encerrá-lo. Depois de alterar o código Python, saia e abra o programa novamente.

## Privacidade

Use apenas uma rede local de confiança. A comunicação de cadastro e parte dos comandos usam HTTP. Não exponha as portas 8765 a 8769 à internet. A autorização no PC permite ver a tela, ouvir a saída de áudio e operar o mouse e o teclado. Para revogá-la, use **Controles → Encerrar transmissão e controle**.

O repositório exclui cadastros, mensagens, anexos, preferências, configuração pessoal do Expo e programas compilados. As imagens acima usam dados fictícios.
