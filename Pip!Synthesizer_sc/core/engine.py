"""Liga phonemizer + resampler e mistura as faixas do projeto."""
from __future__ import annotations

import os
import re
import copy

import numpy as np

from core.phonemizers import PHONEMIZERS
from core import world_engine  # noqa: F401  (regista os motores WORLD em RESAMPLERS; pyworld é opcional)
from core.resamplers import LEGACY_IDS, RESAMPLERS
from core.phonemes import effective, utau_alias
from core.synth import SR

DEFAULT_ENGINE = {
    "phonemizer": "cv",
    "resampler": "psola_phrase",
    "portamento_ms": 60,
    "join_gap_ms": 20,
    "vibrato_depth": 0.0,      # cents (pico)
    "vibrato_rate": 5.5,       # Hz
    "vibrato_delay_ms": 300,
    "humanize": 0.5,           # 0..1 – variação natural de pitch
    "level_match": 0.7,        # 0..1 – iguala o volume entre amostras (PSOLA e WORLD); 0 = desligado
    "world_f0": "yin",         # WORLD: análise do pitch: «yin» (o do programa + StoneMask), «dio» ou «harvest» (lento)
    "world_breath": 100,       # WORLD: respiração (% da aperiodicidade nas frames com voz; 100 = original)
    "world_formant": 0.0,      # WORLD: deslocamento dos formantes em semitons (0 = original)
    "alias_prefix": "",
    "alias_suffix": "",
    "external_path": "",
    "external_flags": "",
    "use_cache": True,         # guarda cada nota renderizada (só as alteradas voltam ao resampler)
    "threads": 0,              # resamplers em paralelo (0 = automático)
    "auto_render": True,       # renderiza em segundo plano, sozinho, tudo o que mudou (para o play ser instantâneo)
    "ds_steps": 20,            # DiffSinger: passos de difusão (modelos com entrada «steps»)
    "ds_speedup": 10,          # DiffSinger: aceleração da difusão (modelos com entrada «speedup»)
    "ds_speaker": "",          # DiffSinger multi-speaker: «nome» ou «nome:peso, outro:peso» ("" = o primeiro)
    "ds_mel_base": "",         # DiffSinger: base do log do mel do modelo: "" = automática, "e" ou "10"
    "ds_lang": "",             # DiffSinger multilíngue: código da língua ("" = automática)
    "ds_variance": True,       # DiffSinger: interruptor geral dos modelos de variância (desligado = como antes)
    "ds_var_dur": True,        # DiffSinger: usa o modelo de duração (pasta dsdur), se o voicebank o tiver
    "ds_var_pitch": True,      # DiffSinger: usa o modelo de pitch (pasta dspitch), se existir
    "ds_var_params": True,     # DiffSinger: usa o modelo de variância (dsvariance): energia, respiração, voicing, tensão
    "user_dict": "",            # dicionário do utilizador: linhas «letra = fonemas» (todos os motores)
    "nn_style": 0,             # NNSVS: style shift (semitons de «estilo» do modelo)
    "nn_speedup": 10,          # NNSVS: aceleração da difusão do bap (1 = todos os passos; N = ~K/N passos)
    "nn_targets": "bap",       # NNSVS: correntes aceleradas: «bap» (padrão do N-Editor), «all» ou «mgc»
    "nn_mgc_steps": 5,         # NNSVS: passos de difusão do mgc (5 = leggeri, como o N-Editor; 0 = todos os passos)
    "nn_cores": 0,             # NNSVS: núcleos do processador a usar (0 = todos)
    "nn_threads": 0,           # NNSVS: threads de cálculo do torch (0 = automático)
    "ds_cons_scale": 100,      # DiffSinger: escala (%) das consoantes de entrada (menos = consoantes mais curtas)
    "ds_max_cons": 60,         # DiffSinger: duração máxima de cada consoante prevista pelo modelo de duração (ms)
    "ds_min_vowel": 100,       # DiffSinger: a vogal anterior não fica com menos de isto (ms) por causa das consoantes da nota seguinte; 0 = desligado
    "nn_align_vowel": True,    # NNSVS: a vogal começa no início da nota; a consoante vem antes (como no N-Editor/UTAU)
    "nn_min_vowel": 100,       # NNSVS: duração mínima da vogal em ms (a consoante cede tempo); 0 = desligado
    "nn_parallel": 1,          # NNSVS: frases renderizadas ao mesmo tempo (cada uma com a sua cópia do modelo)
    "ds_pitch_expr": 100,      # DiffSinger: expressividade do modelo de pitch, 0..100 %
    "ls_speaker": "",          # LeapSinger multi-speaker: id ou nome ("" = speaker_id do leapsinger.yaml)
}


