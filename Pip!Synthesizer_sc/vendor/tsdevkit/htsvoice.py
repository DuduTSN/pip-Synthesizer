"""Leitura / escrita de modelos .htsvoice (formato HTS Voice 1.0, estendido "HTS_SVSS").

Layout dos dados (confirmado no voicebank de exemplo):
  [POSITION] lista intervalos de bytes (inclusive) dentro de [DATA]
  *_PDF   : int32[ntree]  (nº de pdfs por árvore/estado)  +  pdfs float32 LE
            pdf = mean[nw*vl] + var[nw*vl] (+ 1 peso MSD se IS_MSD)
            duração: ntree=1, vl = NUM_STATES, nw=1
  *_TREE  : texto  "QS nome { "pat",... }" ... "{*}[estado]" { nó: idx pergunta NÃO SIM }
            (primeira coluna = ramo "não", segunda = ramo "sim"; folhas "nome_N", N base 1)
  STREAM_WIN : texto "N c1 c2 ..." (coeficientes da janela)
  AVAILABLE_RANGE_PDF : int32 + float32 (média/variância por dimensão)
"""
from __future__ import annotations
import re
import struct
from dataclasses import dataclass, field
from typing import Optional
import numpy as np

# ------------------------------------------------------------------ árvores
@dataclass
class Node:
    question: str
    no: object      # int (índice do nó, negativo) ou str (folha "nome_N")
    yes: object


@dataclass
class Tree:
    state: int                       # 2..6 (convenção HTS)
    nodes: dict = field(default_factory=dict)   # idx -> Node
    leaf_only: Optional[str] = None  # árvore sem perguntas

    @staticmethod
    def leaf_index(name: str) -> int:
        return int(name.rsplit("_", 1)[1])

    def leaves(self):
        out = []
        if self.leaf_only:
            return [self.leaf_only]
        for n in self.nodes.values():
            for ch in (n.no, n.yes):
                if isinstance(ch, str):
                    out.append(ch)
        return out


def pattern_to_regex(p: str):
    return re.compile("".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in p), re.S)


class QuestionSet:
    """nome -> lista de padrões; avaliação com cache."""

    def __init__(self, qs: dict[str, list[str]]):
        self.qs = qs
        # o motor do CS aceita vários padrões separados por vírgula dentro de um único par de aspas
        self._rx = {n: self._compile(ps) for n, ps in qs.items()}

    @staticmethod
    def _compile(ps):
        return [pattern_to_regex(x) for p in ps for x in p.split(",") if x]

    def match(self, name: str, label: str) -> bool:
        return any(r.fullmatch(label) for r in self._rx[name])

    def add(self, name, patterns):
        self.qs[name] = list(patterns)
        self._rx[name] = self._compile(self.qs[name])


_QS_RE = re.compile(r'QS\s+(\S+)\s*\{([^}]*)\}')


def parse_tree_block(text: str):
    """Devolve (QuestionSet, [Tree])."""
    qs = {n: re.findall(r'"([^"]*)"', p) for n, p in _QS_RE.findall(text)}
    trees = []
    # separa por cabeçalhos {*}[n]
    parts = re.split(r'\{\*\}\[(\d+)\]', text)
    for i in range(1, len(parts), 2):
        st = int(parts[i])
        body = parts[i + 1].strip()
        tr = Tree(state=st)
        if body.startswith("{"):
            body = body[1:]
            body = body[: body.rindex("}")] if "}" in body else body
        lines = [l.strip() for l in body.strip().splitlines() if l.strip()]
        if len(lines) == 1 and lines[0].startswith('"'):
            tr.leaf_only = lines[0].strip('"')
        else:
            for l in lines:
                m = re.match(r'(-?\d+)\s+(\S+)\s+(".*?"|-?\d+)\s+(".*?"|-?\d+)\s*$', l)
                if not m:
                    raise ValueError(f"linha de árvore inválida: {l!r}")
                conv = lambda s: s.strip('"') if s.startswith('"') else int(s)
                tr.nodes[int(m.group(1))] = Node(m.group(2), conv(m.group(3)), conv(m.group(4)))
        trees.append(tr)
    return QuestionSet(qs), trees


def format_tree_block(qs: dict[str, list[str]], trees: list[Tree]) -> str:
    out = []
    for n, ps in qs.items():
        out.append(f'QS {n} {{ ' + ",".join(f'"{p}"' for p in ps) + ' }')
    out.append("")
    for tr in trees:
        out.append(f"{{*}}[{tr.state}]")
        if tr.leaf_only:
            out.append(f'   "{tr.leaf_only}"')
        else:
            out.append("{")
            for idx in sorted(tr.nodes, reverse=True):
                nd = tr.nodes[idx]
                fmt = lambda c: f'"{c}"' if isinstance(c, str) else str(c)
                out.append(f"{idx:4d} {nd.question} {fmt(nd.no)} {fmt(nd.yes)}")
            out.append("}")
        out.append("")
    return "\n".join(out) + "\n"


