# TSDevKit

Devkit em Python (numpy + scipy; `pyworld` opcional) para voicebanks HTS de canto no formato `.tsvoice`/`.htsvoice`:
faz o que o **TSVoiceTool** faz e acrescenta inspeção, geração de labels, síntese, **treino do zero** e **fine-tuning**.

**Interface gráfica:** duplo clique em `abrir_gui.bat` (instala numpy, scipy e PySide6 na 1ª vez).

```
pip install -r requirements.txt          # numpy, scipy   (+ pip install pyworld  → análise de melhor qualidade)
python -m tsdevkit -h                    # no Windows também: tsdevkit.bat <comando>
```

| Comando | Para quê |
|---|---|
| `convert voz.tsvoice [-o x.htsvoice]` | .tsvoice ⇄ .htsvoice (ida e volta byte a byte) |
| `info voz.tsvoice` | streams, nº de folhas, perguntas, extensões do cabeçalho |
| `dump voz.tsvoice pasta/` | exporta PDFs (.npy), perguntas e árvores |
| `labels partitura.json -o x.lab` | partitura (.json / .ust) → labels full-context |
| `check voz.tsvoice [--list]` | testa quantas perguntas do modelo o gerador de labels consegue ativar |
| `synth voz.tsvoice partitura.json -o x.wav` | pré-escuta (vocoder próprio, ver limitações) |
| `transplant original_cevio.tsvoice voz.htsvoice -o x.tsvoice [--parts mgc,bap,dur,lf0]` | **põe uma voz treinada dentro das árvores de um .tsvoice do CeVIO** (ver abaixo) |
| `train pasta/ -o minha.htsvoice` | treina do zero |
| `finetune voz.tsvoice pasta/ -o adaptada.htsvoice` | adaptação MAP sobre um modelo existente |

Dados de treino: pasta com `nome.wav` + `nome.json` (ou `.ust`) com a partitura **cantada** nesse áudio (ver `examples/exemplo.json`).
Letras em hiragana/katakana, `ー` = nota ligada, `R` = pausa. Áudio idealmente 48 kHz mono, sem reverb.

## Usar uma voz treinada no CeVIO: `transplant` (testado)
Os modelos do `train`/`finetune` (e o «dudu») têm árvores com perguntas do próprio devkit (`FULLCONTEXT_FORMAT:HTS_SVSS_DEVKIT`).
**Não as ponha dentro de um .tsvoice do CeVIO** (foi o que fazia o HtsToolGui.exe «híbrido»): o CeVIO escolhe folhas erradas nas
transições entre notas, ou recusa o ficheiro (perguntas com centenas de padrões). O ganho (c0 do MGC) também vinha ~10 unidades abaixo
do original, ou seja, silêncio. Use o `transplant` (ou `python hts_tool.py` na raiz do pip_synth): mantém tudo do .tsvoice do CeVIO e troca só
as médias/variâncias das folhas, mapeadas por labels; recalibra o ganho e limita as durações. Por omissão transplanta MGC+BAP **alinhados no tempo** e mantém durações, LF0 e VIB do CeVIO (com `dur` a voz pode derivar de pitch em notas longas se o modelo treinado concentrar a variância no último estado, como o m603+dudu_teste2). `lf0` não é recomendado. Silêncio/pausa/respiração ficam sempre os do CeVIO (a voz treinada tem ruído de respiração aí); o volume das vogais é calibrado pela energia real do espectro; `--consonants 0..1` aproxima o nível das consoantes do do CeVIO (0,7 por omissão) (a altura do `dudu` fica ~0,27 abaixo da do original). ~80 % das folhas do CeVIO
são alcançadas pelo gerador de labels; as restantes usam a média das folhas vizinhas.

## O que cada passo faz
1. **Análise** (`features.py`, `vocoder.py`): F0, mel-cepstrum 50 (α 0,55, c0 = ln ganho), BAP 22 bandas. Usa `pyworld` se instalado.
2. **Labels** (`labels.py`): formato SVSS do voicebank, ver `docs/FORMATO_LABEL.md`.
3. **Alinhamento** (`train.py`): Viterbi esquerda-direita, 5 estados/fonema, inicializado pelos tempos das notas e refinado 6 iterações.
4. **Estatísticas** por (estado, contexto) com janelas estático/Δ/ΔΔ; LF0 **relativo à nota** (MSD) como no voicebank original.
5. **Clustering** por árvores de decisão (critério MDL, `--mdl` maior = árvores menores) com perguntas geradas automaticamente dos campos do label.
6. **Montagem** do `.htsvoice` (e `.tsvoice` se o nome de saída acabar em `.tsvoice`).
7. **Fine-tuning**: mantém as árvores; alinha com o próprio modelo, ajusta o ganho (c0) automaticamente e faz MAP das médias/variâncias
   das folhas, pesos voiced/unvoiced e durações. `--tau` maior = mexe menos no modelo.

## O que foi verificado e o que NÃO foi
Verificado aqui (sandbox, sem GPU, sem internet):
* ida e volta `.tsvoice`⇄`.htsvoice` byte a byte no seu ficheiro; leitura completa do modelo (nº de folhas = nº de PDFs em todos os streams);
* gerador de labels contra as 1126 perguntas do voicebank (cobertura ~88–93 % com partituras aleatórias);
* pipeline completo `treino → .htsvoice → síntese` com dados sintéticos: em 12 frases (~1 min) o modelo treinado reproduz durações
  exatas, MCD ≈ 5 dB e erro de F0 ≈ 25 cents contra o modelo original; fine-tuning corre ponta a ponta.

**Não verificado / limitações reais**
* O **vocoder** é meu (pulso+ruído por banda): serve para ouvir o que o modelo gera, **não** soa como o motor do CS. A semântica do stream
  `VIB` não está decifrada (não é aplicado, `--vib` é experimental). BAP foi inferido como *periodicidade* (1 = periódico).
* Ficheiros do `train`/`finetune` **não servem diretamente no CeVIO** (labels reconstruídos); passe-os por `transplant`. Os de `transplant` foram testados no CeVIO.
* O analisador de reserva (sem `pyworld`) é só para testes. Para treinar a sério use `pyworld`.
* Fine-tuning exige features no mesmo "domínio" do modelo original (analisador desconhecido): o ganho é corrigido sozinho, mas
  diferenças de escala/BAP podem deteriorar o resultado; compare `finetune` com `--tau` altos primeiro.
* Treino do zero com poucos dados dá voz pobre. Como referência prática: ≥ 30–60 min de canto bem anotado.
* Só HMM clássico (sem rede neural / GV / pós-filtro). Um acústico neural em PyTorch seria o próximo passo natural.

Use apenas voicebanks e gravações para os quais tem direitos; o aviso de licença do voicebank original continua a valer para derivados.
