# Changelog

## [0.4.1] — 2026-12-09

- Quando o serviço recusa uma configuração que a janela aceita (uma cópia mais
  antiga do `install.sh` em `~/.local` rodando no lugar do pacote), a janela diz
  isso e como resolver, em vez de só "serviço parado". Salvar pela janela, ou
  editar o arquivo com ela aberta, reinicia o serviço para ele ler o arquivo novo. O `install.sh`
  e o pacote avisam quando os dois estão instalados.
- Com o pacote instalado, o `./uninstall.sh` deixa ligado o serviço do pacote se o
  da cópia removida estava ligado.

## [0.4.0] — 2026-12-07

- Janela de configuração **Big MisteRdeck** (`big-misterdeck-gui`, GTK 4 e
  libadwaita), em pacote separado: mostra o deck com os 4 potenciômetros e os 12
  botões, acende cada controle tocado, edita todas as ações (aplicativo, comando,
  OBS, volume por programa), testa um botão na hora e aplica reiniciando o serviço.
  Grava no mesmo `config.toml` sem apagar comentários, recusa uma configuração
  inválida antes de gravar e nunca grava por cima de uma mudança feita num editor. Em português do Brasil e em inglês.
- Novas ações de botão do OBS: `obs_stream_start` / `obs_stream_stop` e
  `obs_record_start` / `obs_record_stop` (só começam ou só param; com a saída já
  nesse estado, não fazem nada), `obs_scene_up` / `obs_scene_down` (cena de cima ou
  de baixo na lista do OBS, dando a volta nas pontas), `obs_studio_transition`,
  `obs_source_visibility` (`source = "..."`, mostra ou esconde a fonte na cena no
  ar) e `obs_replay_buffer` (liga ou desliga o replay buffer). `--check` confere o
  nome das fontes de `obs_source_visibility`.
- Na janela, as ações do OBS que usam um nome (cena ou fonte) mostram ao mesmo
  tempo a lista do OBS aberto (cenas na ordem do OBS) e o campo para escrever o
  nome; "Ler de novo" busca a lista outra vez depois de abrir o OBS.
- `big-misterdeck` e `big-misterdeck-gui` rodam sempre o programa instalado, mesmo
  abertos numa pasta que tenha outro `bigmisterdeck/` dentro.
- `--check` e o serviço recusam `max_volume`, `step` e `rate_hz` que não sejam
  números inteiros, `invert` que não seja `true`/`false`, `match` que não seja texto
  ou esteja vazio e números MIDI fora de 0–127.
- Depois de um reset do hub USB, o deck às vezes volta na mesma porta sem o serviço
  perceber, e os controles param de responder. O serviço confere a assinatura MIDI a
  cada 3 segundos e se conecta de novo quando ela some. A janela se conecta de novo
  a cada mudança nos dispositivos de som.
- Sem `wpctl`, um botão de volume que não consegue ler o volume atual não passa mais
  do limite de `max_volume`.

## [0.3.0] — 2026-11-26

- Botões controlam o OBS direto, pela mesma conexão dos potenciômetros, sem
  obs-cmd e sem repetir a senha: `obs_scene` (`scene = "..."`), `obs_mute`
  (`source = "..."`), `obs_record`, `obs_record_pause`, `obs_stream`,
  `obs_virtual_camera` e `obs_replay_save`.
- Um botão do OBS tenta conectar na hora em que é apertado, mesmo logo depois de
  o OBS abrir.
- `--check` confere também o nome de cada cena.

## [0.2.0] — 2026-11-26

- Potenciômetros podem regular o volume de uma fonte de áudio do OBS Studio
  (`action = "obs_volume"`, `source = "..."`), pelo WebSocket que já vem no OBS 28+,
  na mesma escala do controle do mixer. Uma conexão só, sem programas extras; com o
  OBS fechado, o resto do deck continua funcionando e ele reconecta sozinho.
- `--check` confere a conexão com o OBS e o nome de cada fonte.
- Exemplos de botões para o OBS com o `obs-cmd`; o exemplo `obs --startstreaming`
  saiu, porque abria um segundo OBS em vez de comandar o que estava aberto.

## [0.1.0] — 2026-11-26

Primeira versão.

- 4 potenciômetros: volume geral, microfone e volume por programa (Spotify, navegador…).
- 12 botões: tocar/pausar, anterior, próxima, mudo, mudo do microfone, volume ±
  e comandos próprios.
- Lê o MIDI pelo sequenciador do ALSA: o OBS e outros programas continuam
  recebendo o deck ao mesmo tempo.
- Volta sozinho quando o deck é desconectado e ligado de novo.
- Serviço de usuário do systemd; instalação sem root.
