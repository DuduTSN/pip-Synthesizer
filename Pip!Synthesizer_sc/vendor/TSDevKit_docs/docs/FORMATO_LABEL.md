# Formato de label full-context "HTS_SVSS" (reconstruído)

Reconstruído **só a partir das 1126 perguntas** (QS) das árvores do voicebank de exemplo. É um formato derivado do
Sinsy (blocos `/A:` … `/J:`). Todos os campos que alguma pergunta usa foram confirmados; a ordem de uma parte
da cauda do bloco `/E:` não é única (ver "Incertezas").

```
{v|x}@LL^L-C+R=RR_{LLok}%{Lopt}^{Copt}_{Ropt}~{RRok}-{fw}!{bw}[{p14}${p15}]{p16}
/A:{len}-{fw}-{bw}@{lang}~{flag}        sílaba anterior (len = nº de fonemas)
/B:{len}_{fw}_{bw}@{lang}|{flag}        sílaba atual
/C:{len}+{fw}+{bw}@{lang}&{flag}        sílaba seguinte
/D:{abs}!{rel}#{key}${beat}%{tempo}|{x}&{len_cs};{len_96th}-{x}       nota anterior
/E:{abs}]{rel}^{key}={beat}~{tempo}!{x}@{len_cs}#{len_96th}+{x}]...   nota atual (ver abaixo)
/F:{abs}#{rel}#{key}-{beat}${tempo}${x}+{len_cs}%{len_96th};{x}       nota seguinte
/G:{n_sílabas}_{n_notas} /H:… /I:…      frase anterior / atual / seguinte
/J:{x}~{x}@{x}                          música
```

* `v@` = primeiro caractere `v` para fonema vozeado (qualquer outro caractere = surdo; só `v@` é perguntado).
* `xx` = inexistente. Notas: `C4`, `Db4`… (C4 = MIDI 60). Delta de altura: `m5` = −5.
* `len_cs` = centésimos de segundo; `*_96th` = 1/96 de redonda (semínima = 24); posições no compasso normalizadas a 96.
* `*_Sec` de posição = décimos de segundo.
* `OK/Option1` dos fonemas = 2 dígitos hex (`00` = natural).
* Ligadura (melisma): a nota seguinte vira sílaba só com a vogal anterior, `Prev_Tie_Slur=1` e `Next_Tie_Slur=1` na nota anterior
  → é o padrão `v@*^a-a+*%00^00_*-1!*_1_*|1]*` de `SLUR_SMOOTHING_PATTERNS`.

Bloco `/E:` completo gerado (`tsdevkit/labels.py::_E`):
`abs]rel^key=beat~tempo!1@len_cs#len96+xx]` `fwNoteMeas$bwNoteMeas|fwSecMeas[bwSecMeas&fw96Meas]bw96Meas=fwPctMeas^bwPctMeas~`
`fwNotePhr#bwNotePhr_fwSecPhr;bwSecPhr$fw96Phr&bw96Phr%fwPctPhr[bwPctPhr|prevTie]nextTie-dyn^` + cauda
`xx=xx!xx~Δprev+Δnext!xx%xx#xx|xx|xx-xx&xx&xx+xx~xx~xx^`.

## Incertezas (honestidade)
1. **Cauda do /E:** staccato, crescendo/decrescendo e deltas: os pares de delimitadores de cada campo são certos, mas a *ordem*
   entre eles admite várias soluções. Só afeta colisões entre campos com o mesmo par de delimitadores.
2. Campos nunca perguntados (marcados `x`) recebem valores neutros; no original podem ter valores reais.
3. Cobertura medida: com partituras aleatórias, ~88–93 % das perguntas do voicebank chegam a ser verdadeiras; o resto depende de
   recursos não gerados (crescendo/decrescendo, staccato, flags `Option`, `br`/`cl`, vogais desvozeadas `A I U E O`, `/J:` de tamanho real).
   `python -m tsdevkit check voz.tsvoice --list` lista as perguntas que nunca disparam.
4. Convenções de contagem em `/G.. /J:` (`Song_Len_*` com limiares 1–5 e 7–51) não foram decifradas.
