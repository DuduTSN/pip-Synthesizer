# -*- coding: utf-8 -*-
"""Folhas logicamente mortas: caminhos com restrições contraditórias.

Percorre as árvores sem nenhum label: para cada folha, restringe as perguntas
do caminho ao "miolo" do label que cada uma testa (região p1..p6, campos de
código d1..d5) e deteta interseções vazias = o CeVIO próprio não chega lá.
"""
import sys, os, re, collections
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit.cli import load_voice_any
from tsdevkit import transplant as T, htsvoice as H
from tsdevkit.htsvoice import Tree

VOICE = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\35196\Desktop\ceviomodels\m603_normal_svss.tsvoice"
v, _ = load_voice_any(VOICE)

# ---- extracção de "miolo" por região --------------------------------------
REG = [
    ("p1", re.compile(r"^([^@*]+)@"), None),
    ("p2", re.compile(r"@([^*^]+)\^"), None),
    ("p3", re.compile(r"\^([^-*]+)-"), None),
    ("p4", re.compile(r"-([^+*]+)\+"), None),
    ("p5", re.compile(r"\+([^=*]+)="), None),
    ("p6", re.compile(r"=([^_*]+)_"), None),
    ("d1", re.compile(r"_(\d\d)%"), None),
    ("d2", re.compile(r"%(\d\d)\^"), None),
    ("d3", re.compile(r"\^(\d\d)_"), None),
    ("d4", re.compile(r"_(\d\d)~"), None),
    ("d5", re.compile(r"~(\d\d)-"), None),
]


def cores(name, pat):
    """Valores (como glob) que o padrão aceita na região, ou None se não é dessa região."""
    m = REG_LOOKUP[reg_of(pat)]
    ...


def region_of(pat: str) -> str | None:
    """Que região é que o padrão testa? (None = não determinável / composto)"""
    # padrões com '*' nas pontas: isolar o miolo entre o 1.º e o último wildcard útil
    for rn, rx, _ in REG:
        m = rx.search(pat)
        if m and "*" not in m.group(1) and "?" not in m.group(1):
            # o miolo tem de estar "isolado": o resto do padrão só pode ser '*'s
            before, after = pat[:m.start()], pat[m.end():]
            if set(before) <= {"*"} and set(after) <= {"*"}:
                return rn, m.group(1)
    return None, None


def allowed(name, pats):
    """(região, conjunto aceite | complementar) de uma pergunta."""
    regs = collections.Counter()
    vals = collections.defaultdict(set)
    neg = collections.defaultdict(bool)
    for p in pats:
        rn, val = region_of(p)
        if rn is None:
            return None, None            # composto/opaco: ignorar
        regs[rn] += 1
        vals[rn].add(val)
    if len(regs) != 1:
        return None, None
    rn = next(iter(regs))
    if len(vals[rn]) != len(pats):
        return None, None                # padrões da mesma região mas com miolos repetidos
    return rn, vals[rn]


def path_questions(tr, target):
    found = []
    def walk(i, acc):
        nd = tr.nodes[i]
        for ch, yes in ((nd.no, False), (nd.yes, True)):
            a = acc + [(nd.question, yes)]
            if isinstance(ch, str):
                if Tree.leaf_index(ch) == target:
                    found.append(a)
            else:
                walk(ch, a)
    if tr.leaf_only is None:
        walk(0, [])
    return found[0] if found else []


total = dead = 0
reasons = collections.Counter()
by_stream = collections.Counter()
for name in ("MGC", "BAP", "DUR", "LF0"):
    try:
        to, qset = T._trees(v, name)
    except Exception:
        continue
    for s, tr in enumerate(to):
        if tr.leaf_only is not None:
            continue
        for leaf in sorted({Tree.leaf_index(c) for nd in tr.nodes.values()
                            for c in (nd.no, nd.yes) if isinstance(c, str)}):
            total += 1
            pq = path_questions(tr, leaf)
            if not pq:
                continue
            seen = {}
            regvals = collections.defaultdict(set)
            why = None
            for q, yes in pq:
                if q in seen and seen[q] != yes:
                    why = f"mesma pergunta {q} nos dois ramos"
                    break
                seen[q] = yes
                rn, vals = allowed(q, qset.qs.get(q, []))
                if rn is None:
                    continue
                if not yes:
                    vals = None          # ramo "não": complementar – não dá para intersectar
                if vals is None:
                    regvals[rn] = None
                    continue
                if regvals[rn] is None:
                    continue
                new = regvals[rn] & vals if regvals[rn] is not None else set(vals)
                if not new:
                    why = f"região {rn} vazia ({q} sim={yes} vs restantes)"
                    break
                regvals[rn] = new
            if why:
                dead += 1
                by_stream[name] += 1
                reasons[why.split(" (")[0]] += 1

print(f"folhas totais (MGC/BAP/DUR/LF0): {total}")
print(f"logicamente mortas: {dead} ({100*dead/total:.1f}%)  por stream: {dict(by_stream)}")
for r, c in reasons.most_common():
    print(f"   {c:4d}  {r}")