def traverse(tree: Tree, qs: QuestionSet, label: str) -> int:
    """Devolve o índice (base 1) da folha para `label`."""
    if tree.leaf_only:
        return Tree.leaf_index(tree.leaf_only)
    idx = 0
    while True:
        nd = tree.nodes[idx]
        nxt = nd.yes if qs.match(nd.question, label) else nd.no
        if isinstance(nxt, str):
            return Tree.leaf_index(nxt)
        idx = nxt


# ------------------------------------------------------------------ modelo
@dataclass
class StreamModel:
    name: str
    vector_length: int
    is_msd: bool
    windows: list            # lista de np.ndarray de coeficientes
    pdfs: list               # por estado: ndarray (npdf, len)  len = 2*vl*nw (+1 MSD)
    questions: QuestionSet = None
    trees: list = None       # por estado
    use_available_range: bool = False
    available_range: Optional[np.ndarray] = None
    option: str = ""

    @property
    def nw(self):
        return len(self.windows)

    def mean(self, state_idx, leaf):   # leaf base 1
        p = self.pdfs[state_idx][leaf - 1]
        return p[: self.vector_length * self.nw]

    def var(self, state_idx, leaf):
        p = self.pdfs[state_idx][leaf - 1]
        n = self.vector_length * self.nw
        return p[n: 2 * n]

    def msd_weight(self, state_idx, leaf):
        return float(self.pdfs[state_idx][leaf - 1][-1]) if self.is_msd else 1.0


@dataclass
class HTSVoice:
    globals: dict
    header_lines: list          # linhas originais do cabeçalho (preserva extensões)
    stream_names: list
    duration_pdfs: np.ndarray   # (npdf, 2*nstate)
    duration_qs: QuestionSet = None
    duration_tree: Tree = None
    ral_c_pdf: bytes = b""      # blocos de re-alinhamento: guardados crus
    ral_c_tree: bytes = b""
    ral_s_pdf: bytes = b""
    ral_s_tree: bytes = b""
    streams: dict = field(default_factory=dict)

    @property
    def nstate(self):
        return int(self.globals["NUM_STATES"])

    @property
    def fs(self):
        return int(self.globals["SAMPLING_FREQUENCY"])

    @property
    def frame_period(self):
        return int(self.globals["FRAME_PERIOD"])


_POS_RE = re.compile(r"^(?P<key>[A-Z_]+(?:\[[^\]]+\])?):(?P<val>.*)$")


def _parse_header(text: str):
    sec = None
    glob, stream_lines, pos = {}, {}, {}
    for line in text.split("\n"):
        if line.startswith("[") and line.endswith("]"):
            sec = line[1:-1]
            continue
        if not line or sec == "DATA":
            continue
        k, _, v = line.partition(":")
        {"GLOBAL": glob, "STREAM": stream_lines, "POSITION": pos}.get(sec, {})[k] = v
    return glob, stream_lines, pos


def _rng_list(v: str):
    out = []
    for r in v.split(","):
        a, b = r.split("-")
        out.append((int(a), int(b)))
    return out


