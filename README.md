# MUSIC STUDIO — Ambient, Relaxation & Instrumental Generator

Estúdio pessoal para Windows 10/11 que **sintetiza** música ambiental, instrumental e ruídos
(white / pink / brown) para relaxamento, meditação, concentração e sono, com biblioteca e player
integrados. Todo o áudio é gerado localmente — sem Internet, sem amostras de terceiros.

## Instalação rápida

1. Instale **Python 3.12, 3.13 ou 3.14** (https://www.python.org/downloads/windows/).
2. Faça duplo clique em **`install.bat`** — cria o ambiente `.venv` e instala PySide6, NumPy, SciPy e
   FFmpeg (via `imageio-ffmpeg`, binário incluído; não é necessário compilar nada).
3. Faça duplo clique em **`run.bat`** para abrir a aplicação.

Executável opcional: **`build_exe.bat`** → `dist\MusicStudio\MusicStudio.exe` (PyInstaller).

Verificação sem interface: `.venv\Scripts\python main.py --selftest` gera 8 s de cada ambiente
(MP3 + WAV) e valida duração, pico e nível.

## Como usar

**Criar**
1. Marque um ou vários **ambientes** (a mistura combina as camadas de todos). Passe o rato por cima
   de cada um para ver frequência base, andamento, reverb e camadas.
2. Escolha a **duração** (1–60 min ou personalizada até 240 min).
3. **Frequências**: *Automático* usa a frequência de cada ambiente; desative-o para escolher
   174 / 396 / 432 / 528 / 639 / 741 / 852 Hz (várias em simultâneo) ou um valor manual (20–2000 Hz).
4. Ajuste **volume de geração** e **intensidade** (densidade de eventos e peso das texturas naturais).
5. Escolha **MP3 128/192/256/320 kbps**, **44,1 ou 48 kHz** estéreo e, se quiser, **WAV** adicional.
6. **GERAR MÚSICA**. A geração corre em segundo plano com barra de progresso real e botão
   **Cancelar** (nenhum ficheiro parcial fica na pasta).

**Biblioteca** — lista os `.mp3`/`.wav` da pasta de destino (nome, ambientes, duração, data),
com pesquisa por nome/ambiente, reproduzir (duplo clique), renomear, eliminar e abrir a pasta.
Atualiza-se sozinha quando surgem ficheiros novos.

**Player** (sempre visível) — Play, Pause, Resume, Stop, anterior/seguinte, barra de progresso
(arrastável), tempo decorrido/total, volume, **Repetir faixa**, **Repetir todas** e **Contínuo**
(passa para a música seguinte da biblioteca). Reproduz automaticamente a música acabada de gerar
(opcional).

## Modos de foco, trabalho e treino

Dois grupos extra de ambientes (10 no total), todos sintetizados localmente — **não usam IA nem
serviços externos, por isso gerar não gasta tokens nem precisa de Internet**:

| Grupo | Ambientes |
|---|---|
| **Foco e Trabalho** | Concentração, Estudo e Leitura, Trabalho Produtivo (lo-fi), Foco Intenso (40 Hz), Criatividade, Lo-Fi Chill |
| **Treino e Energia** | Ginástica (house 126 BPM), Cardio / Corrida (techno 140 BPM), Hardcore (175 BPM, kick distorcido — volume alto), Energia Matinal (112 BPM) |

Novos motores de síntese: **bateria** de 16 passos (kits minimal, lo-fi com swing, house, techno,
power, hardcore), **linha de baixo** sincronizada com o andamento, e ruídos **azul, violeta e cinzento**.

**Batidas binaurais / isocrónicas (opcional, em qualquer mistura)** — grupo «Batidas binaurais»
no separador Criar: bandas Delta 2 Hz, Theta 6 Hz, Alpha 10 Hz, Beta 18 Hz, Gamma 40 Hz ou valor
personalizado (0,5–60 Hz). *Binaural* = frequências ligeiramente diferentes em cada ouvido
(**precisa de auscultadores**); *isocrónico* = pulsos de volume, funciona em colunas. É uma opção
criativa, sem efeito médico ou terapêutico comprovado.

Inspiração técnica (ideias, sem copiar código): [focusmusic](https://github.com/petrbrzek/focusmusic)
(camadas pad/arp/beat/textura, escalas e kits), [OpenBinauralBeats](https://github.com/anoopengineer/OpenBinauralBeats)
e [binaural-generator](https://github.com/ksylvan/binaural-generator) (bandas e ruídos coloridos) — todos MIT.
Os serviços de geração por IA na nuvem (ElevenLabs Music, each::sense, Suno) foram deliberadamente
**não** integrados: cobram por geração e exigem Internet.

## Arquitetura

| Ficheiro | Função |
|---|---|
| `main.py` | Arranque, tema, registo de erros, `--selftest` |
| `interface.py` | Janela PySide6, geração em thread, biblioteca, configurações |
| `focus_layers.py` | Camadas e ambientes de foco/treino: batida binaural, bateria, baixo |
| `music_generator.py` | Ambientes, camadas (pad, piano, synth, taças, ondas, chuva, vento, pássaros, ruídos), mistura e geração em streaming |
| `audio_engine.py` | Ruído colorido, filtros, reverberação por convolução, fades, limitador, FFmpeg/MP3, WAV |
| `player.py` | Player sobre Qt Multimedia (loop, lista contínua) |
| `library.py` | Biblioteca, índice de metadados, renomear/eliminar |
| `settings.py` | Preferências em `%APPDATA%\MusicStudio\settings.json` |

Motor de áudio: o áudio é renderizado em blocos de 10 s e enviado por *pipe* ao FFmpeg
(`libmp3lame`), por isso **60 minutos não ocupam memória** e o progresso é real. As fases são
contínuas entre blocos (sem cliques), as caudas de reverb e dos eventos atravessam os blocos, há
fade-in/out em cosseno, normalização medida nos primeiros 40 s, limitador suave e *dither* no
16 bits. As camadas «respiram» com modulações lentas e as raízes harmónicas mudam devagar, para
evitar repetições audíveis.

Registo de erros: `%APPDATA%\MusicStudio\music_studio.log`.

## Resolução de problemas

* **«FFmpeg não encontrado»** — execute `install.bat` de novo, ou indique o `ffmpeg.exe` em
  *Configurações*, ou coloque-o em `ffmpeg\ffmpeg.exe` junto da aplicação.
* **Sem som no player** — verifique o dispositivo de saída do Windows. O Qt traz os seus próprios
  descodificadores, por isso MP3 toca mesmo em edições «N» do Windows.
* **Não consigo renomear/eliminar** — a app larga o ficheiro automaticamente se for o que está a
  tocar; se outro programa o estiver a usar, feche-o.
* **Disco cheio** — a app avisa antes de começar (WAV 48 kHz ≈ 690 MB/hora).

## Nota sobre as frequências

As frequências (174, 396, 432, 528, 639, 741, 852 Hz…) são oferecidas como **opções criativas de
composição sonora**: servem de notas-raiz para pads, piano e taças. **Não se promete nem se
sugere qualquer efeito médico ou terapêutico.** Para problemas de sono ou saúde, consulte um
profissional.
