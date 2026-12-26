# pip!Synthesizer (pip_synth)

Sintetizador de voz estilo UTAU em Python (PySide6): várias faixas, piano roll, voicebanks em pasta ou
encriptados (`.chrvoice`) e projetos `.chrproject`. Usa por omissão o motor **PSOLA por frases** (próprio,
experimental); também pode usar um **resampler externo** compatível com UTAU, que o programa já não inclui.

## Vozes treinadas para o CeVIO
`hts_tool.bat` (ou `python hts_tool.py`) substitui o HtsToolGui.exe: põe uma voz treinada (.htsvoice, ex. dudu) dentro de um
.tsvoice original do CeVIO mantendo as árvores do CeVIO. Também em `python -m tsdevkit transplant` e no separador
«Transplantar (CeVIO)» do TSDevKit. Detalhes em `vendor/TSDevKit_docs/README.md`.

## Instalar e correr
    python -m pip install -r requirements.txt
    python tools/make_demo_voicebank.py demo_voicebank   # opcional: voicebank de teste (a e i o u)
    python main.py

## Interface
- **Splash screen** animada ao iniciar, só com as ondas sonoras e a barra de progresso (pode ser desligada
  em Definições). Não mostra a imagem do cantor; essa aparece no editor, ao lado do visor do transporte.
- **Abrir/importar MIDI e UST**: *Ficheiro → Abrir…* (Ctrl+O) abre `.chrproject`, `.mid`/`.midi` e `.ust` (UTAU) num
  projeto novo; *Importar MIDI / UST para este projeto…* (Ctrl+I) acrescenta faixas ao projeto aberto; também
  se pode arrastar o ficheiro para a janela. Cada faixa é uma só voz (acordes ficam com a nota mais aguda,
  sobreposições são cortadas); o canal de percussão é ignorado; letras de MIDI karaoke são aproveitadas.
- **Menu principal** (Ctrl+M volta a ele): o ecrã inicial tem três botões — *Inicializar espaço de trabalho*
  (cria um projeto novo), *Cantores* e *Ferramentas*. *Cantores* mostra os voicebanks em duas listas —
  «os nossos cantores» (os pré-instalados) e «os teus cantores» (instalados por terceiros) — com o painel
  *Informação* (autor, tipo, origem, imagem) e o botão *Adicionar cantor* (importar pasta de voicebank —
  UTAU ou DiffSinger — / .chrvoice, encriptar, cantor padrão). *Ferramentas* acolhe o devkit **SVS**,
  *Definições* (temas, idioma, splash, animações) e *Suplementos* (ficheiros `.pipsynth` da pasta `ext/`,
  ver abaixo). Por baixo dos botões fica *Projetos recentes*; no rodapé, *Licença* e *O que há de novo*.
- **Editor**: barra de transporte com visor LCD (tempo, compasso, BPM, fórmula, snap) e retrato
  do cantor; **faixas** à esquerda (nome, M/S, volume; duplo-clique ou botão direito para
  propriedades: cor, cantor, volume, pan) com as *partes* de cada faixa ao longo do tempo;
  **piano roll** por baixo (linhas coloridas por nota; as outras faixas aparecem em «fantasma»).
- Cada faixa tem o seu próprio cantor; mute/solo/volume/pan entram na mistura estéreo.
- **Género** (timbre): nas propriedades da faixa (F2) o controlo «Género» muda a voz para **grave (−)** ou
  **agudo (+)** em semitons, sem desafinar — funciona nos motores WORLD e DiffSinger e no resampler externo
  (flag `g` do UTAU); em PSOLA, HTS e NNSVS não tem efeito.
- **Temas**: Noite, Claro, Sakura, Ciano e Clássico (cinza + laranja), também em *Ver → Tema*.
- **Idioma**: português e inglês, em *Definições → Idioma* ou *Ver → Idioma*. A mudança aplica-se ao
  reiniciar (o programa oferece reiniciar logo). Para acrescentar um idioma, copie `core/i18n_en.py`
  (`{texto em português: tradução}`), registe-o em `core/i18n.py` e corra `python tools/check_i18n.py`.
- Os ícones (menu, transporte, cadeados) são desenhados em vetor na cor do tema; não há emojis.

