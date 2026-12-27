# Spotify, letras e licenças

Este documento resume limites que afetam o desenho do projeto. Ele não é
aconselhamento jurídico; cada igreja deve conferir os termos vigentes e suas
licenças de execução pública, letras e traduções.

## Spotify

- A API oficial permite, conforme escopos e termos, ler biblioteca/playlists e
  controlar reprodução de contas elegíveis. O Web Playback SDK oficial cria um
  dispositivo de reprodução no navegador do operador (aqui, “CultoNaTela”),
  exigindo conta Premium e os escopos `streaming`, `user-read-email` e
  `user-read-private`; para isso o access token de curta duração é entregue
  ao navegador local do operador, e o refresh token permanece no servidor
  local.
- A API oficial não entrega as letras exibidas no aplicativo do Spotify.
- A política de desenvolvedores restringe integrar conteúdo do Spotify com
  letras de outro serviço, sincronizar gravações com mídia visual e analisar o
  conteúdo do Spotify.
- Uso não comercial, por si só, não remove essas restrições.

Portanto, este repositório:

- não baixa, captura, grava, redistribui nem analisa áudio do Spotify;
- mantém a integração Spotify separada da projeção sincronizada;
- exige credenciais próprias de cada instalação;
- não deve publicar uma experiência combinada Spotify + letras sincronizadas de
  terceiros sem autorização específica e revisão dos termos vigentes.

## Letras

Letras são obras protegidas. A busca em fontes externas deve respeitar os termos
da fonte, registrar origem/confiança e permitir remoção. Não versione letras
coletadas no repositório.

## Bíblia

Traduções modernas geralmente são licenciadas. Baixe somente versões cuja
licença permita o uso pretendido, registre crédito e não embuta textos
protegidos no código-fonte. O catálogo inicial referencia Bíblia Livre
(CC BY 3.0 BR) e Almeida 1911 (domínio público).
