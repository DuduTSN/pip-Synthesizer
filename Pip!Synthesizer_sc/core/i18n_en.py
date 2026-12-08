"""Tradução para inglês: {texto em português: texto em inglês}. Ver core/i18n.py."""

EN = {
    "Consoante máxima:": "Maximum consonant:",
    "Duração das consoantes:": "Consonant length:",
    "As consoantes da nota seguinte começam antes dela e encurtam a vogal anterior; isto limita quanto, para notas curtas e rápidas não ficarem cortadas.": "The next note's consonants start before it and shorten the previous vowel; this limits by how much, so short, fast notes are not clipped.",
    "Vogal no início da nota (consoante antes da nota)": "Vowel on the note start (consonant before the note)",
    "Vogal mínima:": "Minimum vowel:",
    "desligado": "off",
    "Se o modelo der à vogal menos tempo do que isto, a consoante cede-lhe tempo (a nota não muda de duração). Ajuda em notas curtas e rápidas.": "If the model gives a vowel less time than this, the consonant gives up some of its own (the note keeps its length). Helps with short, fast notes.",
    "O UST tem mudanças de andamento: as notas foram ajustadas ao andamento inicial ({t} BPM) mantendo a duração real.": "The UST has tempo changes: notes were adjusted to the initial tempo ({t} BPM), keeping their real duration.",
    "Timing dos fonemas": "Phoneme timing",
    "arraste a ponta da consonante": "drag the consonant's edge",
    "Mostrar e editar o timing das consoantes e vogais (P)": "Show and edit consonant and vowel timing (P)",
    "DiffSinger (ONNX, experimental)": "DiffSinger (ONNX, experimental)",
    "Entrada desconhecida no modelo acústico: «{n}». Entradas: {all}": "Unknown input in the acoustic model: “{n}”. Inputs: {all}",
    "Falta o pacote PyYAML (pip install pyyaml) para ler voicebanks DiffSinger.": "The PyYAML package is missing (pip install pyyaml); it is needed to read DiffSinger voicebanks.",
    "Falta o pacote onnxruntime (pip install onnxruntime) para usar DiffSinger.": "The onnxruntime package is missing (pip install onnxruntime); it is needed to use DiffSinger.",
    "O modelo não tem o símbolo de silêncio SP.": "The model has no SP (silence) symbol.",
    "O modelo não tem o fonema «{p}» (verifique o dicionário e o phonemes.txt).": "The model has no phoneme «{p}» (check the dictionary and phonemes.txt).",
    "O voicebank DiffSinger não tem o modelo acústico (acoustic.onnx).": "The DiffSinger voicebank has no acoustic model (acoustic.onnx).",
    "O voicebank DiffSinger não tem phonemes.txt/json.": "The DiffSinger voicebank has no phonemes.txt/json.",
    "Vocoder não encontrado. Ponha a pasta «{n}» (NSF-HiFiGAN) junto do voicebank, em «dsvocoder», ou em {u}.": "Vocoder not found. Put the “{n}” folder (NSF-HiFiGAN) next to the voicebank, in “dsvocoder”, or in {u}.",
    "Limpar": "Clear",
    "Pitch (cêntimos)": "Pitch (cents)",
    "Limpar pitch da faixa": "Clear track pitch",
    "a carregar imagem…": "loading image…",
    # ---------------------------------------------------------------- cache de renderização
    "Cache de renderização": "Render cache",
    "Guardar notas em cache (só renderiza o que mudou)": "Cache rendered notes (only re-render what changed)",
    "Resamplers em paralelo:": "Parallel resamplers:",
    "automático": "automatic",
    "Abrir pasta da cache": "Open cache folder",
    "Limpar cache": "Clear cache",
    "Apagar todas as notas guardadas em cache? A próxima reprodução vai renderizar tudo outra vez.": "Delete all cached notes? The next playback will render everything again.",
    "Cache: {n} notas • {size}  ({path})": "Cache: {n} notes • {size}  ({path})",
    # ---------------------------------------------------------------- boas-vindas / importação MIDI, UST e USTx
    "Bem-vindo ao": "Welcome to",
    "Cria, edita e dá voz às tuas músicas. • v{v}": "Create, edit and give a voice to your songs. • v{v}",
    "Importar MIDI / UST para este projeto…": "Import MIDI / UST into this project…",  # legado
    "Importar MIDI / UST / USTx para este projeto…": "Import MIDI / UST / USTx into this project…",
    "Importar MIDI / UST": "Import MIDI / UST",  # legado
    "Importar MIDI / UST / USTx": "Import MIDI / UST / USTx",
    "Todos os suportados": "All supported",
    "Abrir": "Open",
    "Importação": "Import",
    "Erro ao importar": "Import error",
    "{n} notas importadas.": "{n} notes imported.",
    "Ficheiro MIDI incompleto.": "Incomplete MIDI file.",
    "Não é um ficheiro MIDI válido.": "Not a valid MIDI file.",
    "MIDI com tempo SMPTE não é suportado.": "SMPTE-timed MIDI is not supported.",
    "O MIDI tem mudanças de tempo; só o primeiro tempo é usado.": "The MIDI has tempo changes; only the first tempo is used.",
    "O MIDI não tem notas utilizáveis.": "The MIDI has no usable notes.",
    "{n} notas sobrepostas/acordes foram simplificados (cada faixa é uma só voz).": "{n} overlapping notes/chords were simplified (each track is a single voice).",
    "O canal de percussão (10) foi ignorado.": "The percussion channel (10) was ignored.",
    "{n} notas fora do alcance foram movidas de oitava.": "{n} out-of-range notes were moved by octave.",
    "Não é um ficheiro UST válido.": "Not a valid UST file.",
    "O UST não tem notas.": "The UST has no notes.",
    "Não é um ficheiro USTx válido.": "Not a valid USTx file.",
    "O USTx tem {n} mudanças de tempo; só o primeiro tempo é usado.": "The USTx has {n} tempo changes; only the first tempo is used.",
    "O USTx não tem notas utilizáveis.": "The USTx has no usable notes.",
    "{n} notas «+» (prolongamento) foram fundidas na nota anterior.": "{n} “+” (sustain) notes were merged into the previous note.",
    "Falta o PyYAML para importar .ustx. Instale com: pip install pyyaml": "PyYAML is required to import .ustx. Install with: pip install pyyaml",
    "Formato não suportado: {ext}": "Unsupported format: {ext}",
    # ---------------------------------------------------------------- arranque / erros
    "A iniciar…": "Starting…",
    "A carregar motor de síntese…": "Loading synthesis engine…",
    "A carregar cantores…": "Loading singers…",
    "A preparar a interface…": "Preparing the interface…",
    "Pronto!": "Ready!",
    "pip!Synthesizer – erro": "pip!Synthesizer – error",
    "Ocorreu um erro inesperado.\nDetalhes gravados em:\n": "An unexpected error occurred.\nDetails saved to:\n",
    "Falta instalar dependências ou há um erro de importação.\n\nCorra «iniciar.bat» (instala tudo) ou veja:\n":
        "Dependencies are missing or there is an import error.\n\nRun “iniciar.bat” (installs everything) or see:\n",

    # ---------------------------------------------------------------- menus
    "&Ficheiro": "&File",
    "Menu principal": "Main menu",
    "Novo projeto": "New project",
    "Abrir…": "Open…",
    "Abrir recente": "Open recent",
    "(vazio)": "(empty)",
    "Guardar": "Save",
    "Guardar como…": "Save as…",
    "Exportar WAV…": "Export WAV…",
    "Sair": "Quit",
    "&Editar": "&Edit",
    "Desfazer": "Undo",
    "Inserir letra…": "Insert lyrics…",
    "Motor de síntese (phonemizer / resampler)…": "Synthesis engine (phonemizer / resampler)…",
    "&Faixa": "&Track",
    "Nova faixa": "New track",
    "Propriedades da faixa…": "Track properties…",
    "Duplicar faixa": "Duplicate track",
    "Remover faixa": "Remove track",
    "&Reprodução": "&Playback",
    "Reproduzir / parar": "Play / stop",
    "Voltar ao início": "Back to start",
    "Renderizar sozinho em segundo plano (o play fica quase instantâneo)": "Render automatically in the background (makes play almost instant)",
    "● A renderizar em segundo plano… {pct}%": "● Rendering in the background… {pct}%",
    "✓ Renderização pronta": "✓ Rendering ready",
    "⚠ A renderização em segundo plano falhou (carregue em play para ver o erro)": "⚠ Background rendering failed (press play to see the error)",
    "Esta parte ainda está a renderizar! Espera!": "This part is still rendering! Please wait!",
    "● Esta parte ainda está a renderizar! Espera!": "● This part is still rendering! Please wait!",
    "● Esta parte ainda está a renderizar! Espera! ({pct}%)": "● This part is still rendering! Please wait! ({pct}%)",
    "BPM: escreve um valor (30–300) e prime Enter, ou usa a roda do rato / setas": "BPM: type a value (30–300) and press Enter, or use the mouse wheel / arrow keys",
    "&Ver": "&View",
    "Tema": "Theme",
    "Idioma": "Language",
    "&Ajuda": "&Help",
    "Sobre o {app}": "About {app}",
    "Versão {v}": "Version {v}",
    "Novo visual": "New look",
    "Cantores NNSVS sem ruído e mais rápidos": "NNSVS singers: no noise and faster",
    "O render dos cantores NNSVS deixou de ter o ruído da difusão e passou a correr o modelo acústico com o ONNX Runtime, muito mais rápido em CPU. O ruído que o modelo gera nas pausas (restos inicial, final e gaps longos) é abafado, como no N-Editor, sem apagar as respirações. Na aba Motor, a nova opção «Passos da difusão do mgc:» define a qualidade do espetro: 5 = leggeri (como o N-Editor, ~20× mais rápido), 0 = qualidade máxima (todos os passos); e «Aceleração aplicada a:» escolhe o que acelerar na aperiodicidade (bap).": "NNSVS rendering no longer has the diffusion noise and now runs the acoustic model with ONNX Runtime, much faster on CPU. The noise the model generates in rests (leading, trailing and long gaps) is muted, like N-Editor, without removing breaths. In the Engine tab, the new “MGC diffusion steps:” option sets the spectrum quality: 5 = light (like N-Editor, ~20× faster), 0 = maximum quality (all steps); and “Speedup applied to:” chooses what to speed up in the aperiodicity (bap).",
    "Retrato do cantor à sua maneira": "Singer portrait your way",
    "Primeira versão oficial": "First official version",
    "Somatório das novidades": "Summary of everything new",
    "A Pip!Synthesizer chega à versão 1.0, a primeira versão oficial: um editor de voz ao estilo Vocaloid com piano roll, transporte, várias faixas, curva de pitch, dicionário de fonemas, controlo de sílabas e suporte aos motores UTAU (HTS), DiffSinger e NNSVS/ENUNU — com temas, idioma e retrato do cantor personalizáveis.": "Pip!Synthesizer reaches version 1.0, the first official release: a Vocaloid-style voice editor with piano roll, transport, multiple tracks, pitch curve, phoneme dictionary, syllable control and support for the UTAU (HTS), DiffSinger and NNSVS/ENUNU engines — with customizable themes, language and singer portrait.",
    "0.5 — curva de pitch e voicebanks DiffSinger (experimental). 0.7 — suporte NNSVS/ENUNU com controlo dos passos de difusão, núcleos/threads e instalação automática. 0.8 — fonemas e sílabas à mão, dicionário do projeto e duração de consonante. 0.9 — novo visual azul, editor reorganizado e ferramenta borracha. 1.0 — render NNSVS sem ruído (pausas abafadas, como o N-Editor), mais rápido (ONNX + passos de difusão leves) e retrato do cantor sobre o piano roll com opacidade ajustável.": "0.5 — pitch curve and DiffSinger voicebanks (experimental). 0.7 — NNSVS/ENUNU support with diffusion step control, cores/threads and automatic installation. 0.8 — hand-typed phonemes and syllables, project dictionary and consonant duration. 0.9 — new blue look, reorganized editor and eraser tool. 1.0 — noise-free NNSVS rendering (rests muted, like N-Editor), faster (ONNX + light diffusion steps) and a singer portrait over the piano roll with adjustable opacity.",
    "Nas Definições há o grupo «Retrato do cantor»: o retrato pode ficar sobre o piano roll, com opacidade ajustável, ou no painel lateral como antes. Com uma portrait PNG transparente, por trás fica a cor do tema.": "Settings now has a “Singer portrait” group: the portrait can sit over the piano roll, with adjustable opacity, or in the side panel as before. With a transparent PNG portrait, the theme color appears behind it.",
    "Retrato do cantor": "Singer portrait",
    "Sobre o piano roll": "Over the piano roll",
    "Painel lateral": "Side panel",
    "Opacidade:": "Opacity:",
    "Com uma portrait PNG transparente, por trás aparece a cor do tema.": "With a transparent PNG portrait, the theme color appears behind it.",
    "Editor reorganizado": "Reorganised editor",
    "Ferramenta Borracha": "Eraser tool",
    "O programa tem um novo desenho em azul, com o tema Verde como alternativa (em Definições). Há um novo ecrã de arranque, uma nova janela «Sobre» e os logótipos novos.":
        "The program has a new blue look, with the Green theme as an alternative (in Settings). There is a new start-up screen, a new “About” window and the new logos.",
    "As ferramentas (pincel, borracha e selecionar) ficaram na barra de topo, ao lado de uma caixa com o motor e a versão. O retrato do cantor (portrait.png da pasta do voicebank) passou para a coluna da direita.":
        "The tools (brush, eraser and select) are now in the top bar, next to a box showing the engine and version. The singer's portrait (portrait.png from the voicebank folder) moved to the right-hand column.",
    "Nova ferramenta Borracha (tecla E): clique ou arraste sobre as notas para as apagar.":
        "New Eraser tool (E key): click or drag over notes to erase them.",
    "Motor: {e}": "Engine: {e}",
    "Versão: {v}": "Version: {v}",
    "Borracha": "Eraser",
    "Borracha (E): clique ou arraste para apagar notas": "Eraser (E): click or drag to erase notes",
    "Usar modelos de variância (duração, pitch e parâmetros)":
        "Use variance models (duration, pitch and parameters)",
    "Entrada desconhecida no modelo de variância «{s}»: «{n}». Entradas: {all}":
        "Unknown input in the variance model “{s}”: “{n}”. Inputs: {all}",
    "Expressividade do pitch:":
        "Pitch expressiveness:",
    "Modelo de duração: {e}":
        "Duration model: {e}",
    "Modelo de pitch: {e}":
        "Pitch model: {e}",
    "Modelo de variância: {e}":
        "Variance model: {e}",
    "Modelos de variância (experimental)":
        "Variance models (experimental)",
    "Modelos de variância: só têm efeito em voicebanks com as pastas dsdur, dspitch e dsvariance. Se um modelo falhar, a síntese continua sem ele.":
        "Variance models only take effect on voicebanks with the dsdur, dspitch and dsvariance folders. If a model fails, synthesis carries on without it.",
    "O modelo acústico gera {a} bandas mel, mas o vocoder «{v}» espera {b}. Use o vocoder com que o voicebank foi treinado (dsconfig: «{n}»).":
        "The acoustic model produces {a} mel bins, but the vocoder “{v}” expects {b}. Use the vocoder the voicebank was trained with (dsconfig: “{n}”).",
    "O modelo de duração devolveu {a} valores, esperava {b}.":
        "The duration model returned {a} values, expected {b}.",
    "O modelo de pitch devolveu {a} frames, esperava {b}.":
        "The pitch model returned {a} frames, expected {b}.",
    "O modelo de variância não devolveu nenhum parâmetro reconhecido.":
        "The variance model returned no recognised parameter.",
    "O modelo de variância «{s}» não conhece todos os fonemas desta letra.":
        "The variance model “{s}” does not know all the phonemes of this lyric.",
    "O voicebank pede o vocoder «{a}», que não foi encontrado; foi usado «{b}» e o som pode sair distorcido.":
        "The voicebank asks for the vocoder “{a}”, which was not found; “{b}” was used and the sound may come out distorted.",
    "Os voicebanks DiffSinger com as pastas dsdur, dspitch e dsvariance passam a usar os modelos de duração, de pitch e de energia/respiração/voicing/tensão. Cada um liga-se ou desliga-se na aba Motor, e se um modelo falhar a síntese continua sem ele.":
        "DiffSinger voicebanks with the dsdur, dspitch and dsvariance folders now use the duration, pitch and energy/breathiness/voicing/tension models. Each one can be switched on or off in the Engine tab, and if a model fails synthesis carries on without it.",
    "Prever durações (modelo de duração)":
        "Predict durations (duration model)",
    "Prever energia, respiração, voicing e tensão (modelo de variância)":
        "Predict energy, breathiness, voicing and tension (variance model)",
    "Prever pitch (modelo de pitch)":
        "Predict pitch (pitch model)",
    "duração":
        "duration",
    "parâmetros":
        "parameters",
    "pitch":
        "pitch",
    "variância ({k})":
        "variance ({k})",
    "não instalado":
        "not installed",
    "Formato {f}":
        "Format {f}",
    "Informação de licença":
        "License information",
    "O pip!Synthesizer usa os componentes de terceiros abaixo, cada um com a sua própria licença. Consulte a licença de cada pacote para os termos completos.":
        "pip!Synthesizer uses the third-party components below, each under its own license. See each package's license for the full terms.",
    "Se usar um resampler externo, é um programa à parte: aplica-se a licença do respetivo autor.":
        "If you use an external resampler, it is a separate program: its author's license applies.",
    "OK":
        "OK",
    "Versões dos módulos:":
        "Module versions:",
    "Criado por": "Created by",
    "O que há de &novo…":
        "&What's new…",
    "O que há de novo?":
        "What's new?",
    "O que há de novo nesta atualização?":
        "What's new in this update?",
    "O que há de novo na v{v}":
        "What's new in v{v}",
    "Fechar":
        "Close",
    "Edição de pitch":
        "Pitch editing",
    "A barra «Pitch» por baixo do piano roll deixa desenhar a curva de afinação da faixa: botão esquerdo = pincel, botão direito = borracha, «Limpar» apaga tudo e Ctrl+Z desfaz. A curva é guardada no projeto.":
        "The “Pitch” bar below the piano roll lets you draw the track's pitch curve: left button = brush, right button = eraser, “Clear” wipes it all and Ctrl+Z undoes. The curve is saved in the project.",
    "Voicebanks DiffSinger (experimental)":
        "DiffSinger voicebanks (experimental)",
    "Já se podem importar cantores DiffSinger no formato do OpenUtau (modelos ONNX com vocoder NSF-HiFiGAN). Por agora só há phonemizer japonês, e o suporte ainda é experimental: pode haver erros e a renderização é mais lenta do que com um voicebank normal.":
        "You can now import DiffSinger singers in the OpenUtau format (ONNX models with the NSF-HiFiGAN vocoder). For now there is only a Japanese phonemizer, and support is still experimental: there may be bugs and rendering is slower than with a regular voicebank.",
    "Importar pasta":
        "Import folder",
    "O botão «Importar pasta…» já não diz «UTAU», porque aceita vários tipos de voicebank (UTAU e DiffSinger).":
        "The “Import folder…” button no longer says “UTAU”, because it accepts several kinds of voicebank (UTAU and DiffSinger).",
    "Um sintetizador de voz criado com Python, com resampler externo ou motor PSOLA experimental, voicebanks em pasta ou encriptados (.chrvoice) e projetos .chrproject.":
        "A voice synthesizer made with Python, with an external resampler or an experimental PSOLA engine, voicebanks as folders or encrypted (.chrvoice) and .chrproject projects.",

    # ---------------------------------------------------------------- idioma
    "O idioma muda ao reiniciar o programa.": "The language changes when the program restarts.",
    "Reiniciar agora": "Restart now",
    "Mais tarde": "Later",

    # ---------------------------------------------------------------- temas
    "Azul": "Blue",
    "Verde": "Green",
    "Claro": "Light",
    "Sakura": "Sakura",
    "Ciano": "Cyan",
    "Clássico (cinza + laranja)": "Classic (grey + orange)",

    # ---------------------------------------------------------------- menu principal (home)
    "Início": "Home",
    "Projetos": "Projects",
    "Cantores": "Singers",
    "Definições": "Settings",
    "Abrir projeto…": "Open project…",
    "Gerir cantores": "Manage singers",
    "Continuar a editar": "Continue editing",
    "Projetos recentes": "Recent projects",
    "Novo": "New",
    "Procurar…": "Browse…",
    "Abrir selecionado": "Open selected",
    "Remover da lista": "Remove from list",
    "(não encontrado)": "(not found)",
    "Geral": "General",
    "Mostrar splash screen ao iniciar": "Show splash screen on startup",
    "Animações (banner e transições)": "Animations (banner and transitions)",
    "Cantor padrão para novos projetos e faixas: {name}": "Default singer for new projects and tracks: {name}",
    "Definir como cantor padrão": "Set as default singer",

    # ---------------------------------------------------------------- projetos / diálogos
    "Alterações por guardar": "Unsaved changes",
    "Guardar o projeto atual?": "Save the current project?",
    "Abrir projeto": "Open project",
    "Guardar projeto": "Save project",
    "Erro ao abrir": "Error opening project",
    "Erro ao guardar": "Error saving project",
    "Exportar WAV": "Export WAV",
    "Inserir letra": "Insert lyrics",
    "Sílabas separadas por espaço (uma por nota da faixa, por ordem):":
        "Syllables separated by spaces (one per note in the track, in order):",
    "Motor de síntese (phonemizer / resampler)": "Synthesis engine (phonemizer / resampler)",
    "Cantor padrão: {name}": "Default singer: {name}",
    "Cantor não encontrado": "Singer not found",
    "Não encontro:\n{path}": "Cannot find:\n{path}",
    "Palavra-passe": "Password",
    "Palavra-passe de «{name}»:": "Password for “{name}”:",
    "A carregar «{name}»…": "Loading “{name}”…",
    "Não foi possível abrir o cantor": "Could not open the singer",
    "Não há notas audíveis (faixas vazias ou silenciadas).": "There are no audible notes (empty or muted tracks).",
    "Sem cantor": "No singer",
    "Atribua um cantor a uma faixa (duplo-clique na faixa → Cantor).":
        "Assign a singer to a track (double-click the track → Singer).",
    "A sintetizar…": "Synthesizing…",
    "Erro na síntese": "Synthesis error",
    "Sem alias no voicebank": "Not in the voicebank",
    "Áudio vazio": "Empty audio",
    "A síntese devolveu silêncio. Verifique se as letras das notas existem como alias no voicebank (aba Cantores).":
        "The synthesis returned silence. Check that the note lyrics exist as aliases in the voicebank "
        "(Singers tab).",
    "Sem saída de áudio": "No audio output",
    "O sistema não tem nenhum dispositivo de saída de áudio ativo.": "The system has no active audio output device.",

    # ---------------------------------------------------------------- editor / faixas
    "Pincel: clique/arraste cria e estica notas • Selecionar: clique ou arraste uma área • Ctrl/Shift+clique: somar à seleção • ↑/↓: sobe/desce (Shift = oitava) • duplo-clique: letra • botão direito: apagar • Ctrl+roda: zoom • clique na régua: ponto de início":
        "Brush: click/drag creates and stretches notes • Select: click or drag an area • "
        "Ctrl/Shift+click: add to selection • ↑/↓: raise/lower (Shift = octave) • "
        "double-click: lyric • right-click: delete • Ctrl+wheel: zoom • click the ruler: start point",
    "Pincel": "Brush",
    "Selecionar": "Select",
    "Pincel (B): criar e esticar notas": "Brush (B): create and stretch notes",
    "Selecionar (V): clicar ou arrastar uma área": "Select (V): click or drag an area",
    "Selecionar tudo": "Select all",
    "Copiar": "Copy",
    "Cortar": "Cut",
    "Colar": "Paste",
    "Faixas": "Tracks",
    "FAIXAS": "TRACKS",
    "(cópia)": "(copy)",
    "O projeto tem de ter pelo menos uma faixa.": "The project must have at least one track.",
    "Remover «{name}» e as suas notas?": "Remove “{name}” and its notes?",
    "Faixa 1": "Track 1",
    "Faixa {n}": "Track {n}",
    "Sem título": "Untitled",
    "sem cantor": "no singer",
    "Silenciar faixa": "Mute track",
    "Solo": "Solo",
    "Volume": "Volume",
    "Sílaba / alias:": "Syllable / alias:",
    "Propriedades da faixa": "Track properties",
    "(nenhum)": "(none)",
    "Nome:": "Name:",
    "Cor:": "Colour:",
    "Cantor:": "Singer:",
    "Volume:": "Volume:",
    "Pan:": "Pan:",
    "Cor da faixa": "Track colour",
    "centro": "centre",
    "E": "L",
    "D": "R",

    # ---------------------------------------------------------------- transporte
    "Reproduzir / parar (Espaço)": "Play / stop (Space)",
    "Parar": "Stop",
    "TEMPO": "TIME",
    "COMPASSO": "BAR",
    "FÓRMULA": "METER",

    # ---------------------------------------------------------------- cantores
    "Usar este cantor": "Use this singer",
    "Importar pasta…": "Import folder…",
    "Importar .chrvoice…": "Import .chrvoice…",
    "Encriptar pasta → .chrvoice…": "Encrypt folder → .chrvoice…",
    "Definir imagem do personagem…": "Set character image…",
    "Remover imagem escolhida": "Remove chosen image",
    "(não foi possível ler)": "(could not be read)",
    "Nenhum cantor": "No singers",
    "Importe uma pasta de voicebank (wavs + config.ini) ou um ficheiro .chrvoice.":
        "Import a voicebank folder (wavs + config.ini) or a .chrvoice file.",
    "Encriptado com palavra-passe": "Encrypted with password",
    "Encriptado (.chrvoice)": "Encrypted (.chrvoice)",
    "Pasta aberta": "Open folder",
    "Autor: {author}\nTipo: {kind}\n{desc}\n\n{path}": "Author: {author}\nType: {kind}\n{desc}\n\n{path}",
    "sem imagem": "no image",
    "Imagem do personagem": "Character image",
    "Imagens": "Images",
    "Pasta do voicebank": "Voicebank folder",
    "Abrir .chrvoice": "Open .chrvoice",
    "Palavra-passe (deixe vazio para usar a chave embutida,\nque apenas ofusca os ficheiros):":
        "Password (leave empty to use the built-in key,\nwhich only obfuscates the files):",
    "Repita a palavra-passe:": "Repeat the password:",
    "As palavras-passe não coincidem.": "The passwords do not match.",
    "Erro": "Error",
    "Encriptar": "Encrypt",
    "Selecione um cantor que seja uma pasta.": "Select a singer that is a folder.",
    "Guardar .chrvoice": "Save .chrvoice",
    "A encriptar…": "Encrypting…",
    "Não é um ficheiro .chrvoice válido.": "Not a valid .chrvoice file.",
    "Versão do .chrvoice mais recente do que este programa.": "The .chrvoice file is newer than this program.",
    "Este cantor requer palavra-passe.": "This singer requires a password.",
    "Palavra-passe errada ou ficheiro corrompido.": "Wrong password or corrupted file.",
    "Não é um ficheiro .chrproject válido.": "Not a valid .chrproject file.",
    "Projeto criado por uma versão mais recente.": "Project created by a newer version.",
    "Sem nome": "Unnamed",

    # ---------------------------------------------------------------- motor de síntese
    "Motores": "Engines",
    "Phonemizer:": "Phonemizer:",
    "Resampler:": "Resampler:",
    "Aliases do voicebank": "Voicebank aliases",
    "Prefixo:": "Prefix:",
    "Sufixo:": "Suffix:",
    "ex.: «- » ou vazio": "e.g. “- ” or empty",
    "ex.: « A3» (bancos multi-pitch)": "e.g. “ A3” (multi-pitch banks)",
    "Transições e naturalidade": "Transitions and naturalness",
    "Portamento entre notas:": "Portamento between notes:",
    "Juntar notas com intervalo até:": "Join notes with a gap of up to:",
    "Humanização (0 = estável, 1 = viva):": "Humanization (0 = steady, 1 = lively):",
    "Vibrato – profundidade:": "Vibrato – depth:",
    "Vibrato – velocidade:": "Vibrato – rate:",
    "Vibrato – atraso:": "Vibrato – delay:",
    "O speaker «{n}» não existe. Disponíveis: {all}": "Speaker “{n}” does not exist. Available: {all}",
    "O modelo é multi-speaker mas não encontrei os ficheiros .emb (lista «speakers» do dsconfig.yaml).":
        "The model is multi-speaker but no .emb files were found (“speakers” list in dsconfig.yaml).",
    "O embedding do speaker tem {a} valores, o modelo espera {b}.":
        "The speaker embedding has {a} values, the model expects {b}.",
    "vazio = primeiro speaker; ex.: ana:0.7, rui:0.3": "empty = first speaker; e.g. ana:0.7, rui:0.3",
    "vazio = automática; ex.: en, ja": "empty = automatic; e.g. en, ja",
    "Speaker (mistura):": "Speaker (mix):",
    "Língua:": "Language:",
    "Passos de difusão:": "Diffusion steps:",
    "Aceleração (speedup):": "Speedup:",
    "Igualar volume entre amostras (0 = desligado):": "Match volume between samples (0 = off):",
    "O vibrato só existe no modo «por frases». Profundidade 0 = desligado.":
        "Vibrato only exists in “by phrases” mode. Depth 0 = off.",
    "Resampler externo": "External resampler",
    "Programa:": "Program:",
    "ex.: g-5 B30": "e.g. g-5 B30",
    "vazio = usar o resampler.exe da pasta «resampler»":
        "empty = use the resampler.exe in the “resampler” folder",
    "caminho do resampler (.exe)": "path to the resampler (.exe)",
    "Programas": "Programs",
    "Todos": "All",
    "Resampler externo não encontrado. Defina o caminho em Motor de síntese (Ctrl+E) ou ponha o resampler.exe na pasta «resampler».":
        "External resampler not found. Set the path in Synthesis engine (Ctrl+E) or put resampler.exe "
        "in the “resampler” folder.",
    "O resampler não gerou áudio para «{alias}» (código {code}). {out}":
        "The resampler produced no audio for “{alias}” (code {code}). {out}",

    # phonemizers
    "CV (com conversão romaji ↔ kana)": "CV (with romaji ↔ kana conversion)",
    "Uma amostra por nota. Aceita a letra em romaji ou hiragana/katakana e tenta as grafias alternativas (shi/si, chi/ti, tsu/tu, fu/hu, ji/zi…). Suporta prefixo/sufixo de alias (ex.: ' A3').":
        "One sample per note. Accepts the lyric in romaji or hiragana/katakana and tries alternative "
        "spellings (shi/si, chi/ti, tsu/tu, fu/hu, ji/zi…). Supports alias prefix/suffix (e.g. ' A3').",
    "Direto (alias = letra)": "Direct (alias = lyric)",
    "Usa a letra exatamente como alias do voicebank. Bom para bancos com aliases personalizados ou quando quer controlo total.":
        "Uses the lyric exactly as the voicebank alias. Good for banks with custom aliases or when you "
        "want full control.",
    "VCV (japonês: «a ka», «- ka»)": "VCV (Japanese: “a ka”, “- ka”)",
    "Para bancos VCV: usa «vogal_anterior + CV» quando há nota anterior ligada, «- CV» no início de frase, e CV simples como alternativa.":
        "For VCV banks: uses “previous_vowel + CV” when there is a connected previous note, “- CV” at "
        "the start of a phrase, and plain CV as a fallback.",
    "CVVC («ka» + «a k»)": "CVVC (“ka” + “a k”)",
    "CV em cada nota mais uma amostra VC («vogal consoante») no fim da nota, antes da consoante seguinte. No fim de frase usa «a R» / «a -» se existir.":
        "CV on each note plus a VC sample (“vowel consonant”) at the end of the note, before the next "
        "consonant. At the end of a phrase it uses “a R” / “a -” if present.",

    # resamplers
    "Resampler externo (compatível UTAU)": "External resampler (UTAU-compatible)",
    "Chama um .exe de resampler no protocolo UTAU para cada nota e junta o resultado com crossfade. O programa não inclui nenhum: indique o caminho do seu ou ponha um resampler.exe na pasta «resampler». As notas são processadas em paralelo e guardadas em cache: só as notas novas ou alteradas voltam a ser renderizadas. A curva de pitch desenhada é enviada como pitch bend; o portamento e o vibrato automáticos do programa não se aplicam. Em Linux/macOS usa «wine» para .exe.":
        "Calls a resampler .exe using the UTAU protocol for each note and joins the results with a crossfade. The program does not include one: give the path to yours or put a resampler.exe in the “resampler” folder. Notes are processed in parallel and cached: only new or changed notes are rendered again. The drawn pitch curve is sent as pitch bend; the program's automatic portamento and vibrato do not apply. On Linux/macOS it uses “wine” for .exe.",
    "PSOLA por frases (experimental)": "PSOLA by phrases (experimental)",
    "Motor próprio, ainda instável: usa períodos reais da gravação (TD-PSOLA). As notas ligadas partilham a mesma curva de pitch e as mesmas marcas, com portamento contínuo, crossfade em fase e vogais longas esticadas sem repetir sempre o mesmo ciclo. Suporta vibrato e «humanização».":
        "Built-in engine, still unstable: uses real periods from the recording (TD-PSOLA). Connected "
        "notes share the same pitch curve and marks, with continuous portamento, in-phase crossfade and "
        "long vowels stretched without always repeating the same cycle. Supports vibrato and "
        "“humanization”.",
    "PSOLA nota a nota (experimental)": "PSOLA note by note (experimental)",
    "Sintetiza cada amostra separadamente (TD-PSOLA) e junta com crossfade de áudio, como o UTAU. Mais simples e previsível, mas as transições são menos suaves do que no modo «por frases».":
        "Synthesizes each sample separately (TD-PSOLA) and joins them with an audio crossfade, like "
        "UTAU. Simpler and more predictable, but transitions are less smooth than in “by phrases” mode.",
    'Suporte NNSVS / ENUNU': 'NNSVS / ENUNU support',
    'Já se podem usar cantores treinados no ENUNU Training Kit (pastas com qst.hed e os modelos .pth). O programa converte as notas em labels HTS, prevê tempos e acústica e usa o vocoder do modelo (World, Parallel WaveGAN ou Wavehax).': 'Singers trained with the ENUNU Training Kit (folders with qst.hed and the .pth models) can now be used. The program converts the notes to HTS labels, predicts timing and acoustics, and uses the model’s vocoder (World, Parallel WaveGAN or Wavehax).',
    'Controlo dos passos de render': 'Render step control',
    'Na aba Motor, o grupo «NNSVS / ENUNU» tem a aceleração dos passos de difusão: quanto maior, menos passos e mais rápido o render, com um pouco menos de qualidade.': 'In the Engine tab, the “NNSVS / ENUNU” group has the diffusion step speed-up: the higher it is, the fewer steps and the faster the render, at slightly lower quality.',
    'Núcleos e threads': 'Cores and threads',
    'Pode escolher quantos núcleos do processador o NNSVS usa, quantas threads de cálculo e quantas frases são renderizadas ao mesmo tempo (cada uma com a sua cópia do modelo, o que gasta mais memória).': 'You can choose how many processor cores NNSVS uses, how many compute threads, and how many phrases are rendered at the same time (each with its own copy of the model, which uses more memory).',
    'Instalação automática': 'Automatic installation',
    'O iniciar.bat e o build_exe.bat instalam sozinhos as dependências do NNSVS, incluindo o compilador C++, o Wavehax e o fork do nnsvs necessário, e o .exe já as leva lá dentro.': 'iniciar.bat and build_exe.bat install the NNSVS dependencies by themselves, including the C++ compiler, Wavehax and the required nnsvs fork, and the .exe already bundles them.',
    '1 (todos os passos)': '1 (all steps)',
    'todos': 'all',
    'Só para cantores NNSVS/ENUNU. Mais aceleração = menos passos de difusão = render mais rápido (e um pouco menos de qualidade). As frases em paralelo usam mais memória.': 'Only for NNSVS/ENUNU singers. More speed-up = fewer diffusion steps = faster render (and slightly lower quality). Parallel phrases use more memory.',
    'Aceleração dos passos (difusão):': 'Step speed-up (diffusion):',
    'Aceleração aplicada a:': 'Speedup applied to:',
    'bap (aperiodicidade, recomendado)': 'bap (aperiodicity, recommended)',
    'mgc e bap (mais rápido)': 'mgc and bap (fastest)',
    'mgc (espetro)': 'mgc (spectrum)',
    'Passos da difusão do mgc:': 'MGC diffusion steps:',
    '5 = leggeri (como o N-Editor, ~20× mais rápido); 0 = qualidade máxima (todos os passos do DDPM, mais lento). Só afeta o espetro (mgc), não a aperiodicidade.': '5 = light (like N-Editor, ~20× faster); 0 = maximum quality (all DDPM steps, slower). Only affects the spectrum (mgc), not the aperiodicity.',
    '0 (todos os passos)': '0 (all steps)',
    'Núcleos do processador:': 'Processor cores:',
    'Threads de cálculo:': 'Compute threads:',
    'Frases em paralelo:': 'Phrases in parallel:',
    'Style shift:': 'Style shift:',
    'Controlo de fonemas e sílabas': 'Phoneme and syllable control',
    'Duplo clique numa nota abre agora a sílaba, os fonemas à mão (ex.: «k a») e a duração da consonante. Funciona em todos os motores: aliases UTAU, fonemas DiffSinger e fonemas NNSVS/HTS.': 'Double-clicking a note now opens the syllable, hand-written phonemes (e.g. “k a”) and the consonant length. It works in every engine: UTAU aliases, DiffSinger phonemes and NNSVS/HTS phonemes.',
    'Dicionário do projeto': 'Project dictionary',
    'A aba Motor tem um dicionário «letra = fonemas» que troca os fonemas dessa letra em todas as notas, como nos dicionários do OpenUtau. Os fonemas escritos numa nota têm prioridade.': 'The Engine tab has a “lyric = phonemes” dictionary that replaces the phonemes of that lyric in every note, like OpenUtau dictionaries. Phonemes written on a note take priority.',
    'Consonantes mais longas ou curtas': 'Longer or shorter consonants',
    'A duração da consonante (25 % a 400 %) controla o preutterance/velocity nos voicebanks UTAU e o início da sílaba no DiffSinger. No NNSVS não tem efeito, porque o modelo decide os tempos.': 'Consonant length (25 % to 400 %) controls preutterance/velocity in UTAU voicebanks and the syllable start in DiffSinger. It has no effect in NNSVS, because the model decides the timing.',
    'Nota: sílaba e fonemas': 'Note: syllable and phonemes',
    'vazio = automático; ex.: k a  /  sh i  /  HH AH': 'empty = automatic; e.g. k a  /  sh i  /  HH AH',
    'Fonemas à mão: em DiffSinger e NNSVS são os fonemas do modelo; num voicebank UTAU são o alias (colado ou com espaços). A consonante não tem efeito no NNSVS, porque o modelo decide os tempos.': 'Hand-written phonemes: in DiffSinger and NNSVS they are the model’s phonemes; in a UTAU voicebank they are the alias (joined or space-separated). Consonant length has no effect in NNSVS, because the model decides the timing.',
    'Fonemas:': 'Phonemes:',
    'Duração da consonante:': 'Consonant length:',
    'uma por linha:  letra = fonemas   (ex.:  ka = k a   ou   hello = HH AH L OW)': 'one per line:  lyric = phonemes   (e.g.  ka = k a   or   hello = HH AH L OW)',
    'Fonemas e sílabas (todos os motores)': 'Phonemes and syllables (all engines)',
    'Dicionário do projeto: troca os fonemas de uma letra em todas as notas (UTAU, DiffSinger e NNSVS). Os fonemas escritos numa nota (duplo clique) têm prioridade.': 'Project dictionary: replaces the phonemes of a lyric in every note (UTAU, DiffSinger and NNSVS). Phonemes written on a note (double-click) take priority.',
    'WORLD por frases (pyworld)': 'WORLD by phrases (pyworld)',
    'Vocoder WORLD: analisa cada amostra (pitch, espectro e aperiodicidade) e volta a sintetizá-la com o pitch pedido, por isso o timbre mantém-se mesmo em saltos grandes. As notas ligadas partilham a mesma curva de pitch e o espectro passa de uma para a outra por interpolação, sem crossfade de áudio. Suporta vibrato, «humanização», formantes e respiração. Pode soar mais «de vocoder» do que o PSOLA.': 'WORLD vocoder: analyses each sample (pitch, spectrum and aperiodicity) and resynthesizes it at the requested pitch, so the timbre stays natural even on big jumps. Linked notes share one pitch curve and the spectrum passes from one note to the next by interpolation, with no audio crossfade. Supports vibrato, “humanize”, formants and breathiness. It can sound more “vocoder-like” than PSOLA.',
    'WORLD nota a nota (pyworld)': 'WORLD note by note (pyworld)',
    'Vocoder WORLD aplicado a cada amostra separadamente, com crossfade de áudio entre notas, como o UTAU. Mais simples e previsível do que o modo «por frases», mas as transições são menos suaves. Suporta formantes e respiração.': 'WORLD vocoder applied to each sample separately, with an audio crossfade between notes, like UTAU. Simpler and more predictable than the “by phrases” mode, but the transitions are less smooth. Supports formants and breathiness.',
    'O pyworld não está instalado. Abra o programa pelo iniciar.bat para o instalar (ou: python -m pip install pyworld).': 'pyworld is not installed. Open the program with iniciar.bat to install it (or: python -m pip install pyworld).',
    'O pyworld não está instalado, por isso o motor WORLD não funciona. Feche o programa e abra-o pelo iniciar.bat (instala-o sozinho) ou use o PSOLA.': 'pyworld is not installed, so the WORLD engine cannot run. Close the program and open it with iniciar.bat (it installs it by itself) or use PSOLA.',
    'Rápido (YIN do programa + StoneMask)': "Fast (the program's YIN + StoneMask)",
    'DIO + StoneMask': 'DIO + StoneMask',
    'Harvest (mais preciso, mais lento)': 'Harvest (more accurate, slower)',
    'Só para os motores WORLD. A análise do pitch é feita uma vez por amostra e fica em memória; o Harvest é o mais preciso mas a primeira renderização demora mais.': 'Only for the WORLD engines. Pitch analysis is done once per sample and kept in memory; Harvest is the most accurate but the first render takes longer.',
    'Análise do pitch:': 'Pitch analysis:',
    'Respiração (100 % = original):': 'Breathiness (100 % = original):',
    'Formantes (semitons):': 'Formants (semitones):',

    # --- TALK / frases ---
    "Que tipo de faixa queres criar?": "What type of track do you want to create?",
    "Podes adicionar mais faixas depois.\nCanto usa o piano roll. Fala usa o editor de frases.":
        "You can add more tracks later.\nSinging uses the piano roll. Speech uses the phrase editor.",
    "Canto\nPiano roll": "Singing\nPiano roll",
    "Fala\nEditor de frases": "Speech\nPhrase editor",
    "Escreve a frase…": "Type the phrase…",
    "Vel ": "Speed ",
    "Velocidade da fala (1.0 = normal)": "Speech speed (1.0 = normal)",
    "Pausa ": "Pause ",
    "Pausa depois desta frase": "Pause after this phrase",
    "Afinação ": "Pitch ",
    "Deslocamento de afinação em semitons": "Pitch shift in semitones",
    "Ênfase ": "Emphasis ",
    "Ênfase / energia da frase (0–1)": "Phrase emphasis / energy (0–1)",
    "Remover frase": "Remove phrase",
    "Editor de frases — Fala": "Phrase editor — Speech",
    "Cada linha é uma frase. Ajusta velocidade, pausa, afinação e ênfase. O motor PSOLA usa o voicebank da faixa. Escreve em romaji separado por espaços (ex.: «o la mu n do») para voicebanks japoneses.":
        "Each line is a phrase. Adjust speed, pause, pitch and emphasis. The PSOLA engine uses the track voicebank. For Japanese voicebanks, write in space-separated romaji (e.g. “o la mu n do”).",
    "+ Adicionar frase": "+ Add phrase",
    "Limpar tudo": "Clear all",
    "Gerar sequência": "Generate sequence",
    "Converte as frases em notas na faixa (como no canto), para veres a sequência no arranjo":
        "Converts phrases into notes on the track (like singing), so you can see the sequence in the arrangement",
    "▶ Ouvir / Renderizar": "▶ Listen / Render",
    "Sintetiza as frases com PSOLA e reproduz (também podes usar a barra de transporte ou Espaço)":
        "Synthesizes the phrases with PSOLA and plays them (you can also use the transport bar or Space)",
    "Limpar frases": "Clear phrases",
    "Apagar todas as frases desta faixa?": "Delete all phrases on this track?",
    "Fala": "Speech",
    "Canto": "Singing",
    "Tipo:": "Type:",
    "Fala 1": "Speech 1",
    "Fala {n}": "Speech {n}",
    "Remover «{name}» e o seu conteúdo?": "Remove “{name}” and its contents?",
    "Não há conteúdo audível (faixas vazias ou silenciadas).":
        "Nothing audible (empty or muted tracks).",
    "A síntese devolveu silêncio. Verifique se as letras/frases existem como alias no voicebank (aba Cantores). Nas faixas de fala, experimente escrever em romaji separado por espaços (ex.: «o la mu n do»).":
        "Synthesis returned silence. Check that the lyrics/phrases exist as aliases in the voicebank (Singers tab). For speech tracks, try space-separated romaji (e.g. “o la mu n do”).",


    # missing from check_i18n
    "Importar cantor": "Import singer",
    "Importar cantor…": "Import singer…",
    "Cantores (*.chrvoice *.tsvoice *.htsvoice *.zip);;ChrVoice (*.chrvoice);;TSVoice / HTS (*.tsvoice *.htsvoice);;ZIP UTAU (*.zip);;Todos (*.*)":
        "Singers (*.chrvoice *.tsvoice *.htsvoice *.zip);;ChrVoice (*.chrvoice);;TSVoice / HTS (*.tsvoice *.htsvoice);;UTAU ZIP (*.zip);;All (*.*)",
    "Importar cantor… aceita .chrvoice, .zip (UTAU), pasta, ou .tsvoice/.htsvoice.\nPara cantar usa bancos UTAU / .chrvoice (amostras).":
        "Import singer… accepts .chrvoice, .zip (UTAU), folder, or .tsvoice/.htsvoice.\nFor singing use UTAU / .chrvoice banks (samples).",
    "O ZIP não parece um voicebank UTAU (faltam config.ini/oto.ini ou ficheiros .wav).":
        "The ZIP does not look like a UTAU voicebank (missing config.ini/oto.ini or .wav files).",
    "O ficheiro foi adicionado à lista.\n\nNota: .tsvoice / .htsvoice são modelos HTS paramétricos. O motor deste programa sintetiza voicebanks UTAU (.chrvoice / pasta com wavs), DiffSinger e NNSVS.\n\nO modelo f803 (HTS_SVSS) não é compatível com a síntese atual. Usa um banco UTAU ou .chrvoice para cantar.":
        "The file was added to the list.\n\nNote: .tsvoice / .htsvoice are parametric HTS models. This program’s engine synthesizes UTAU voicebanks (.chrvoice / folders with wavs), DiffSinger and NNSVS.\n\nThe f803 (HTS_SVSS) model is not compatible with the current synthesis. Use a UTAU or .chrvoice bank to sing.",
    "Voice HTS": "HTS Voice",
    "O cantor da faixa impõe o motor {name} — a escolha está bloqueada neste projeto.": "This track's singer imposes the {name} engine — the choice is locked in this project.",
    "{name} (imposto pelo cantor)": "{name} (imposed by the singer)",
}