**Novidades**: a janela «O que há de novo nesta atualização?» abre sozinha uma vez por versão e pode ser
reaberta em *Ajuda → O que há de novo* ou no botão *O que há de novo?* no rodapé do menu inicial. Para a próxima
versão, edite `releases()` em `ui/whatsnew.py` (e `VERSION` em `ui/splash.py`).

Atalhos: Espaço (play/stop), Ctrl+N/O/S, Ctrl+Shift+S, Ctrl+Shift+E (exportar WAV), Ctrl+T (nova
faixa), F2 (propriedades da faixa), Ctrl+L (inserir letra), Ctrl+E (motor), Ctrl+Z (desfazer).

**Piano roll – ferramentas e seleção**
- **Pincel** (B): clique cria uma nota, arrastar estica-a. **Selecionar** (V): clique numa nota, ou arraste uma
  área vazia para apanhar várias. Os botões estão por cima do piano roll.
- **Linhas de pitch**: botão no topo (ao lado de *Timing dos fonemas*) que desenha a curva de afinação da
  faixa **por cima das notas** — só aparece quando o botão está ligado; a barra por baixo do piano roll
  continua a servir para desenhar à mão.
- **Converter VCV para CV**: botão no topo que muda o phonemizer do projeto inteiro para CV e remove os
  prefixos VCV das letras, fonemas à mão e dicionário (`- ka` / `a ka` passam a `ka`). Pode ser desfeito
  com Ctrl+Z.
- Ctrl/Shift+clique soma ou tira notas da seleção; arrastar move o grupo todo (início e altura);
  arrastar a ponta direita estica todas. Esc limpa a seleção; Delete ou botão direito apaga.
- Ctrl+A seleciona tudo, Ctrl+C / Ctrl+X / Ctrl+V copiam, cortam e colam (também no menu *Editar*, e entre faixas).
  Cola no marcador verde de início (clique na régua); se já houver as mesmas notas aí, cola logo a seguir.
- ↑ / ↓ sobem e descem as notas selecionadas um semitom; com Shift, uma oitava.

Primeiros passos: *Cantores* → importar a pasta do voicebank → *Definir como cantor padrão* →
*Novo projeto* → clicar/arrastar na grelha para criar notas, duplo-clique para a letra → Espaço.

## Voicebank (pasta)
`wavs` + `config.ini` (ou `oto.ini`). Linhas no formato UTAU:

    ficheiro.wav=alias,offset,consonant,cutoff,preutterance,overlap

e, opcionalmente, metadados no topo:

    [Voicebank]
    name=Nome
    author=Autor
    description=Texto
    engine=psola_phrase

`engine=` é opcional e **impõe o motor de síntese**: se o cantor o tiver, o programa renderiza
sempre com esse resampler (`psola_phrase`, `psola_note`, `world_phrase`, `world_note`,
`external`), a escolha da aba Motor fica bloqueada (Ctrl+E) e a barra de topo indica
«(imposto pelo cantor)». Sem `engine=` (ou com um valor vazio/desconhecido) quem abre a
música escolhe livremente. Nas faixas de fala (TALK VOICE) o motor imposto só se aplica se
for PSOLA; caso contrário usa-se o PSOLA por frases, o motor dedicado da fala.
O PSOLA DevKit escreve esta linha na página «Banco».

Também são lidos `character.txt` (name=) e `image.png`/`icon.png` (retrato).
Codificações aceites: UTF-8, Shift-JIS, CP1252.

## .chrvoice
Pasta → zip → AES-256-GCM (chave via scrypt). Cabeçalho (nome/autor/descrição) em claro mas
autenticado; o conteúdo é desencriptado só em memória (não há opção de desencriptar para uma pasta). Com palavra-passe é seguro; sem ela é
usada uma chave embutida (apenas ofuscação).
Os ficheiros `.chrvoice` colocados na pasta `voices/` do projeto aparecem automaticamente em
*Cantores*. O `build_exe.bat` copia esses ficheiros para `voices/` ao lado do executável; não copia
os outros ficheiros dessa pasta.

## .chrproject
JSON com `tempo`, `beats_per_bar`, `singer_name`, `singer_path` e `notes`
(`start`/`length` em beats, `pitch` MIDI, `lyric`).

