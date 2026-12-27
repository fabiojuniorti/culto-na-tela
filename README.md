# CultoNaTela

**Louvor, Bíblia e slides no datashow da sua igreja — gratuito e de
código aberto.**

Aplicação local-first para o operador de multimídia preparar e projetar
louvores, leituras bíblicas e slides no datashow ou em uma segunda tela.
(Antes chamada Plataforma Multimídia para Igreja; renomeada na v0.11.1,
sem perda de dados — instalações existentes atualizam pelo botão ou
extraindo o kit novo por cima da pasta atual, preservando `data/`.)

> Estado: **v0.11.1 — CultoNaTela, com atualização automática pelo GitHub**.
> Console do operador escuro e profissional em duas colunas (comandos globais e
> monitores Ao vivo/Prévia compactos à esquerda, cerca de um terço da tela;
> abas à direita com mais largura, cada comando na sua aba),
> fila do culto, slides individuais com salvamento automático, louvor
> sincronizado, Bíblia livre para download, fundos estáticos/animados, tela de
> projeção separada e integração com o Spotify (conectar em Configurações; pesquisar, tocar — inclusive neste navegador, no dispositivo CultoNaTela — e importar na aba Louvor).


## Instalar a partir do GitHub

Releases oficiais: <https://github.com/fabiojuniorti/culto-na-tela/releases>

- **Mac/Linux:** baixe `culto-na-tela-mac.zip`, descompacte e
  rode `docker compose up --build` na pasta (detalhes abaixo).
- **Windows:** baixe `culto-na-tela-windows.zip`, extraia em
  `C:\culto-na-tela` e rode `1-INSTALAR.bat` (passo a passo
  no `GUIA-WINDOWS.txt`).
- **Código-fonte:** `git clone https://github.com/fabiojuniorti/culto-na-tela.git`
  e o mesmo `docker compose up --build`.

## Atualização automática

A plataforma verifica sozinha — ao abrir o operador e a cada 6 horas — se há
versão nova nas Releases do GitHub e avisa discretamente. **Nunca instala sem
o clique do operador** (para não interromper um culto): em
**Configurações → Atualizações do CultoNaTela** ficam a versão instalada, a
última verificação, as notas da versão nova e o botão **Atualizar agora**.

Ao atualizar, ela baixa o pacote da release oficial, confere o SHA-256
publicado, grava um backup automático em `data/backups/`, aplica a versão
nova preservando **todos** os dados (playlists, letras, slides, Bíblias,
conexões) e reinicia. Se a versão nova não subir saudável, a anterior é
restaurada automaticamente, sem perder nada. Versões que mudam a
infraestrutura são marcadas e pedem o kit novo da página de releases,
atualizando por cima e preservando a pasta `data/`.

## Instalar no Mac (Docker)

Pré-requisitos: Docker Desktop aberto e, para simular o datashow, um segundo
monitor conectado.

1. Descompacte o ZIP em uma pasta, por exemplo `~/culto-na-tela`.
2. Abra o Terminal nessa pasta e suba o contêiner com um comando:

   ```bash
   docker compose up --build
   ```

   Para rodar em segundo plano:

   ```bash
   docker compose up -d --build
   ```

3. Abra o **operador** na tela do Mac: <http://localhost:8080>
4. Abra a **projeção/datashow** em outra janela:
   <http://localhost:8080/projecao>, arraste para o monitor externo e clique
   na tela para entrar em tela cheia (clique de novo ou `Esc` para sair).

Os dados ficam na pasta `data/` ao lado do `docker-compose.yml`
(banco SQLite + imagens enviadas em `data/media/`). Nada sai do computador,
exceto quando o operador pede busca de letra na LRCLIB ou download da
Bíblia Livre.

### Roteiro rápido de teste

1. **Slide inicial:** na coluna esquerda, clique em “Slide inicial” e confira
   prévia e datashow. Edite textos/logo na aba **Slide inicial** — salva
   automaticamente.
2. **Novo slide de avisos:** aba **Culto** → **Avisos**, escreva o título e o
   texto, feche o editor sem procurar botão de salvar e reabra com **Editar**:
   o conteúdo continua lá (salvamento automático com indicador de estado).
3. **Louvor sincronizado:** aba **Louvor** → seção **Spotify**: toque em
   **Ativar player CultoNaTela** para tocar neste navegador, pesquise uma
   música, use **Tocar**, **Usar no louvor** e **Buscar letra agora**; depois
   **Projetar louvor** e **Testar sincronia** na barra do topo da aba — as
   linhas avançam na prévia e no datashow. O louvor entra no fim da
   **Playlist de louvores**; organize a sequência arrastando e confira que
   **Anterior/Próxima** e o fim de cada faixa seguem a playlist. Sem
   Spotify, cadastre o louvor manualmente na última seção da aba.
