# Big MisteRdeck

Transforma o **[MisteRdeck](https://www.printables.com/model/134529-misterdeck)**
(stream deck caseiro com Pro Micro, 12 botões e 4 potenciômetros) em **controle de
volume e botões de mídia no Linux**, sem Windows e sem Deej.

🇬🇧 [Read in English](README.en.md)

| Controle | Padrão |
| --- | --- |
| Potenciômetro 1 | volume geral |
| Potenciômetro 2 | microfone |
| Potenciômetro 3 | volume do Spotify |
| Potenciômetro 4 | volume do navegador (Firefox, Chrome, Brave…) |
| Botões 1–5 | tocar/pausar · anterior · próxima · mudo · mudo do microfone |
| Botões 6–12 | livres: volume ±, ou qualquer comando seu |

Tudo muda pela janela **Big MisteRdeck**, no menu de aplicativos, ou num arquivo de
configuração, inclusive levar potenciômetros e botões para o **OBS Studio**: volume
das fontes de áudio, troca de cena, gravar e transmitir (veja [OBS Studio](#obs-studio)).

## Instalar

**Como pacote** (Arch, BigLinux, Manjaro), pelo PKGBUILD em `pkgbuild/`:

```bash
git clone https://github.com/ruscher/big-misterdeck.git
cd big-misterdeck/pkgbuild
makepkg -si
systemctl --user enable --now big-misterdeck     # inicia com a sua sessão
```

Saem dois pacotes: o serviço (`big-misterdeck`) e a janela de configuração
(`big-misterdeck-gui`, com GTK 4.16 e libadwaita 1.7 ou mais novos). O serviço
funciona sem a janela.

**Só para o seu usuário**, sem root e em qualquer distribuição:

```bash
git clone https://github.com/ruscher/big-misterdeck.git
cd big-misterdeck
./install.sh        # instala em ~/.local e inicia com a sessão
```

Precisa de Python 3.11+, `alsa-utils` (`aseqdump`), `pactl` (PipeWire ou
PulseAudio) ou `wpctl`, e `playerctl` para os botões de mídia. O `install.sh`
diz o que falta e o comando para instalar na sua distribuição. A janela entra junto
quando GTK 4.16, libadwaita 1.7 (ou mais novos), PyGObject, tomlkit e o gettext estão
instalados.

Para atualizar o pacote, rode `git pull` e `makepkg -si` de novo em `pkgbuild/`.

Para remover: `sudo pacman -R big-misterdeck-gui big-misterdeck` (os dois pacotes),
`sudo pacman -R big-misterdeck` (só o serviço instalado) ou `./uninstall.sh` (a
configuração fica; `--purge` apaga tudo). Se os dois estiverem instalados, vale a
cópia do `install.sh`, em `~/.local`, e ela não muda quando o pacote é atualizado:
para voltar ao pacote, rode `./uninstall.sh`.

## Usar

| Para… | Comando |
| --- | --- |
| escolher o que cada botão e potenciômetro faz | **Big MisteRdeck** no menu, ou `big-misterdeck-gui` |
| conferir se está tudo certo | `big-misterdeck --check` |
| ver o que cada botão e potenciômetro manda | `big-misterdeck --listen` |
| criar o arquivo de configuração comentado | `big-misterdeck --write-config` |
| aplicar a configuração depois de editar o arquivo | `systemctl --user restart big-misterdeck` |
| ver o que o serviço está fazendo | `journalctl --user -u big-misterdeck -f` |

## Configurar

`~/.config/big-misterdeck/config.toml`. Só o que você escreve muda; o resto fica
no padrão.

A janela grava neste mesmo arquivo, sem apagar os seus comentários, e reinicia o
serviço para aplicar. Se você mudou o arquivo num editor com a janela aberta, ela
lê de novo em vez de gravar por cima. Ela confere a configuração antes de gravar, então um valor
inválido nunca chega ao arquivo. Se o arquivo já tiver um erro, a janela mostra qual
e pode recomeçar do padrão, guardando antes uma cópia (`config.toml.broken-…`).

```toml
[knobs.18]                 # potenciômetro 3: Spotify -> VLC e mpv
action = "app_volume"
apps = "vlc|mpv"

[buttons.6]                # botão 6: abrir o site do BigLinux
action = "command"
run = ["xdg-open", "https://www.biglinux.com.br"]

[buttons.7]
action = "volume_up"
```

| Potenciômetros | Botões |
| --- | --- |
| `volume`, `microphone`, `app_volume` (com `apps`), `obs_volume` (com `source`), `none` | `play_pause`, `next`, `previous`, `stop`, `mute`, `mute_microphone`, `volume_up`, `volume_down`, `command` (com `run`), as ações do [OBS](#obs-studio), `none` |

Comandos rodam sem shell (`run` é uma lista), então nada do que chega do deck vira
um comando inventado.

## OBS Studio

Primeiro ligue o servidor do OBS: *Ferramentas → Configurações do servidor
WebSocket → Ativar servidor WebSocket*. Não precisa de mais nada: com o OBS neste
computador, o Big MisteRdeck lê a porta e a senha nas configurações do próprio OBS.

**Potenciômetros** regulam o volume de uma fonte de áudio, na mesma escala do
controle do mixer (o potenciômetro e o controle na tela ficam na mesma posição).
**Botões** trocam de cena, gravam, transmitem e mutam fontes:

```toml
[knobs.18]
action = "obs_volume"
source = "Mic/Aux"           # o nome exato da fonte no mixer do OBS

[buttons.6]
action = "obs_record"        # grava / para

[buttons.7]
action = "obs_mute"
source = "Mic/Aux"           # muta / desmuta a fonte só no OBS

[buttons.8]
action = "obs_scene"
scene = "Câmera"             # o nome exato da cena
```

| Ação | O que faz |
| --- | --- |
| `obs_volume` (potenciômetro, com `source`) | volume de uma fonte de áudio |
| `obs_scene` (com `scene`) | troca para a cena |
| `obs_scene_up` · `obs_scene_down` | cena de cima · de baixo na lista do OBS (dá a volta nas pontas) |
| `obs_studio_transition` | no modo estúdio, passa a prévia para o ar |
| `obs_mute` (com `source`) | muta / desmuta uma fonte de áudio |
| `obs_source_visibility` (com `source`) | mostra / esconde a fonte na cena que está no ar |
| `obs_stream` | começa / para a transmissão (um toque já entra ao vivo) |
| `obs_stream_start` · `obs_stream_stop` | só começa · só para a transmissão |
| `obs_record` · `obs_record_pause` | grava / para · pausa / continua a gravação |
| `obs_record_start` · `obs_record_stop` | só começa · só para a gravação |
| `obs_virtual_camera` | liga / desliga a câmera virtual |
| `obs_replay_buffer` · `obs_replay_save` | liga / desliga o replay buffer · salva o replay |

Na janela, as ações que usam uma cena ou fonte mostram a lista do OBS aberto (as
cenas na mesma ordem do OBS) e um campo para escrever o nome. Com o OBS fechado só o
campo aparece; depois de abrir o OBS, **Ler de novo** busca a lista.

`big-misterdeck --check` confere a conexão e o nome de cada cena e fonte. Com o OBS
fechado, os outros controles continuam funcionando: os potenciômetros esperam o OBS
abrir, e um botão do OBS tenta conectar na hora em que é apertado.

**OBS em outro computador** (ou senha diferente da salva no OBS): passe o endereço
ao serviço com `systemctl --user edit big-misterdeck`,

```ini
[Service]
Environment=OBS_WEBSOCKET_URL=obsws://192.168.0.10:4455/SUA_SENHA
```

e depois `systemctl --user restart big-misterdeck`. No terminal, para o `--check`,
use `export OBS_WEBSOCKET_URL=...` antes.

Para algo que essas ações não cobrem, um botão `command` pode rodar o
[obs-cmd](https://github.com/grigio/obs-cmd), que também lê `OBS_WEBSOCKET_URL`
(sem ela, ele tenta a senha `secret`).

## Como funciona

- O deck aparece no Linux como um dispositivo **MIDI** ("Arduino Leonardo"): os
  botões mandam as notas 1–12 e os potenciômetros, os *controllers* 16–19.
- O Big MisteRdeck lê pelo **sequenciador do ALSA**, que é compartilhado: o OBS, um
  DAW ou o `aseqdump` continuam recebendo os mesmos eventos.
- Uma volta inteira de potenciômetro manda ~90 eventos. Cada potenciômetro aplica só
  o valor mais recente, no máximo 25 vezes por segundo, e a posição final nunca se
  perde.
- Se o deck for desconectado ou reiniciado, o serviço espera ele voltar e continua.
  Depois de um reset do hub USB o deck pode voltar na mesma porta sem aviso: o
  serviço confere a cada 3 segundos se ainda recebe os eventos e se conecta de novo.
- A janela não tem canal próprio com o serviço: acende os controles lendo o mesmo
  sequenciador, grava o arquivo de configuração e reinicia o serviço pelo systemd.

## Problemas

- **`--check` diz "deck not found"**: confira `lsusb`. Se o deck não aparece, troque
  o cabo (muitos cabos USB-C só carregam) e ligue direto numa porta do computador,
  sem hub.
- **O deck parou de responder e a janela diz que o serviço recusa a configuração**:
  uma cópia mais antiga do `install.sh`, em `~/.local`, roda no lugar do pacote e
  não conhece as ações novas. Rode `./uninstall.sh` (a configuração fica) e depois
  `systemctl --user enable --now big-misterdeck`.
- **Os potenciômetros vão ao contrário**: `invert = true` em `[behaviour]`.
- **O volume vai além de 100%**: `max_volume` em `[behaviour]` (padrão 100).
- **O potenciômetro do OBS não faz nada**: `journalctl --user -u big-misterdeck`
  diz o motivo (OBS fechado, servidor WebSocket desligado, senha errada ou fonte com
  outro nome). `big-misterdeck --check` testa tudo de uma vez.
- **A janela não lista as cenas do OBS**: o OBS está fechado ou o servidor WebSocket
  dele está desligado. Abra o OBS e toque em **Ler de novo**, ou escreva o nome exato.

## Licença

GPL-3.0-or-later. O MisteRdeck (hardware e modelo 3D) é de MisteR_ofcl; este
projeto só cuida do lado do Linux.