def merged(opts: dict | None) -> dict:
    out = dict(DEFAULT_ENGINE)
    out.update(opts or {})
    out["resampler"] = LEGACY_IDS.get(out["resampler"], out["resampler"])  # projetos com WORLD
    if out["phonemizer"] not in PHONEMIZERS:
        out["phonemizer"] = DEFAULT_ENGINE["phonemizer"]
    if out["resampler"] not in RESAMPLERS:
        out["resampler"] = DEFAULT_ENGINE["resampler"]
    if out["world_f0"] not in world_engine.F0_ALGOS:
        out["world_f0"] = DEFAULT_ENGINE["world_f0"]
    return out


def forced_engine(bank) -> str:
    """Motor imposto pelo voicebank (`engine=` no config.ini / cabeçalho do .chrvoice).

    Devolve o id do resampler, ou «» quando o cantor é livre (ou o id é desconhecido).
    """
    meta = getattr(bank, "meta", None)
    if not isinstance(meta, dict):
        return ""
    eid = str(meta.get("engine") or "").strip()
    eid = LEGACY_IDS.get(eid, eid)
    return eid if eid in RESAMPLERS else ""


def apply_forced(opts: dict, bank) -> dict:
    """Opts com o resampler imposto pelo cantor — a escolha do projeto não manda aqui."""
    eid = forced_engine(bank)
    if not eid or opts.get("resampler") == eid:
        return opts
    out = dict(opts)
    out["resampler"] = eid
    return out


def track_opts(opts: dict, track) -> dict:
    """Opts com o género/timbre da faixa aplicado (`Track.gender` em semitons: − grave, + agudo).

    São formantes (timbre), não afinação: o WORLD soma-o em `world_formant`, o DiffSinger recebe-o
    como entrada «gender» e o resampler externo leva a flag `g` do UTAU. Os motores PSOLA, HTS e
    NNSVS não têm controlo de formantes, por aqui não fazem nada.
    """
    g = float(getattr(track, "gender", 0.0) or 0.0)
    if abs(g) < 1e-6:
        return opts
    out = dict(opts)
    out["world_formant"] = float(out.get("world_formant", 0.0) + g)
    v = int(round(g * 100.0 / 12.0))
    flags = str(out.get("external_flags") or "")
    if v and not re.search(r"(^|\s)[gG]-?\d", flags):   # uma flag g já escrita à mão manda mais
        out["external_flags"] = (flags + f" g{v}").strip()
    out["ds_gender"] = g / 12.0     # DiffSinger: entrada «gender» em −1..1
    return out


from core.diffsinger import Cancelled, DiffSingerBank, render_notes  # noqa: E402
from core.nnsvs_bank import NNSVSBank, render_notes as nn_render_notes  # noqa: E402
from core.hts_bank import HTSBank, render_notes as hts_render_notes  # noqa: E402
from core.leapsinger import LeapSingerBank, render_notes as ls_render_notes  # noqa: E402


def render_track(opts, notes, tempo, bank, synth, progress=None, pitch=None, cancel=None, from_sec=0.0,
                 skip_earlier=True, collect=True):
    """Sintetiza uma faixa (mono). Devolve (áudio, letras sem alias).

    cancel: threading.Event; from_sec/skip_earlier: o DiffSinger salta as frases que acabam antes de from_sec;
    collect=False só enche as caches (o áudio devolvido não interessa)."""
    notes = effective(notes, opts)   # fonemas por nota + dicionário do utilizador
    if isinstance(bank, HTSBank):   # HTS clássico (.htsvoice / .tsvoice)
        return hts_render_notes(bank, notes, tempo, opts, progress, pitch, cancel, from_sec, skip_earlier, collect)
    if isinstance(bank, NNSVSBank):   # NNSVS/ENUNU: notas → UST → labels HTS → SPSVS, por frases
        return nn_render_notes(bank, notes, tempo, opts, progress, pitch, cancel, from_sec, skip_earlier, collect)
    if isinstance(bank, LeapSingerBank):   # LeapSinger (formato OpenUtau: fonemas → mel → NHVSing/vocoder), por frases
        return ls_render_notes(bank, notes, tempo, opts, progress, pitch, cancel, from_sec, skip_earlier, collect)
    if isinstance(bank, DiffSingerBank):   # DiffSinger tem o seu próprio fluxo (fonemas → mel → vocoder), por frases
        return render_notes(bank, notes, tempo, opts, progress, pitch, cancel, from_sec, skip_earlier, collect)
    synth.humanize = float(opts["humanize"])
    from dataclasses import replace as _rep
    notes = sorted((_rep(n, lyric=utau_alias(bank, n)) if n.phonemes else n for n in notes), key=lambda n: n.start)
    segments, missing = PHONEMIZERS[opts["phonemizer"]](opts).process(notes, 60.0 / tempo, bank)
    segments.sort(key=lambda s: s.start)
    rs = RESAMPLERS[opts["resampler"]](opts)
    rs.pitch = pitch or []   # curva de pitch da faixa
    if cancel is not None:   # o resampler avisa o progresso a cada nota: é aí que se pode parar
        inner = progress

        def progress(a, b):
            if cancel.is_set():
                raise Cancelled()
            if inner:
                inner(a, b)
    audio = rs.render(segments, synth, bank, tempo, progress)
    return audio, missing