4. **Versículo:** aba **Bíblia** → **Baixar** a Bíblia Livre (uma vez, com
   internet), busque `Jo 3:16` ou `Salmos 23:1` e clique em
   “Projetar versículo”.
5. **Fila do culto:** slides e leituras; use Prévia, Projetar, Editar,
   ↑ ↓, Duplicar e Remover. Louvor não vai mais para a fila: ele vive na
   playlist da aba Louvor.
6. **Tela preta:** botão “Tela preta” na coluna esquerda; clique de novo para voltar.
7. **Rolagem:** role o painel da aba com a rodinha do mouse — a coluna
   esquerda (comandos globais, Ao vivo e Prévia) e as abas continuam visíveis.

### Parar, atualizar e backup

```bash
docker compose down          # parar (os dados em data/ permanecem)
docker compose up -d --build # subir de novo / atualizar após trocar os arquivos
```

- **Backup (v0.10.0):** em **Configurações → Backup e restauração**,
  **Baixar backup agora** gera um ZIP datado com banco, mídia e manifesto.
  Ele contém a conexão do Spotify e a chave da API.Bible — guarde como
  credencial, fora do computador da igreja.
- **Restaurar:** na mesma seção, escolha o arquivo; a plataforma mostra
  data e versão do backup, pede confirmação, grava um backup automático
  do estado atual em `data/backups/` e só então substitui os dados.
  Arquivo inválido é recusado sem tocar nos dados atuais. Copiar a pasta
  `data/` inteira com o contêiner parado continua funcionando como
  alternativa manual.
- **Atualizar (ex.: v0.4.0 → v0.5.0):** pare com `docker compose down`,
  descompacte o ZIP novo **por cima** da pasta atual, sem apagar `data/`
  (é onde ficam banco, slides, fila, imagens e a conexão do Spotify já feita), e rode
  `docker compose up --build`. Se o navegador mostrar a versão antiga,
  recarregue com `Cmd+Shift+R`.

### Solução de problemas

- **“Cannot connect to the Docker daemon”:** abra o Docker Desktop e espere
  ele ficar pronto; depois repita o comando.
- **Porta 8080 ocupada:** crie um arquivo `.env` ao lado do
  `docker-compose.yml` com `PMI_PORT=8081`, suba de novo e use
  <http://localhost:8081> e <http://localhost:8081/projecao>.
- **Página não abre:** confira `docker compose ps` (os dois serviços devem
  estar `healthy`) e `docker compose logs -f` para ver o erro.
- **Datashow não atualiza:** recarregue a janela `/projecao`; o estado ao
  vivo é recuperado do banco local.

## Instalar no Windows

O kit Windows traz instalador e atalhos para o operador não precisar de
terminal: extraia o ZIP em `C:\culto-na-tela`, rode
`1-INSTALAR.bat` (ele confere requisitos, orienta instalar o Docker
Desktop com WSL 2 se faltar, sobe a plataforma e cria os atalhos
**Iniciar CultoNaTela**, **Parar CultoNaTela**, **CultoNaTela Operador** e
**CultoNaTela Datashow** na Área de Trabalho). No dia a dia é só
`2-INICIAR.bat`/`3-PARAR.bat` pelos atalhos, `ABRIR-DATASHOW.bat` para a
segunda tela (Win+P → Estender, F11) e `4-ATUALIZAR.bat` para atualizar
preservando a pasta `data/`. Requisitos, migração da `data/` de outro
computador, backup e problemas comuns estão no
[GUIA-WINDOWS.txt](GUIA-WINDOWS.txt), na raiz do pacote.

## O que a plataforma faz

- **Operador em duas colunas:** à esquerda, comandos globais de projeção e
  monitores empilhados (Ao vivo/datashow sobre Prévia), sempre visíveis; à
  direita, as abas Culto, Louvor, Bíblia, Slide inicial, Fundos e
  Configurações, com rolagem independente do painel. Cada comando fica na sua
  aba — a barra de transporte do louvor, por exemplo, vive no topo da aba
  Louvor.
- **Projeção separada** em `/projecao`, sincronizada por WebSocket, com
  estado ao vivo persistente ao recarregar.
- **Fila do culto** persistente: slides; mover, duplicar,
  remover, prévia e projetar. Louvor não entra mais na fila — a aba Louvor
  (playlist) cuida de toda a sequência de louvores.