## Suplementos (.pipsynth)
Pasta **`ext/` ao lado do programa** (ao lado do `pip_synth.exe` no executável; o `build_exe.bat`
cria-a em `dist\pip_synth\ext` com um `LEIA-ME.txt`, e o programa também a cria sozinha no
arranque se faltar). Cada `.pipsynth` é um zip compactado e encriptado com AES-256-GCM,
como o `.chrvoice`, com o cabeçalho em claro (a lista só lê cabeçalhos, nada é desencriptado) e uma
assinatura HMAC-SHA256 que o programa valida — ficheiros alterados ou não oficiais ficam marcados e
não podem ser ativados. O separador *Suplementos* (em *Ferramentas*) lista-os e ativa/desativa um a um.

O `extconfig.txt` dentro do pacote diz o que é:

    type = vocal | theme | sound | lang
    id = autor.id
    name = Nome visível
    author =
    version = 1.0
    description =
    require_code = yes        # opcional: exige o código do comprador

- `vocal` – voicebank: materializa-se em `~/.pip_synth/ext_data/<id>.chrvoice` (nada em claro no
  disco que já não esteja encriptado) e entra em *Cantores*; desativar tira-o da lista e apaga-o.
  A pasta pode levar os wavs soltos (wavs + config.ini) **ou um `.chrvoice` já empacotado** ao
  lado do `extconfig.txt` — nos dois casos a voz carrega (o `.chrvoice` é aberto por dentro).
- `theme` – tema novo (ficheiro `theme.json`), aparece em *Definições → Tema* e em *Ver → Tema*.
- `sound` – `sound=resampler` com `file=resampler.exe` (motor extra na aba Motor, com as opções do
  resampler externo) ou `sound=vocoder` com `vocoder=<nome>` (extrai para `~/.pip_synth/vocoders/<nome>/`,
  onde o DiffSinger procura vocoders).
- `lang` – phonemizer novo: `base = cv|direct|vcv|cvvc` mais `aliases.txt` (`letra = alias`), que
  reescreve as letras antes de chamar o phonemizador base.