def render_project(project, banks, progress=None, from_sec=0.0, cancel=None):
    """Sintetiza e mistura todas as faixas audíveis (mute/solo, volume, pan) em estéreo.

    banks: {caminho_do_cantor: (VoiceBank, Synthesizer)}.
    from_sec: o DiffSinger não renderiza as frases que acabam antes deste instante (play a meio da música).
    Devolve (áudio float32 [n,2], letras em falta, nomes das faixas ignoradas por falta de cantor)."""
    from core.talk import render_talk_track

    opts = merged(project.engine)
    any_solo = any(t.solo for t in project.tracks)

    def _has_content(t):
        if getattr(t, "track_type", "song") == "talk":
            return any(p.text.strip() for p in (t.phrases or []))
        return bool(t.notes)

    audible = [t for t in project.tracks
               if _has_content(t) and not t.mute and (t.solo or not any_solo)]
    n = max(len(audible), 1)
    parts, missing, skipped = [], set(), []
    for k, t in enumerate(audible):
        entry = banks.get(t.singer_path)
        if not entry:
            skipped.append(t.name)
            continue
        cb = None
        if progress:
            def cb(a, b, k=k):
                progress(k * 1000 + int(1000 * a / max(b, 1)), n * 1000)
        # o cantor pode impor o motor («engine=» no config.ini): manda mais que o projeto
        topts = track_opts(apply_forced(opts, entry[0]), t)   # + género/timbre da faixa
        if getattr(t, "track_type", "song") == "talk":
            audio, miss = render_talk_track(topts, t, project.tempo, entry[0], entry[1], cb, cancel)
        else:
            audio, miss = render_track(topts, t.notes, project.tempo, entry[0], entry[1],
                                       cb, t.pitch, cancel, from_sec)
        missing |= set(miss) if not isinstance(miss, set) else miss
        ang = (max(-1.0, min(1.0, t.pan)) + 1.0) * np.pi / 4.0  # pan com potência constante
        gl = min(1.0, float(np.cos(ang)) * 1.4142)
        gr = min(1.0, float(np.sin(ang)) * 1.4142)
        parts.append((audio * float(t.volume), gl, gr))
    if not parts:
        return np.zeros((SR // 2, 2), dtype=np.float32), missing, skipped
    N = max(len(a) for a, _, _ in parts)
    out = np.zeros((N, 2), dtype=np.float32)
    for a, gl, gr in parts:
        out[:len(a), 0] += a * gl
        out[:len(a), 1] += a * gr
    peak = float(np.abs(out).max())
    if peak > 0.98:
        out *= 0.98 / peak
    if progress:
        progress(n * 1000, n * 1000)
    return out, missing, skipped


def render_project_chunks(project, banks, progress=None, from_sec=0.0, chunk_size=20,
                          chunk_callback=None, cancel=None):
    """Renderiza o projeto em lotes de notas para o playback começar enquanto o resto é calculado."""
    spb = 60.0 / float(project.tempo)
    any_solo = any(t.solo for t in project.tracks)
    active = []
    for track_index, track in enumerate(project.tracks):
        if (getattr(track, "track_type", "song") != "song" or track.mute
                or (any_solo and not track.solo)):
            continue
        active.extend((note.start, track_index, note) for note in track.notes
                      if note.end * spb >= from_sec)
    active.sort(key=lambda item: (item[0], item[1]))
    if not active:
        return np.zeros((SR // 2, 2), dtype=np.float32), set(), []

    size = max(1, int(chunk_size))
    batches = []
    pos = 0
    while pos < len(active):
        batch = active[pos:pos + size]
        pos += len(batch)
        end = max(item[2].end for item in batch)
        while pos < len(active) and active[pos][0] < end - 1e-9:
            batch.append(active[pos])
            end = max(end, active[pos][2].end)
            pos += 1
        batches.append(batch)

    missing, skipped = set(), set()
    for index, batch in enumerate(batches):
        if cancel is not None and cancel.is_set():
            break
        snap = copy.deepcopy(project)
        chunk_notes = []
        for track in snap.tracks:
            track.notes = []
        for _start, track_index, note in batch:
            snap.tracks[track_index].notes.append(note)
            chunk_notes.append(note)

        anchor = min(n.start for n in chunk_notes)
        if index == 0:
            anchor = max(anchor, float(from_sec) / spb)
        chunk_end = max(n.end for n in chunk_notes)
        anchor_sec = anchor * spb
        for track in snap.tracks:
            for note in track.notes:
                note.start -= anchor
            track.pitch = [[beat - anchor, cents] for beat, cents in track.pitch]
            if getattr(track, "track_type", "song") == "talk":
                track.phrases = []

        audio, miss, skip = render_project(snap, banks, cancel=cancel)
        missing |= set(miss) if not isinstance(miss, set) else miss
        skipped.update(skip)
        if chunk_callback is not None and len(audio):
            duration = (chunk_end - anchor) * spb
            if index == len(batches) - 1:
                duration += 0.5
            audio = audio[:max(1, int(round(duration * SR)))]
            chunk_callback((audio, anchor_sec))
        if progress:
            progress(index + 1, len(batches))

    return np.zeros((SR // 2, 2), dtype=np.float32), missing, sorted(skipped)


def prerender_project(project, banks, progress=None, cancel=None, first_sec=0.0,
                      window_sec: float = 20.0, max_units: int = 4):
    """Enche as caches (frases DiffSinger/NNSVS e notas do resampler externo) sem misturar nem tocar nada.

    Corre em segundo plano com prioridade baixa, **por partes**:
    - só processa o que está em [first_sec, first_sec+window_sec] (e um pouco atrás se skip_earlier=False);
    - no máximo ``max_units`` frases/notas por chamada, para o PC não congelar;
    - entre unidades faz uma pequena pausa e respeita ``cancel``.

    Devolve (processadas, ainda_falta): ainda_falta=True → o caller deve voltar a agendar outra janela.
    """
    import time

    opts = merged(project.engine)
    if not opts.get("use_cache", True):
        return 0, False
    opts["_low_priority"] = True
    # Menos CPU no fundo: 1 frase NNSVS de cada vez, metade das threads
    opts["nn_parallel"] = 1
    opts["threads"] = max(1, (int(opts.get("threads") or 0) or min(8, os.cpu_count() or 2)) // 2)
    # Limita threads do torch no NNSVS em fundo
    if not opts.get("nn_threads"):
        opts["nn_threads"] = max(1, (os.cpu_count() or 2) // 2)

    any_solo = any(t.solo for t in project.tracks)
    todo = []
    for t in project.tracks:
        if not t.notes or t.mute or (any_solo and not t.solo):
            continue
        entry = banks.get(t.singer_path)
        if not entry:
            continue
        ds = isinstance(entry[0], (DiffSingerBank, NNSVSBank, HTSBank, LeapSingerBank))
        if ds or (apply_forced(opts, entry[0])["resampler"] == "external"
                  and bool(getattr(entry[0].source, "root", None))):
            todo.append((t, entry))

    if not todo:
        return 0, False

    end_sec = first_sec + max(1.0, float(window_sec))
    opts["_prerender_until"] = end_sec
    opts["_prerender_budget"] = max(1, int(max_units))
    opts["_prerender_done"] = 0
    more = False
    n = max(len(todo), 1)
    for k, (t, entry) in enumerate(todo):
        if cancel is not None and cancel.is_set():
            break
        def cb(a, b, k=k):
            if progress:
                progress(k * 1000 + int(1000 * a / max(b, 1)), n * 1000)
        # first_sec: prioridade ao que está à frente do cursor; skip_earlier=False
        # deixa o motor tratar o resto se o orçamento permitir
        render_track(track_opts(apply_forced(opts, entry[0]), t), t.notes, project.tempo, entry[0], entry[1],
                     cb, t.pitch, cancel, first_sec, skip_earlier=False, collect=False)
        if opts.get("_prerender_more"):
            more = True
        if opts["_prerender_done"] >= opts["_prerender_budget"]:
            more = True
            break
        # cede CPU ao resto do sistema entre faixas
        if opts.get("_low_priority"):
            time.sleep(0.05)
    if progress:
        progress(n * 1000, n * 1000)
    return len(todo), more