- **Slides individuais** com atalhos (em branco, avisos, dízimos/ofertas,
  encerramento, cópia do slide inicial), fundo/logo/alinhamento próprios e
  **salvamento automático** com indicador de estado.
- **Fundos (v0.8.0):** catálogo com 24 fundos próprios agrupados em
  **Animados**, **Estáticos**, **Sólidos** e **Meus fundos**, cada um com
  clima (Louvor, Oração, Palavra, Ceia, Natal, Páscoa), miniatura fiel com
  letra de exemplo e aplicação separada para slides, letras e versículos.
  Os 14 fundos do protótipo foram restaurados — estáticos **Luz no
  vitral**, **Amanhecer nas montanhas**, **Oliveira** e **Luz sobre as
  águas**; animados **Partículas douradas**, **Raios de luz**, **Nuvens em
  movimento**, **Águas tranquilas**, **Gradiente que respira** e **Céu
  estrelado**; sólidos **Azul profundo**, **Vinho**, **Verde oliva** e
  **Preto** — e novos fundos em código próprio entraram: **Glória
  dourada**, **Véu de adoração**, **Aurora serena**, **Vitral vivo**,
  **Cruz em luz**, **Chama serena**, **Neve de Natal**, **Amanhecer da
  ressurreição**, **Mesa da ceia** e **Pergaminho da palavra**. As
  animações são em canvas, lentas e reverentes, com centro calmo para a
  letra, véu de contraste (com mínimo automático nos fundos claros),
  **velocidade e intensidade ajustáveis** e salvas, pausa fora da tela,
  teto de 30 fps e respeito a `prefers-reduced-motion`. Upload de imagem
  própria continua em **Meus fundos**, e fundos já escolhidos em versões
  anteriores continuam válidos. Origem/licença: animações e pergaminho
  são código próprio deste projeto (MIT); as quatro imagens estáticas
  foram geradas para este projeto e otimizadas em WebP — nenhum código,
  imagem ou vídeo de terceiros é embutido.
- **Louvor:** transporte no topo e, logo abaixo, os cards **Spotify**
  (pesquisar, playlists/curtidas, tocar e importar) e **Playlist de
  louvores** **lado a lado** (v0.7.4), para pesquisar no Spotify e montar a
  sequência ao mesmo tempo, sem rolar entre eles — botões compactos, listas
  com rolagem interna e, em tela estreita/celular, os cards empilham. A
  playlist é a antiga biblioteca (sequência
  numerada e persistente, arrastar ou ↑ ↓ para reorganizar, pesquisa por
  título/artista, status “Letra sincronizada / sem sincronia / sem letra”,
  Anterior/Próxima e reprodução sequencial seguindo a ordem), **Letra
  sincronizada e ajuste** (busca na LRCLIB,
  busca automática com confiança por título/artista/duração/versão, aplica
  sozinha a partir de 85%; karaokê e ajuste prévio com offset, deslocamento,
  escala proporcional, marcação com a tecla `M`, edição linha a linha,
  desfazer/restaurar e conferência) e, por último, **Cadastro manual/LRC**.
  A mesma música pode existir no Spotify como single, faixa de álbum e
  versão ao vivo, cada uma com um identificador: se a faixa tocando tem
  título, artista e duração do louvor, a letra acompanha mesmo com
  identificador diferente (v0.7.5) e o vínculo do louvor é atualizado
  para a versão que está tocando.
  Não há canção de demonstração: a playlist nasce vazia e, ao atualizar de
  uma versão antiga, a antiga demonstração é removida automaticamente e a
  ordem inicial da playlist segue a criação dos louvores, sem tocar nos
  louvores reais, na fila ou na conexão do Spotify.
