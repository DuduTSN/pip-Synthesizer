# -*- coding: utf-8 -*-
"""Compara cobertura de folhas do CeVIO: gerador atual vs gerador melhorado."""
import sys, random, time, collections
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
from tsdevkit import transplant as T, htsvoice as H, score as S, labels as L
from tsdevkit.cli import load_voice_any

BASE = r'C:\Users\35196\Desktop\ceviomodels\vozes_cevio_testadas\dudu_A_timbre_MGC.tsvoice'

# ------------------------------------------------------------------ gerador atual (cópia)
def gen_old(n_scores=3000, seed=7):
    rnd = random.Random(seed)
    kana = [k for k in S.KANA if k not in "をゐゑっ"]
    labs = []
    for _ in range(n_scores):
        sc = S.Score(rnd.choice([70, 90, 110, 130, 160]), rnd.choice([(4, 4), (3, 4), (2, 4), (6, 8)]), rnd.randrange(12))
        p = rnd.randrange(50, 72)
        for _ph in range(rnd.randrange(2, 5)):
            for _n in range(rnd.randrange(2, 12)):
                p = max(46, min(86, p + rnd.choice([-7, -5, -2, -1, 0, 0, 1, 2, 3, 5, 7])))
                lyr = "ー" if rnd.random() < 0.12 else ("っ" if rnd.random() < 0.02 else rnd.choice(kana))
                sc.notes.append(S.Note(p, rnd.choice([0.25, 0.5, 0.5, 1, 1, 1.5, 2, 3, 4]), lyr, rnd.choice(["n", "n", "n", "c", "d"])))
            sc.notes.append(S.Note(None, rnd.choice([0.5, 1, 2]), "R"))
        try:
            labs += [x[1] for x in L.score_to_labels(sc)[1]]
        except Exception:
            pass
    return labs

# ------------------------------------------------------------------ gerador melhorado
YOON = ["きゃ", "きゅ", "きょ", "ぎゃ", "ぎゅ", "ぎょ", "しゃ", "しゅ", "しょ", "じゃ", "じゅ", "じょ",
        "ちゃ", "ちゅ", "ちょ", "にゃ", "にゅ", "にょ", "ひゃ", "ひゅ", "ひょ", "びゃ", "びゅ", "びょ",
        "ぴゃ", "ぴゅ", "ぴょ", "みゃ", "みゅ", "みょ", "りゃ", "りゅ", "りょ", "てぃ", "でぃ", "しぇ", "ちぇ", "じぇ",
        "ふぁ", "ふぃ", "ふぇ", "ふぉ", "うぃ", "うぇ", "いぇ", "つぁ", "つぃ", "つぇ", "つぉ", "ゔぁ", "ぁ", "ぃ", "ぅ", "ぇ", "ぉ"]
PLAIN = [k for k in S.KANA if k not in "をゐゑっ" and len(k) == 1]
TEMPOS = [40, 55, 66, 72, 80, 90, 100, 112, 120, 132, 150, 168, 180, 200, 240]
BEATS = [(4, 4), (3, 4), (2, 4), (6, 8), (5, 8), (12, 8), (2, 2), (4, 8)]
DYN = ["n", "n", "c", "d", "ff", "f", "mf", "mp", "p", "pp", "ppp"]
LENS = [1 / 24, 1 / 12, 0.125, 1 / 6, 0.25, 0.5, 1, 1.5, 2, 3, 4]


def gen_new(n_scores=3000, seed=7):
    rnd = random.Random(seed)
    labs = []
    for _ in range(n_scores):
        sc = S.Score(rnd.choice(TEMPOS), rnd.choice(BEATS), rnd.randrange(12))
        # por vezes começa com pausa -> sil+pau (root_question_mgc_2)
        if rnd.random() < 0.25:
            sc.notes.append(S.Note(None, rnd.choice([0.5, 1]), "R"))
        p = rnd.randrange(36, 96)
        for _ph in range(rnd.randrange(1, 5)):
            for _n in range(rnd.randrange(1, 12)):
                # saltos largos (C-Note_Next_Delta_Abs_Scale <= -8)
                p = max(36, min(95, p + rnd.choice([-19, -12, -7, -5, -2, -1, 0, 0, 1, 2, 3, 5, 7, 12, 19])))
                r = rnd.random()
                if r < 0.05:
                    lyr = "っ"
                elif r < 0.10:
                    lyr = "br"
                elif r < 0.16:
                    lyr = "ー"
                elif r < 0.55:
                    lyr = rnd.choice(YOON)
                else:
                    lyr = rnd.choice(PLAIN)
                sc.notes.append(S.Note(p, rnd.choice(LENS), lyr, rnd.choice(DYN)))
            sc.notes.append(S.Note(None, rnd.choice([0.5, 1, 2]), "R"))
        # música muito curta (C-Song_Len_Note<=2 / frases de 1-2 sílabas)
        if rnd.random() < 0.10 and len(sc.notes) > 2:
            cut = rnd.randrange(1, min(4, len(sc.notes)))
            sc.notes = sc.notes[:cut]
        try:
            labs += [x[1] for x in L.score_to_labels(sc)[1]]
        except Exception:
            pass
    return labs


# ------------------------------------------------------------------ medição
def all_leaves(tr):
    out = set()
    if tr.leaf_only:
        return {H.Tree.leaf_index(tr.leaf_only)}
    def rec(i):
        nd = tr.nodes[i]
        for ch in (nd.no, nd.yes):
            if isinstance(ch, str):
                out.add(H.Tree.leaf_index(ch))
            else:
                rec(ch)
    rec(0)
    return out


def measure(labs, tag):
    v, _ = load_voice_any(BASE)
    print(f"\n=== {tag}: {len(labs)} labels")
    for name in ("MGC", "BAP", "DUR"):
        to, qo = T._trees(v, name)
        fo = T._FastQ(qo)
        # massa de visitas
        tot_leaves = tot_cov = 0
        mass = cov_mass = 0.0
        rows = []
        for s, tr in enumerate(to):
            leaves = all_leaves(tr)
            reach = collections.Counter()
            for i, lab in enumerate(labs):
                reach[T._leaf(tr, fo, i, lab)] += 1
            cov = set(reach) & leaves
            m = sum(reach.values())
            cm = sum(reach[x] for x in cov)
            rows.append((len(cov), len(leaves), cm, m))
            tot_leaves += len(leaves); tot_cov += len(cov)
            mass += m; cov_mass += cm
        print(f"  {name}: folhas {tot_cov}/{tot_leaves} ({100*tot_cov/tot_leaves:.1f}%) | "
              f"massa de visitas coberta {100*cov_mass/max(mass,1):.2f}%")
        print("     por estado:", " ".join(f"{c}/{t}" for c, t, _, _ in rows))
    return


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
    t0 = time.time(); L_old = gen_old(n); t1 = time.time()
    L_new = gen_new(n); t2 = time.time()
    print(f"geração: antigo {t1-t0:.1f}s, novo {t2-t1:.1f}s")
    measure(L_old, "ANTIGO")
    measure(L_new, "NOVO")