Estado em `~/.pip_synth/ext_state.json` (ativos) e `~/.pip_synth/licenses.json` (códigos).
Os suplementos que falharem ao ativar ficam na lista com o erro e este é lançado no log
(`%USERPROFILE%\\.pip_synth\\crash.log`). Os `.pipsynth` que puser em `ext\` na raiz do projeto
são copiados para `dist\pip_synth\ext` no build.

### Criar suplementos: `ext_pack_tool.py`
Ferramenta à parte (não faz parte do programa), com interface gráfica e linha de comandos:

    python ext_pack_tool.py                                     # interface gráfica
    python ext_pack_tool.py novo meu_pacote --type vocal        # pasta modelo + extconfig.txt
    python ext_pack_tool.py empacotar meu_pacote -o meu_pacote.pipsynth
    python ext_pack_tool.py empacotar meu_pacote --exigir-codigo --code ABCD-EFGH-JKLM-NPQR
    python ext_pack_tool.py ler meu_pacote.pipsynth --code ABCD-EFGH-JKLM-NPQR
    python ext_pack_tool.py codigo                             # gera um código de licença

O pacote recebe a assinatura HMAC no cabeçalho e, com `require_code = yes`, os HMAC dos códigos
aceites (`keycheck`); o comprador escreve o código em *Suplementos → Introduzir código de licença…*
e o programa passa a deixar ativar. A pasta de origem tem de ter o `extconfig.txt` (a ferramenta
cria um modelo). Três exemplos já vêm em `ext\` no repositório (`EXEMPLOS.txt`).

## NNSVS / ENUNU
São aceites os dois formatos: pastas NNSVS já preparadas para inferência (`qst.hed` e
`timelag_model.pth`) e bancos ENUNU originais. Nestes últimos, o programa lê o `enuconfig.yaml`,
os checkpoints (`latest.pth`) e os scalers do banco, e prepara um adaptador temporário para o NNSVS.
Não precisa de `oto.ini` nem de WAVs; as letras usam a tabela indicada em `table_path`. O suporte
opcional é instalado pelo `iniciar.bat`.

## DiffSinger (experimental)
Importe uma pasta DiffSinger no formato do OpenUtau (com `dsconfig.yaml`, `phonemes.txt/json`, `acoustic.onnx`; opcional `dsdict.yaml`) em *Cantores → Importar pasta*. O programa reconhece-a como «DiffSinger (ONNX)» e, nas faixas com esse cantor, ignora o phonemizer/resampler UTAU: letras → fonemas (phonemizer **japonês**: dsdict, hiragana/katakana/romaji, ん, っ, ー = prolongar, R = pausa) → durações → f0 (nota + portamento + vibrato + curva de pitch desenhada) → modelo acústico → vocoder NSF-HiFiGAN (ONNX).
O vocoder tem de ter o **mesmo nome** que o voicebank pede em `dsconfig.yaml` (`vocoder:`); cada voicebank só soa bem com o vocoder com que foi treinado (use `tools/diagnose_diffsinger.py` para ver qual está a ser usado). Só na falta dele se recorre a `nsf_hifigan`. O vocoder é procurado em `<voicebank>/dsvocoder/<nome>`, `<voicebank>/<nome>`, na pasta ao lado, ou em `~/.pip_synth/vocoders/<nome>` (precisa de `vocoder.yaml` ou `config.json` com sample_rate/hop_size). Requer `onnxruntime` e `pyyaml` (`pip install -r requirements.txt`; para GPU use `onnxruntime-directml`). Opções no projeto (`engine`): `ds_steps` (20) e `ds_speedup` (10).

**Modelos de variância (experimental).** Se o voicebank trouxer as pastas `dsdur/`, `dspitch/` e/ou `dsvariance/` (cada uma com `dsconfig.yaml`, `linguistic.onnx` e `dur.onnx`/`pitch.onnx`/`variance.onnx`), a app usa-os antes do modelo acústico:
- **Duração** (`dsdur`): decide quanto duram as consoantes de entrada e como se reparte o corpo da sílaba. A vogal continua a começar no início da nota.
- **Pitch** (`dspitch`): substitui a curva base (nota + portamento) por uma curva expressiva; o vibrato e a curva desenhada somam-se por cima.
- **Parâmetros** (`dsvariance`): prevê energia, respiração, voicing e tensão, que passam ao modelo acústico (se ele tiver essas entradas).
Opções no projeto (`engine`): `ds_variance` (interruptor geral; desligado = comportamento sem variância), `ds_var_dur`, `ds_var_pitch`, `ds_var_params` (todas ligadas por omissão) e `ds_pitch_expr` (100 %); estão na aba Motor. Cada modelo usa o seu próprio `phonemes` e embeddings de speaker. Se um modelo falhar (fonema em falta, entrada desconhecida, saída com tamanho errado) a síntese continua sem ele e o motivo fica registado em `~/.pip_synth/diffsinger.log` (e na consola, se houver). `tools/diagnose_diffsinger.py` mostra as entradas e saídas dos modelos de variância. As previsões ficam em memória, e a cache de frases inclui durações, f0 e parâmetros.

### Renderização por partes e em segundo plano
- **Playback por lotes:** ao reproduzir uma faixa de canto, o programa renderiza 20 notas de cada vez
  e começa o áudio assim que o primeiro lote fica pronto; os lotes seguintes são acrescentados durante a reprodução.
- **Por frases:** o DiffSinger renderiza uma frase de cada vez (corte em pausas ≥ 0,6 s; frases com mais de ~14 s são cortadas na primeira pausa curta). Cada frase fica em `~/.pip_synth/cache` assim que está pronta, com uma chave que inclui fonemas, durações, f0, modelos, passos/speedup, speaker e língua. Por isso só as frases **alteradas** voltam a ser calculadas, e frases idênticas (um refrão repetido) são calculadas uma só vez.
- **Play a meio:** ao tocar a partir de um compasso, as frases que acabam antes desse ponto não são renderizadas.
- **Automático, em segundo plano:** 1,5 s depois de parares de editar, o programa enche as caches sozinho (frases DiffSinger e notas do resampler externo), com prioridade baixa e começando pelo que está à frente do cursor. Se editares outra vez, o trabalho desatualizado é cancelado no fim da frase/nota em curso. Ao carregar em play só falta o que ainda não estava pronto. O estado aparece no canto da barra de estado e erros em segundo plano nunca abrem janelas. Desliga-se na aba Motor («Renderizar sozinho em segundo plano»). Precisa da cache ligada.

## Edição de pitch
A barra «Pitch» por baixo do piano roll desenha a curva de afinação da faixa atual (±300 cêntimos, relativa à nota): botão esquerdo = pincel, direito = borracha, «Limpar» apaga tudo; Ctrl+Z desfaz. A curva é guardada no projeto. Funciona no motor PSOLA (somada ao portamento/vibrato) e no resampler externo (enviada como pitch bend UTAU, 1 ponto por 1/96 de tempo).

## Convenção do cutoff (oto.ini)
Como no UTAU: `cutoff > 0` = distância (ms) ao **fim** do wav; `cutoff < 0` = **comprimento** (ms) da zona útil a
partir do offset; `0` = até ao fim. Ao usar o resampler externo, a consoante vai sempre com o valor do oto e,
quando a nota anterior é curta, o encurtamento é feito pela *velocity* (como o UTAU) em vez de alterar a consoante.

## Cache e velocidade (resampler externo, se o usar)
As notas são renderizadas em paralelo (um resampler.exe por núcleo, até 8) e cada nota fica guardada em
`~/.pip_synth/cache`. Ao carregar em play só as notas novas ou alteradas voltam ao resampler; o resto vem do disco.
A chave da cache inclui o resampler, o wav de origem, o pitch, a duração, o oto, as flags e o tempo, por isso
alterar qualquer um deles renderiza só o que mudou. Voicebanks encriptados (.chrvoice) nunca usam a cache em disco. Limite de 1 GB (apaga o menos usado). Em *Editar* e em
*Definições / Motor (Ctrl+E)* há «Abrir pasta da cache» e «Limpar cache».

## Aba «Motor» (phonemizer e resampler)
O áudio é gerado em dois passos que pode trocar a qualquer momento (ficam guardados no `.chrproject`):

**Phonemizer** – converte a letra de cada nota em amostras do voicebank
- *CV (romaji ↔ kana)*: uma amostra por nota; aceita «ka», «か», «カ» e variantes (shi/si, chi/ti…).
- *Direto*: alias = letra tal como escrita.
- *VCV*: «a ka» (vogal anterior + CV), «- ka» no início de frase.
- *CVVC*: CV + amostra VC («a k») antes da consoante seguinte; «a R»/«a -» no fim.
- Prefixo/sufixo de alias para bancos multi-pitch (ex.: « A3»).

**Resampler** – gera o áudio. Por omissão é o *PSOLA por frases* (motor próprio, só numpy/scipy), ainda
experimental e instável.
- *Externo (compatível UTAU)*: chama um .exe no protocolo UTAU para cada nota. O programa não inclui nenhum:
  indique o caminho do seu, ou ponha um `resampler.exe` na pasta `resampler/` (entra no `.exe` do PyInstaller
  se existir quando o gerar).
  Não tem curvas de pitch: o portamento e o vibrato do programa não se aplicam. Só corre em Windows
  (em Linux/macOS usa «wine»).
- *PSOLA por frases* (experimental): usa períodos reais da gravação (TD-PSOLA), por isso o timbre
  soa natural. As notas ligadas partilham a mesma curva de pitch e as mesmas marcas, com portamento
  contínuo (transição em «S»), crossfade em fase, vibrato opcional e «humanização» (variação natural de pitch).
  *Igualar volume entre amostras* (0–1, por omissão 0,7) aproxima o volume de cada amostra do volume típico
  do banco, para não haver saltos de nível entre notas gravadas com intensidades diferentes.
  Vogais longas são esticadas percorrendo o miolo da amostra para a frente e para trás.
- *PSOLA nota a nota* (experimental): modo clássico com crossfade de áudio.
- *WORLD por frases* e *WORLD nota a nota* (`pyworld`, opcional): motor à parte do PSOLA (`core/world_engine.py`).
  O WORLD é um vocoder: analisa cada amostra em pitch, envelope espectral e aperiodicidade e volta a sintetizá-la
  com o pitch pedido, por isso o timbre aguenta saltos grandes de pitch, e permite deslocar formantes e mexer na
  respiração. Soa mais «de vocoder» do que o PSOLA. No modo por frases as notas ligadas partilham a mesma curva de
  pitch e o espectro passa de uma nota para a outra por interpolação (sem crossfade de áudio); no modo nota a nota
  há crossfade de áudio. O portamento, vibrato, humanização, volume e «juntar notas» do grupo *Transições e
  naturalidade* valem para o PSOLA e para o WORLD. O grupo *WORLD* tem o que é só deste motor:
  - *Análise do pitch*: «Rápido» (por omissão) usa o YIN do programa refinado pelo StoneMask; *DIO + StoneMask*;
    *Harvest* (o mais preciso, mas a primeira renderização é bem mais lenta). A análise de cada amostra fica em
    memória e só se faz uma vez por sessão.
  - *Respiração* (0–200 %, 100 = original): escala a aperiodicidade só nas frames com voz.
  - *Formantes* (±12 semitons): desloca o timbre sem mudar o pitch.
  Sem o `pyworld` instalado, os motores WORLD aparecem desativados na lista. Projetos antigos que usavam o motor
  WORLD voltam a abrir com ele (se o `pyworld` faltar, o render avisa e basta escolher outro motor).
- Limite do PSOLA: dá o melhor resultado quando o pitch pedido está perto do pitch em que a
  amostra foi gravada (até ~±5 semitons); para tons muito diferentes use amostras multi-pitch
  (sufixo de alias).

**Motor imposto pelo cantor.** Se o voicebank trouxer `engine=` no `config.ini` (ou no
cabeçalho do `.chrvoice`), a escolha de resampler do projeto é ignorada: o programa
renderiza **sempre** com esse motor, o campo *Resampler* da aba fica desativado com o aviso
«O cantor da faixa impõe o motor …» e a barra de topo passa a mostrar
«(imposto pelo cantor)». Trocar de cantor troca o motor imposto e a escolha continua
bloqueada. Os restantes campos da aba (phonemizer, transições, WORLD, cache…) continuam
livres. Ver também *Voicebank (pasta)*, em cima.

Para adicionar um phonemizer/resampler próprio, crie uma classe em `core/phonemizers.py` ou
`core/resamplers.py` e registe-a em `PHONEMIZERS` / `RESAMPLERS`; aparece automaticamente na aba.

## Diagnóstico
    python tools/diagnose_voicebank.py "pasta_do_voicebank"
Mostra, por alias, quanta voz/pitch foi detetada nas amostras.

    python tools/selftest.py
Sintetiza um voicebank de teste com o motor PSOLA (e com os motores WORLD, se o `pyworld` estiver instalado) e
verifica se o pitch de saída corresponde às notas.

    python tools/check_i18n.py
Confere se todos os textos da interface têm tradução em inglês.

    python tools/ustx_to_chrproject.py projeto.ustx
Converte um projeto do OpenUtau (precisa de `pip install pyyaml`).

    python tools/make_ext_folder.py
Cria a pasta dos suplementos (`dist\pip_synth\ext`, com `LEIA-ME.txt`) e copia para lá os
`.pipsynth` de `ext\` — é o passo que o `build_exe.bat` corre depois de compilar.

## Windows: abrir e criar .exe
- **`iniciar.bat`** – duplo-clique: instala o que faltar (`requirements.txt`, o `pyworld` para o motor WORLD e,
  se faltar, o suporte NNSVS) e abre o programa.
- **`instalar_world.bat`** – instala o `pyworld` (chamado pelo `iniciar.bat` e pelo `build_exe.bat`). Tenta primeiro uma
  versão já compilada; se não houver para o seu Python, instala o compilador C++ da Microsoft (Build Tools) e compila.
  O `pyworld` fica fora do `requirements.txt` de propósito: se a compilação falhar, não deve estragar a instalação do
  resto. Se falhar, o programa abre na mesma sem o WORLD e não volta a insistir sozinho; para tentar outra vez:
  `instalar_world.bat force`.
- **`build_exe.bat`** – duplo-clique: gera `dist\pip_synth\pip_synth.exe` (PyInstaller, pasta completa; distribua a pasta inteira).
  Instala o `pyworld` antes de compilar, por isso o WORLD já vai dentro do `.exe`. No fim cria
  `dist\pip_synth\ext\` — a pasta dos suplementos (`.pipsynth`), ao lado do exe, como o programa
  espera (os exemplos de `ext\` vão lá dentro; ver *Suplementos (.pipsynth)*).
- Erros inesperados ficam em `%USERPROFILE%\.pip_synth\crash.log` e aparecem numa caixa de diálogo.