- **Bíblia (v0.10.0):** na projeção, o texto fica centralizado, a
  referência dourada aparece logo abaixo do versículo e a citação da
  versão fica discreta no rodapé da tela. Catálogo em três camadas. **Versões livres para
  download** (sob demanda, offline depois, licença e crédito na aba e na
  projeção): Bíblia Livre (CC BY 3.0 BR), Almeida 1911 (domínio público),
  Open Nova Bíblia Viva e Bíblia Desbloqueada Literal (CC BY-SA 4.0),
  Bíblia Portuguesa Mundial (domínio público, ainda rascunho em revisão,
  com livros adicionais como Tobias e Macabeus) e, só Novo Testamento,
  Bíblia Livre Para Todos e Tradução para Tradutores (CC BY-SA 4.0) —
  buscar livro do Antigo Testamento numa versão só-NT explica o motivo.
  **Versões licenciadas — API.Bible:** ARA, NAA, NVT, NTLH, ARC e outras
  modernas com a **chave da própria igreja** (conta gratuita em api.bible,
  plano Starter não comercial, até 3 versões com copyright): crie a conta,
  adicione as versões ao plano, gere a chave, cole na aba Bíblia, salve e
  clique em **Testar conexão** — as versões liberadas entram no seletor
  das buscas e funcionam no controle, na busca por texto e na navegação.
  A chave fica só no banco local em `data/`, nunca volta ao navegador
  depois de salva e nenhuma chave vem no pacote. O texto licenciado fica
  em cache local por até **30 dias** (termos da API.Bible) e é revalidado;
  sem internet com cache vencido, a tela avisa e orienta usar versão
  livre. O crédito da editora aparece junto ao versículo projetado e a
  exibição é reportada pelo rastreador **FUMS** oficial da API.Bible.
  Remover a chave apaga versões e cache licenciados. **Importar versão da
  igreja:** arquivo USFX/JSON que a igreja possua legalmente, com nome,
  sigla, licença declarada e confirmação de direito de uso — fica só em
  `data/`, nunca é redistribuído. No topo da aba, o **Controle do
  versículo** (v0.8.1) mostra referência, texto e estado (na prévia/ao
  vivo), com **⏮ Versículo anterior**, **Projetar versículo** e
  **Próximo versículo ⏭** — o botão de projetar tem os mesmos dois
  estados do Projetar louvor (anel dourado pulsante com ▶ piscando fora
  do ar; vermelho “Projetando ao vivo” com ponto piscando no ar).
  Anterior/próximo anda na sequência bíblica atravessando capítulo e
  livro (atalhos `←`/`→`); faixa como Jo 3:16-17 desloca mantendo o
  tamanho e capítulo inteiro como Salmos 23 anda capítulo a capítulo.
  Com o versículo ao vivo, o datashow acompanha a leitura sem
  reprojetar; fora do ar, a navegação atualiza só seleção e prévia.
  Todo o controle de versículo fica na aba — não há “Adicionar à fila”
  (itens antigos de leitura na fila do culto continuam projetáveis).
  Abaixo do controle, **Buscar por referência** e **Buscar por texto**
  lado a lado (seletor de versão agrupado por camada); depois as versões
  livres, as licenciadas da API.Bible e a importação. O download das
  livres usa as edições USFX do repositório aberto seven1m/open-bibles e
  qualquer falha vira mensagem acionável em português na tela. Nenhuma
  tradução licenciada é embutida, baixada de repositório não oficial ou
  redistribuída: ela só chega pela API.Bible com a chave da igreja ou por
  arquivo importado por ela.

## Segurança e rede

- Nenhuma credencial vem no pacote; o `.env.example` não contém segredos.
  O Client ID do Spotify é cadastrado pelo operador e os tokens ficam só no
  banco local. Única exceção, exigida pelo player oficial do Spotify no
  navegador: o **access token** (expira em ~1 hora) é entregue ao navegador
  do operador pelo endpoint local `/api/spotify/player-token`, com
  `Cache-Control: no-store`, para o `getOAuthToken` do Web Playback SDK.
  O refresh token nunca sai do servidor local e nenhum token vai para log.
  Como a plataforma roda local, esse token só trafega entre o contêiner e a
  aba do operador no mesmo computador.
- A rede só é usada por ação do operador: busca de letras na LRCLIB,
  download das versões livres da Bíblia, chamadas à API.Bible com a chave
  da igreja (e o rastreador FUMS no navegador do operador) e a integração
  com o Spotify. Todo o resto é local.
- Uploads aceitam apenas imagens PNG/JPEG/WebP/GIF de até 10 MB, validadas
  pela assinatura do arquivo e guardadas em `data/media/`.
- O backend roda como usuário sem privilégios dentro do contêiner e só é
  acessível pela rede interna do Compose; a única porta publicada é a do
  operador/projeção.

## Conectar o Spotify

A integração fica na aba **Configurações** do operador e usa o fluxo oficial
Authorization Code com PKCE — nenhum client secret é pedido ou guardado.

1. Crie um app em <https://developer.spotify.com/dashboard> (pode ser um app
   só para a igreja).
2. No app, cadastre esta **Redirect URI** exatamente assim (o Spotify não
   aceita `localhost`, só IP loopback explícito com porta):

   ```text
   http://127.0.0.1:8080/api/spotify/callback
   ```