def load_htsvoice(data: bytes) -> HTSVoice:
    marker = b"[DATA]\n"
    base = data.index(marker) + len(marker)
    header = data[:base].decode("utf-8")
    glob, st, pos = _parse_header(header)
    seg = lambda r: data[base + r[0]: base + r[1] + 1]
    one = lambda k: seg(_rng_list(pos[k])[0])
    nstate = int(glob["NUM_STATES"])
    names = glob["STREAM_TYPE"].split(",")

    dq, dt = parse_tree_block(one("DURATION_TREE").decode("latin1"))
    dpdf_raw = one("DURATION_PDF")
    n = struct.unpack_from("<i", dpdf_raw)[0]
    dpdf = np.frombuffer(dpdf_raw[4:], "<f4").reshape(n, 2 * nstate).copy()
    v = HTSVoice(glob, header.split("\n"), names, dpdf, dq, dt[0])
    for k in ("REALIGNMENT_C_PDF", "REALIGNMENT_C_TREE", "REALIGNMENT_S_PDF", "REALIGNMENT_S_TREE"):
        if k in pos:
            setattr(v, k.lower().replace("realignment", "ral").replace("_pdf", "_pdf").replace("_tree", "_tree"), one(k))

    for nm in names:
        vl = int(st[f"VECTOR_LENGTH[{nm}]"])
        msd = st[f"IS_MSD[{nm}]"] == "1"
        wins = []
        for a, b in _rng_list(pos[f"STREAM_WIN[{nm}]"]):
            toks = data[base + a: base + b + 1].decode().split()
            wins.append(np.array([float(x) for x in toks[1:1 + int(toks[0])]]))
        nw = len(wins)
        raw = one(f"STREAM_PDF[{nm}]")
        ntree = nstate
        counts = struct.unpack_from(f"<{ntree}i", raw)
        plen = 2 * vl * nw + (1 if msd else 0)
        arr = np.frombuffer(raw[4 * ntree:], "<f4")
        pdfs, off = [], 0
        for c in counts:
            pdfs.append(arr[off: off + c * plen].reshape(c, plen).copy())
            off += c * plen
        if off != len(arr):
            raise ValueError(f"PDF {nm}: tamanho inesperado ({off} != {len(arr)})")
        qs, trees = parse_tree_block(one(f"STREAM_TREE[{nm}]").decode("latin1"))
        sm = StreamModel(nm, vl, msd, wins, pdfs, qs, trees,
                         st.get(f"USE_AVAILABLE_RANGE[{nm}]") == "1", None, st.get(f"OPTION[{nm}]", ""))
        if f"AVAILABLE_RANGE_PDF[{nm}]" in pos:
            ar = one(f"AVAILABLE_RANGE_PDF[{nm}]")
            sm.available_range = np.frombuffer(ar[4:], "<f4").copy()
        v.streams[nm] = sm
    return v


# ------------------------------------------------------------------ escrita
def _pdf_bytes(pdfs: list) -> bytes:
    head = struct.pack(f"<{len(pdfs)}i", *[len(p) for p in pdfs])
    return head + b"".join(np.ascontiguousarray(p, "<f4").tobytes() for p in pdfs)


def save_htsvoice(v: HTSVoice) -> bytes:
    """Serializa de volta para .htsvoice (cabeçalho regenerado, extensões preservadas)."""
    chunks: list[tuple[str, bytes]] = []
    dpdf = struct.pack("<i", len(v.duration_pdfs)) + np.ascontiguousarray(v.duration_pdfs, "<f4").tobytes()
    chunks.append(("DURATION_PDF", dpdf))
    chunks.append(("DURATION_TREE", format_tree_block(v.duration_qs.qs, [v.duration_tree]).encode("latin1")))
    for k, a in (("REALIGNMENT_C_PDF", v.ral_c_pdf), ("REALIGNMENT_C_TREE", v.ral_c_tree),
                 ("REALIGNMENT_S_PDF", v.ral_s_pdf), ("REALIGNMENT_S_TREE", v.ral_s_tree)):
        if a:
            chunks.append((k, a))
    for nm in v.stream_names:
        s = v.streams[nm]
        wb = [(" ".join([str(len(w))] + [repr(float(x)) if x not in (0, 1, -1) else f"{x:.1f}" for x in w]) + "\n").encode()
              for w in s.windows]
        chunks.append((f"STREAM_WIN[{nm}]", wb))
    for nm in v.stream_names:
        s = v.streams[nm]
        chunks.append((f"STREAM_PDF[{nm}]", _pdf_bytes(s.pdfs)))
    for nm in v.stream_names:
        s = v.streams[nm]
        chunks.append((f"STREAM_TREE[{nm}]", format_tree_block(s.questions.qs, s.trees).encode("latin1")))
    for nm in v.stream_names:
        s = v.streams[nm]
        if s.available_range is not None:
            chunks.append((f"AVAILABLE_RANGE_PDF[{nm}]", struct.pack("<i", 1) + s.available_range.astype("<f4").tobytes()))

    # monta [POSITION] e [DATA]
    pos_lines, data, cur = [], b"", 0
    for key, c in chunks:
        parts = c if isinstance(c, list) else [c]
        rngs = []
        for p in parts:
            rngs.append(f"{cur}-{cur + len(p) - 1}")
            data += p
            cur += len(p)
        pos_lines.append(f"{key}:{','.join(rngs)}")

    # cabeçalho: mantém linhas originais de [GLOBAL] e [STREAM]
    hl, keep, sec = [], [], None
    for line in v.header_lines:
        if line.startswith("[") and line.endswith("]"):
            sec = line[1:-1]
            if sec in ("POSITION", "DATA"):
                continue
        if sec in ("POSITION", "DATA") or line == "":
            continue
        hl.append(line)
    header = "\n".join(hl) + "\n[POSITION]\n" + "\n".join(pos_lines) + "\n[DATA]\n"
    return header.encode("utf-8") + data