3. Abra o operador por <http://127.0.0.1:8080> (para o retorno do login
   casar com a redirect URI), vá à aba **Configurações**, cole o
   **Client ID** do app, salve e clique em **Conectar Spotify**.
4. Aprove o acesso na tela do Spotify. De volta ao operador, use
   **Testar conexão / atualizar biblioteca** para ver playlists, músicas
   curtidas, álbuns salvos, artistas seguidos e a reprodução atual da conta.

Client ID e tokens ficam só no banco local (`data/`); nenhum token é mostrado
na interface (a exceção do player no navegador está em “Segurança e rede”).
**Desconectar** apaga os tokens deste computador. Comandos de player exigem
conta Premium e um dispositivo ativo — que pode ser o próprio navegador, com
o player CultoNaTela abaixo.

### Tocar louvor pelo Spotify

Com a conta conectada, tudo acontece na aba **Louvor**: o card **Spotify**
fica ao lado do card **Playlist de louvores** (em tela estreita, um sobre o
outro), então dá para pesquisar e já ver o louvor entrar na sequência ao
lado:

1. **Pesquisar:** digite título e/ou artista e clique em **Pesquisar**. Cada
   resultado tem capa, artista e duração.
2. **Tocar:** clique em **Tocar** na faixa. Ela toca no dispositivo escolhido
   no seletor **Dispositivo para tocar** (sempre visível na seção, com nome,
   tipo — Computador, Celular, Caixa de som, TV — e selo “ativo”). Exige conta
   **Premium**. Havendo um computador na lista, ele é o padrão; uma escolha
   manual sua nunca é trocada sozinha. A lista de dispositivos atualiza
   automaticamente com a aba Louvor aberta, e o botão **Procurar
   dispositivos** força a procura na hora.
3. **Biblioteca:** **Minhas playlists** lista suas playlists (abra uma para ver
   as faixas) e **Músicas curtidas** lista as curtidas; as faixas tocam do
   mesmo jeito, com **Carregar mais faixas** quando houver mais.
4. **Barra de transporte:** mostra a faixa tocando (ou o louvor selecionado),
   tocar/pausar e progresso (dá para arrastar). **Anterior** e **Próxima**
   são os louvores vizinhos **na playlist da plataforma** — nunca a fila do
   Spotify; com um dispositivo pronto, já tocam o louvor vizinho e, se um
   louvor estiver projetado, o novo entra projetado acompanhando a letra.
   Nos extremos da playlist os botões desabilitam. Linha anterior/próxima
   da letra continuam existindo, separadas. Sem faixa do Spotify, o botão
   central vira **Testar sincronia** para conferir a letra antes do culto.
   A barra fica em fluxo normal: rolar a aba não cobre nenhum campo.
5. **Usar no louvor:** importa título, artista, álbum e duração e coloca o
   louvor **no fim da playlist**; se ele já estiver na playlist, não
   duplica nem muda de posição — a plataforma seleciona e avisa a posição.
   Já oferece **Buscar letra agora** (LRCLIB, aplica sozinha com confiança
   ≥ 85%). A letra projetada vem da biblioteca local/LRC — a API do
   Spotify não entrega letras. Depois é só ajustar a sincronia e usar
   **Projetar louvor**.

### Louvor em duas sub-abas: Player × Playlists (v0.10.1)

A aba Louvor separa **operação** de **preparação**, sem mudar dados nem
comportamentos: **▶ Player** (padrão ao abrir) concentra o transporte
completo, o seletor da playlist salva ativa, a sequência numerada com
status da letra (dois cliques ou **Tocar**) e o dispositivo/player
CultoNaTela compacto — tela limpa para o culto. **Playlists** concentra a
preparação: criar/renomear/duplicar/excluir playlists, sequência editável
(arrastar/↑↓, remover, pesquisa), adicionar da biblioteca, card Spotify
completo (pesquisar, playlists/curtidas, **Usar no louvor**), letra
sincronizada e ajuste de sincronia e cadastro manual/LRC por último, com
Spotify e playlist lado a lado. A playlist ativa é a mesma nas duas
sub-abas; trocar de sub-aba ou de playlist **não para a música nem troca
o datashow**, e o acompanhamento/sequencial segue funcionando em
qualquer sub-aba (e fora da aba Louvor). A sub-aba escolhida fica
lembrada na sessão do navegador.

### Playlists salvas de louvores (v0.10.0)

Biblioteca e playlist são separadas: cada louvor existe uma vez na
biblioteca (com a letra e o ajuste), e cada **playlist salva** é uma
sequência nomeada — os nomes são escolha da igreja (nenhuma pré-lista é
criada; a sequência antiga migra para **“Playlist atual”**, renomeável,
na mesma ordem). No card **Playlist de louvores**, ao lado do Spotify:

- **Playlist ativa:** o seletor no topo troca a sequência que
  Anterior/Próxima, o avanço sequencial e “Usar no louvor” seguem. Trocar
  de playlist **não para a música nem troca o datashow**. A ativa fica
  salva e volta ao reabrir.
- **Criar, renomear, duplicar, excluir:** pelo topo do card. Excluir pede
  confirmação, nunca exclui a última e **não apaga louvores** da
  biblioteca nem das outras playlists.
- **Mesmo louvor em várias playlists**, em posições diferentes, sem
  duplicar a letra. **Adicionar da biblioteca** (fim do card) coloca um
  louvor já catalogado em qualquer playlist; **Remover desta playlist**
  tira só da ativa.

- **Sequência numerada e persistente:** “Usar no louvor” e o cadastro
  manual entram no fim; a ordem fica salva no banco local e sobrevive a
  recarregar/atualizar (bancos antigos migram com a ordem de criação).
- **Organizar:** arraste um louvor para cima ou para baixo (o indicador
  dourado mostra onde ele vai soltar) ou use os botões **↑ ↓** de cada
  linha. A nova ordem salva na hora.
- **Pesquisa:** o campo no topo da seção filtra por título/artista, com ou
  sem acento, e mostra quantos louvores casaram. Filtrar não muda a ordem
  real; durante a pesquisa o arrastar fica desativado (limpe a pesquisa
  para reorganizar).
- **Status da letra:** cada louvor mostra **Letra sincronizada · N linhas**,
  **Letra sem sincronia** (texto puro) ou **Sem letra**, além da duração e
  do selo “tocando agora” quando é a faixa atual.
- **Dois cliques num louvor para tocar:** um clique só seleciona; dois
  cliques na linha começam a tocar o louvor no dispositivo selecionado e,
  com o acompanhamento ligado ou um louvor já projetado, projetam a letra
  dele. Dois cliques nos botões da linha (tocar, ↑, ↓) não disparam play
  extra, e arrastar para reorganizar continua funcionando. Louvor manual
  sem faixa do Spotify só seleciona/projeta a letra, com aviso.
- **Dois cliques numa linha da letra para tocar a partir dela:** na seção
  **Letra sincronizada e ajuste**, dois cliques numa linha posicionam a
  reprodução no tempo daquela linha (com o ajuste de sincronia salvo
  aplicado) e começam a tocar dali — mesmo pausado ou ainda sem tocar,
  quando a faixa inicia já naquele tempo. A projeção mostra a linha
  escolhida e acompanha. Um clique só pré-visualiza a linha; editar
  tempo/texto nos campos não dispara play. Sem faixa do Spotify, o
  **Testar sincronia** é posicionado naquele tempo.
- **Tocar em sequência** (ligado por padrão, na barra de transporte):
  quando uma faixa da playlist termina — no player CultoNaTela ou em
  dispositivo externo — o próximo louvor da sequência toca sozinho e, se
  havia louvor projetado, entra projetado com a letra acompanhando. Pausar
  manualmente ou arrastar o progresso até o fim **não** avança sozinho.
  No último louvor, para e avisa “Fim da playlist”; **Repetir playlist**
  (desligado por padrão) volta ao primeiro.
- **Louvor manual na sequência** (sem faixa do Spotify): ao chegar nele, a
  plataforma seleciona, projeta a letra, avisa que não há áudio do Spotify
  e aguarda o operador — não pula em silêncio. Avance com **Próxima**.
- Não existe mais **“Adicionar à fila”** para louvor: a aba Louvor executa
  tudo (ordem, tocar, projetar, letra). Itens de louvor antigos na fila do
  Culto continuam exibidos e projetáveis, sem quebrar dados.

### Tocar neste navegador (dispositivo CultoNaTela)

Sem depender do aplicativo do Spotify aberto no Mac, a plataforma cria um
dispositivo próprio na aba do operador, com o **player oficial do Spotify
para navegador** (Web Playback SDK):

1. Atualize para a v0.6.0 preservando `data/` (veja “Parar, atualizar e
   backup”) e suba o contêiner.
2. **Reconecte uma vez:** a conexão antiga não tem a permissão de streaming
   que o player exige. Na aba **Louvor** (ou em **Configurações**) aparece o
   aviso “Para tocar neste navegador, reconecte o Spotify uma vez para
   autorizar o player” — clique em **Reconectar Spotify** e aprove na tela
   do Spotify, com o mesmo Client ID. Nada é apagado: biblioteca, slides e
   fila continuam.
3. Na aba **Louvor**, seção **Spotify**, clique em **Ativar player
   CultoNaTela**. O dispositivo **“CultoNaTela (neste navegador)”** entra no
   seletor já selecionado.
4. Pesquise o louvor e clique em **Tocar**: o som sai neste navegador, e a
   barra de transporte mostra faixa, pausar/retomar, Anterior/Próxima da
   playlist e progresso. Dispositivos externos (Alexa, celular, TV) continuam na lista
   para escolher quando quiser.

Requisitos e limites honestos:

- Conta **Spotify Premium** (o SDK não toca em conta gratuita).
- Navegador com **DRM/Widevine**, como **Chrome ou Edge** atualizados;
  Safari/Firefox podem não conseguir iniciar o player — nesse caso a
  plataforma avisa e os dispositivos externos continuam funcionando.
- O som sai pela saída de áudio do computador do operador; na igreja, ligue
  esse computador à mesa de som como faria com qualquer fonte.
- A API continua **sem entregar letras**: a letra projetada vem da
  biblioteca local/LRC, como sempre.
- Sobre o token que o SDK pede no navegador, veja “Segurança e rede”.

### Letra acompanhando a música (karaokê)

Com um louvor de letra sincronizada **projetado** e a **mesma faixa**
tocando no Spotify (no player CultoNaTela ou em dispositivo externo), a linha
na Prévia, no Ao vivo e na tela `/projecao` **avança sozinha** conforme a
posição da música e os tempos da letra (LRC), respeitando o ajuste de
sincronia salvo. Pausar congela a linha; arrastar o progresso reposiciona
na hora. Na introdução instrumental, a primeira linha aparece indicada
como próxima; em trechos instrumentais, a última linha cantada permanece
até a próxima entrar. **Título e artista aparecem só no primeiro slide**
(introdução ou primeira linha), discretos no **rodapé** da tela; do
segundo slide em diante, só a letra. Voltar manualmente à primeira linha
mostra o rodapé de novo.

- O interruptor **Acompanhar música**, na barra de transporte, vem ligado
  ao projetar o louvor. O indicador mostra “Acompanhando a música · linha
  X de Y”.
- **Linha anterior/próxima** (ou clicar numa linha da letra) entra em modo
  **Manual**: a plataforma não briga com o operador. Para voltar a seguir
  a faixa, religue o interruptor ou clique em **Projetar louvor** de novo.
- Se a faixa tocando for outra, o acompanhamento para e a barra avisa:
  selecione/importe o louvor correspondente (o casamento é pelo id da
  faixa importada; sem importação, por título + artista).
- **Adiantamento global da letra** (v0.7.3): em **Configurações → Letra
  do louvor**, o campo **“Adiantamento da letra (segundos)”** vale para
  **todos os louvores** — acompanhamento automático (player CultoNaTela e
  dispositivo externo), Prévia/Ao vivo/datashow, “Testar sincronia” e
  troca por Próxima/dois cliques/sequencial. **Positivo adianta** (a
  linha entra antes da voz, para a igreja ler a tempo), **negativo
  atrasa**; faixa de −2,0 a +2,0s em passos de 0,1, com botões para
  voltar a **0,5s** (o padrão, inclusive ao atualizar um banco
  existente) ou zerar. Salva automaticamente, fica guardado em `data/` e
  reflete na hora, mesmo com um louvor projetado. A barra da aba Louvor
  mostra o adiantamento vigente. Dois cliques numa linha fazem o seek
  para o tempo efetivo dela (já adiantado): a linha aparece projetada de
  imediato e a voz chega logo em seguida. A primeira linha nunca entra
  antes de 0:00. **Soma com o ajuste individual**: o offset/escala de
  cada louvor continua valendo por cima do global — se você já aplicou
  −0,5s manualmente num louvor, ele ficará 1,0s adiantado no total;
  desfaça o ajuste individual dele para ficar só com o global.
- **Louvor sem letra projeta só o fundo** (v0.7.3): se o louvor está
  “Sem letra” (nenhuma linha), tocar/projetar — dois cliques, Tocar,
  Anterior/Próxima ou avanço sequencial — mostra no datashow **somente
  o plano de fundo animado configurado para letras**, sem linha e sem
  título/artista no rodapé. A música toca normalmente e, ao fim, a
  sequência avança para o próximo louvor (que volta a projetar a letra
  se tiver). O botão continua vermelho “Projetando ao vivo” e a aba
  Louvor avisa que aquele louvor está sem letra, com atalho **Buscar
  letra**. Louvor manual sem letra e sem áudio do Spotify deixa o fundo
  no ar aguardando o operador. Letra **sem sincronia** (texto puro) não
  é “sem letra”: continua projetando as linhas manualmente. O botão
  **Só fundo**, na barra da aba Louvor, deixa só o fundo animado a
  qualquer momento (instrumental/oração) sem parar a música; **Projetar
  louvor** (ou clicar em Só fundo de novo) volta à letra, e trocar de
  louvor também sai do só fundo.
- **Botão Projetar louvor mostra o estado** (v0.7.2): se o louvor
  selecionado ainda não está no datashow, o botão chama a ação com anel
  pulsante e ícone de play piscando; se ele já está ao vivo, o botão fica
  **vermelho, “Projetando ao vivo”**, com ponto piscando — clicar reprojeta
  e religa o acompanhamento. O ponto do selo **AO VIVO / DATASHOW** do
  monitor também pisca no mesmo ritmo. Quem prefere menos movimento no
  sistema (`prefers-reduced-motion`) vê as cores e ícones sem piscar.
- **Trocar de louvor religa o acompanhamento no novo louvor** — por
  Anterior/Próxima, dois cliques, botão Tocar (inclusive nos resultados
  da busca do Spotify), avanço sequencial ou repetir. Correção da
  v0.7.1: tocar pela busca não trocava o louvor selecionado/projetado, e
  reaplicar uma letra deixava a antiga (tempos errados) como vigente;
  agora a letra vigente é sempre a sincronizada mais recente.

Se a letra não acompanhar, confira: (1) a faixa tocando é a mesma do
louvor selecionado/projetado — outra versão (ao vivo × estúdio) não casa;
(2) o louvor tem **letra sincronizada aplicada** (seção “Letra sincronizada
e ajuste”, busca LRC com confiança ≥ 85% ou escolha manual); (3) o
interruptor **Acompanhar música** está ligado e o indicador não está em
“Manual”.

### O Mac não aparece como dispositivo

Fora o player CultoNaTela, a API do Spotify só lista dispositivos Connect
disponíveis ou ativos recentemente. Caixas de som
como a Alexa ficam sempre online e por isso aparecem sozinhas; já o
aplicativo do Spotify no Mac só aparece quando está **aberto e ativo**. Se o
seletor mostrar só caixas de som, a seção exibe um aviso com os passos:

1. Abra o Spotify no Mac, na mesma conta conectada na plataforma.
2. Toque qualquer música por alguns segundos.
3. Volte à aba Louvor: a lista atualiza sozinha em poucos segundos, ou
   clique em **Procurar dispositivos**.

Alternativa: ativar o **player CultoNaTela** acima, ou abrir
<https://open.spotify.com> no navegador e tocar algo para registrar o “Web
Player” como dispositivo. Tocar numa caixa de som continua permitido —
basta selecioná-la; o aviso some quando o player CultoNaTela está ativo ou um
computador/celular aparece na lista.

### Letras e licenças

A API do Spotify não entrega letras, e a política de desenvolvedores do
Spotify restringe integrar o conteúdo do Spotify com letras de outro serviço
e sincronizar gravações com mídia visual. Por isso o Spotify entra aqui para
biblioteca, playlists e reprodução; a projeção sincronizada usa letras que a
igreja tem direito de usar (biblioteca local/LRC). Este projeto não baixa,
captura, grava nem analisa áudio do Spotify e não embute letras, áudios ou
traduções bíblicas protegidas. Detalhes em
[docs/spotify-e-licencas.md](docs/spotify-e-licencas.md).

## Desenvolvimento sem Docker

Backend:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
pytest
ruff check .
```

Frontend, em outro terminal (o Vite faz proxy de `/api` para o backend):

```bash
cd frontend
npm install
npm run dev
```

## Arquitetura

```text
backend/    Python 3.12 + FastAPI + SQLAlchemy + SQLite
frontend/   React + TypeScript + Vite (operador e /projecao)
docs/       arquitetura, licenças e operação
data/       dados locais da igreja (criado na instalação; fora do Git)
```

Detalhes em [docs/arquitetura.md](docs/arquitetura.md).

## Licença

O código é distribuído sob a licença [MIT](LICENSE). Conteúdos de terceiros
continuam sujeitos às licenças e termos dos respectivos titulares; a Bíblia
Livre é CC BY 3.0 BR e exige crédito, exibido na projeção.
