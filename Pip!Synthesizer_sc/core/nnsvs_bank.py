"""Suporte NNSVS / ENUNU: modelos treinados no enunu_training_kit (timelag + duração + acústico + vocoder).

Fluxo (igual ao ENUNU): notas → UST temporário → utaupy (ust2hts + tabela kana→fonemas) → labels HTS → nnsvs.svs.SPSVS.
Dependências opcionais (só precisas delas para cantores NNSVS): torch, nnsvs, nnmnkwii, utaupy, hydra-core, omegaconf.
"""
from __future__ import annotations

import hashlib
import os
import tempfile
import threading

import sys

import numpy as np

from core.synth import SR


from core.diffsinger import Cancelled  # noqa: E402  (mesma exceção que o resto do motor apanha)

def _fix_std():
    """Com pythonw (sem consola) sys.stdout/stderr são None e o tqdm/logging do nnsvs rebentam em .write()."""
    for n in ("stdout", "stderr"):
        if getattr(sys, n) is None:
            setattr(sys, n, open(os.devnull, "w", encoding="utf-8"))
    for n in ("__stdout__", "__stderr__"):
        if getattr(sys, n, None) is None:
            setattr(sys, n, getattr(sys, n[2:-2]))


_fix_std()
_PERF = {"cores": None, "threads": None}


def apply_perf(opts: dict, parallel: int = 1):
    """Núcleos do processador (afinidade do processo) e threads de cálculo do torch.

    nn_cores: 0 = todos; nn_threads: 0 = tantos como os núcleos; com frases em paralelo as threads dividem-se."""
    total = os.cpu_count() or 1
    cores = int(opts.get("nn_cores") or 0)
    cores = total if cores <= 0 else min(cores, total)
    if _PERF["cores"] != cores:
        _PERF["cores"] = cores
        try:
            if hasattr(os, "sched_setaffinity"):
                os.sched_setaffinity(0, set(range(cores)))
            elif os.name == "nt":
                import ctypes
                k = ctypes.windll.kernel32
                k.SetProcessAffinityMask(k.GetCurrentProcess(), ctypes.c_size_t((1 << cores) - 1))
        except Exception:  # noqa: BLE001
            pass
    th = int(opts.get("nn_threads") or 0)
    th = cores if th <= 0 else th
    th = max(1, th // max(1, parallel))
    if _PERF["threads"] != th:
        _PERF["threads"] = th
        try:
            import torch
            torch.set_num_threads(th)
        except Exception:  # noqa: BLE001
            pass


def _diffusion_interval(speedup: int, k_step: int) -> int | None:
    """Intervalo do loop intercalado da difusão para «speedup»: ~K/speedup passos.

    speedup <= 1 → None (DDPM completo, todos os passos). O mínimo são 2 passos:
    com 1 só passo o loop fica só em t=0 e o ruído é tratado como limpo (quebra)."""
    speedup, k = int(speedup), int(k_step)
    if speedup <= 1 or k <= 0:
        return None
    return max(1, min(speedup, max(1, k // 2)))


def _mgc_interval(steps: int, k_step: int) -> int | None:
    """«diffusion_steps» → intervalo do loop intercalado (como o N-Editor).

    steps >= K → None (DDPM completo, qualidade máxima). O mínimo são 2 passos:
    com 1 só passo o loop fica só em t=0 e o ruído é tratado como limpo (quebra)."""
    steps, k = int(steps), int(k_step)
    if steps <= 0 or k <= 0 or steps >= k:
        return None
    return max(1, k // max(2, steps))


def _bind_eta1_sampler(g, extract_fn):
    """Substitui o p_sample_plms (PLMS do nnsvs) pelo amostrador η=1 do N-Editor.

    É o que elimina o ruído («ventoinha») dos renders NNSVS com poucos passos: o
    PLMS do nnsvs (1) não faz clamp do x0 a [-1,1] (o DDPM usa clip_denoised=True)
    e (2) devolve x inalterado na chamada final (t=0), deixando passar o ruído
    σ(t=0). Aqui o x0 é clampado e a chamada final devolve o x0 previsto; o η=1
    ancestral intercalado injeta ruído novo a cada passo, como o DDPM (interval=1
    é distribuição idêntica ao DDPM)."""
    import types

    import torch

    @torch.no_grad()
    def eta1_step(self, x, t, interval, cond):
        t_prev = torch.max(t - interval, torch.zeros_like(t))
        a_t = extract_fn(self.alphas_cumprod, t, x.shape)
        a_prev = extract_fn(self.alphas_cumprod, t_prev, x.shape)
        sqrt_a_t = a_t.sqrt()
        sqrt_one_minus_a_t = (1 - a_t).sqrt().clamp(min=1e-8)
        noise_pred = self.denoise_fn(x, t, cond=cond)
        x0_hat = ((x - sqrt_one_minus_a_t * noise_pred) / sqrt_a_t).clamp(-1.0, 1.0)
        if bool((t == 0).all()):
            return x0_hat
        eps_eff = (x - sqrt_a_t * x0_hat) / sqrt_one_minus_a_t
        sigma2 = ((1 - a_prev) / (1 - a_t)).clamp(min=0.0) \
            * (1 - a_t / a_prev).clamp(min=0.0)
        dir_coef = (1 - a_prev - sigma2).clamp(min=0.0).sqrt()
        return (a_prev.sqrt() * x0_hat + dir_coef * eps_eff
                + sigma2.sqrt() * torch.randn_like(x))

    g.p_sample_plms = types.MethodType(eta1_step, g)


def apply_speedup(svs, speedup: int, targets: str = "bap", mgc_steps: int = 0):
    """Passos da difusão do modelo acústico (~K/speedup passos; 1 = todos os passos).

    targets: «bap» (padrão do N-Editor: só a aperiodicidade acelera e o mgc fica em
    qualidade total), «all» (as duas correntes) ou «mgc». As correntes sem
    aceleração ficam em DDPM completo, com o amostrador original do nnsvs.

    mgc_steps: passos de difusão do mgc (como o «diffusion_steps» do N-Editor).
    0 = deixa o mgc conforme «targets» (DDPM completo com «bap»); >0 = η=1 com
    ~mgc_steps passos (5 = leggeri, ~20× mais rápido que os 100 passos do DDPM)."""
    am = getattr(svs, "acoustic_model", None)
    if am is None:
        return
    try:
        from nnsvs.diffsinger.diffusion import GaussianDiffusion, extract
    except Exception:  # noqa: BLE001 (nnsvs sem difusão: deixa como está)
        return
    targets = (targets or "bap").lower()
    mgc_steps = int(mgc_steps or 0)
    for name, m in am.named_modules():
        if not isinstance(m, GaussianDiffusion):
            continue
        short = name.rsplit(".", 1)[-1]
        k = getattr(m, "K_step", 100) or 100
        if mgc_steps > 0 and "mgc" in short:
            interval = _mgc_interval(mgc_steps, k)
        elif targets == "all" or targets in short:
            interval = _diffusion_interval(speedup, k)
        else:
            interval = None
        if interval is None:
            m.pndm_speedup = None                    # DDPM completo (todos os passos)
            m.__dict__.pop("p_sample_plms", None)    # volta ao amostrador da classe
        else:
            _bind_eta1_sampler(m, extract)
            m.pndm_speedup = interval


# ──────────────────────────────────────────────────────────────────
# ONNX Runtime como denoiser da difusão (CPU ~2,4× mais rápido por passo)
# ──────────────────────────────────────────────────────────────────

def _denoiser_hash(module) -> str:
    """Hash dos pesos do denoiser: chave da cache ONNX (muda se o modelo mudar)."""
    h = hashlib.blake2b(digest_size=12)
    for k, v in module.state_dict().items():
        h.update(k.encode("utf-8"))
        h.update(v.detach().cpu().numpy().tobytes())
    return h.hexdigest()


def _export_denoiser_onnx(denoiser, out_path: str) -> None:
    """Exporta o DiffNet para ONNX com o comprimento T dinâmico (uma vez por pesos)."""
    import torch
    denoiser = denoiser.eval()
    in_dim = int(denoiser.in_dim)
    hidden = int(denoiser.residual_layers[0].conditioner_projection.weight.shape[1])
    spec = torch.randn(1, 1, in_dim, 64)
    step = torch.full((1,), 1, dtype=torch.long)
    cond = torch.randn(1, hidden, 64)
    tmp = f"{out_path}.{os.getpid()}.{threading.get_ident()}.tmp"
    kw = dict(input_names=["spec", "step", "cond"], output_names=["noise"],
              dynamic_axes={"spec": {3: "T"}, "cond": {2: "T"}, "noise": {3: "T"}},
              opset_version=17)
    try:
        with torch.no_grad():
            try:
                torch.onnx.export(denoiser, (spec, step, cond), tmp, dynamo=False, **kw)
            except TypeError:   # torch antigo: sem o argumento dynamo
                torch.onnx.export(denoiser, (spec, step, cond), tmp, **kw)
        os.replace(tmp, out_path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


class _OnnxDenoiser:
    """Denoiser em ONNX Runtime com a mesma chamada (spec, step, cond=…) do torch.

    Se a sessão falhar, cai para o denoiser torch original."""

    def __init__(self, session, torch_denoiser):
        self._sess = session
        self._torch = torch_denoiser

    def __call__(self, spec, step, cond=None):
        import torch
        try:
            out = self._sess.run(None, {"spec": spec.detach().contiguous().numpy(),
                                        "step": step.detach().contiguous().numpy(),
                                        "cond": cond.detach().contiguous().numpy()})[0]
            return torch.from_numpy(out)
        except Exception:  # noqa: BLE001 (tenta o torch antes de rebentar)
            return self._torch(spec, step, cond=cond)


def apply_onnx_denoiser(svs) -> bool:
    """Passa os denoisers da difusão para ONNX Runtime (aceleração da CPU).

    Exporta para ~/.pip_synth/onnx_denoiser/ (chave = hash dos pesos) e só tenta
    uma vez por instância do modelo. Se faltar onnxruntime/onnx ou a exportação
    falhar, fica tudo como estava (torch) — a síntese nunca falha por isto."""
    am = getattr(svs, "acoustic_model", None)
    if am is None or getattr(svs, "_pip_onnx", False):
        return False
    svs._pip_onnx = True     # uma tentativa por instância (não repete a cada frase)
    try:
        import onnxruntime as ort
        import torch
        from nnsvs.diffsinger.diffusion import GaussianDiffusion
    except Exception:  # noqa: BLE001
        return False
    root = os.path.join(os.path.expanduser("~"), ".pip_synth", "onnx_denoiser")
    wrapped = False
    try:
        os.makedirs(root, exist_ok=True)
        for _name, m in am.named_modules():
            if not isinstance(m, GaussianDiffusion):
                continue
            den = m.denoise_fn
            if not isinstance(den, torch.nn.Module):
                continue      # já trocado
            try:
                path = os.path.join(root, f"{_denoiser_hash(den)}.onnx")
                if not os.path.isfile(path):
                    _export_denoiser_onnx(den, path)
                so = ort.SessionOptions()
                so.log_severity_level = 3
                sess = ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])
            except Exception:  # noqa: BLE001 (sem aceleração: fica o torch)
                continue
            # atribuir um não-Module a um atributo de módulo: tirar de _modules primeiro
            m._modules.pop("denoise_fn", None)
            m.denoise_fn = _OnnxDenoiser(sess, den)
            wrapped = True
    except Exception:  # noqa: BLE001
        return wrapped
    return wrapped


def find_model_dir(path: str) -> str | None:
    """Pasta que tem qst.hed + timelag_model.pth (a própria ou uma subpasta até 3 níveis)."""
    base = path.rstrip("/\\")
    for root, dirs, files in os.walk(base):
        if root[len(base):].count(os.sep) > 3:
            dirs[:] = []
            continue
        if "qst.hed" in files and "timelag_model.pth" in files:
            return root
    return None


def _bank_path(root: str, value: str | None, base: str | None = None) -> str | None:
    """Resolve um caminho relativo do enuconfig sem permitir sair da pasta do banco."""
    if not value:
        return None
    root = os.path.realpath(root)
    base = os.path.realpath(base or root)
    path = os.path.realpath(os.path.join(base, str(value).replace("\\", os.sep)))
    try:
        if os.path.commonpath((root, path)) != root:
            return None
    except ValueError:
        return None
    return path


def _enunu_layout(root: str) -> dict:
    """Lê os caminhos de um banco ENUNU nativo (checkpoints separados por modelo)."""
    config_path = os.path.join(root, "enuconfig.yaml")
    try:
        import yaml
    except ImportError as e:
        raise RuntimeError("Falta PyYAML para ler o enuconfig.yaml deste banco ENUNU.") from e
    try:
        with open(config_path, encoding="utf-8-sig") as f:
            config = yaml.safe_load(f)
    except (OSError, yaml.YAMLError) as e:
        raise RuntimeError(f"Não consegui ler o enuconfig.yaml: {e}") from e
    if not isinstance(config, dict):
        raise RuntimeError("O enuconfig.yaml não contém uma configuração válida.")

    model_root = _bank_path(root, config.get("model_dir"))
    stats_root = _bank_path(root, config.get("stats_dir"))
    question = _bank_path(root, config.get("question_path"))
    if not model_root or not stats_root or not question:
        raise RuntimeError("O enuconfig.yaml precisa indicar model_dir, stats_dir e question_path dentro do banco.")

    models = {}
    for kind in ("timelag", "duration", "acoustic"):
        options = config.get(kind) or {}
        if not isinstance(options, dict):
            raise RuntimeError(f"A secção «{kind}» do enuconfig.yaml é inválida.")
        model_dir = os.path.join(model_root, kind)
        checkpoint = _bank_path(root, options.get("checkpoint", "latest.pth"), model_dir)
        scaler_in = os.path.join(stats_root, f"in_{kind}_scaler.joblib")
        scaler_out = os.path.join(stats_root, f"out_{kind}_scaler.joblib")
        models[kind] = {
            "config": os.path.join(model_dir, "model.yaml"),
            "checkpoint": checkpoint,
            "scaler_in": scaler_in,
            "scaler_out": scaler_out,
        }
    return {"config": config, "model_root": model_root, "question": question, "models": models}


def _is_enunu_bank(path: str) -> bool:
    return os.path.isdir(path) and os.path.isfile(os.path.join(path, "enuconfig.yaml"))


def is_nnsvs(path: str) -> bool:
    return os.path.isdir(path) and (find_model_dir(path) is not None or _is_enunu_bank(path))


def _link_or_copy(src: str, dst: str) -> None:
    try:
        os.link(src, dst)
    except OSError:
        import shutil
        shutil.copy2(src, dst)


def _prepare_enunu_model(root: str, layout: dict, out_dir: str) -> list[str]:
    """Adapta o formato ENUNU ao diretório de inferência esperado por nnsvs.SPSVS."""
    import joblib
    import yaml

    config = layout["config"]
    sources = [os.path.join(root, "enuconfig.yaml"), layout["question"]]
    os.makedirs(out_dir, exist_ok=True)
    _link_or_copy(layout["question"], os.path.join(out_dir, "qst.hed"))

    converted_models = {}
    for kind, files in layout["models"].items():
        for label, src in files.items():
            if not src or not os.path.isfile(src):
                raise RuntimeError(f"Banco ENUNU incompleto: não encontrei {label} de {kind}: {src or '(caminho inválido)'}")
            sources.append(src)
        with open(files["config"], encoding="utf-8-sig") as f:
            model_config = yaml.safe_load(f)
        if not isinstance(model_config, dict) or not isinstance(model_config.get("netG"), dict):
            raise RuntimeError(f"Configuração de modelo ENUNU inválida: {files['config']}")
        converted_models[kind] = model_config
        _link_or_copy(files["checkpoint"], os.path.join(out_dir, f"{kind}_model.pth"))

        try:
            scaler_in = joblib.load(files["scaler_in"])
            scaler_out = joblib.load(files["scaler_out"])
        except Exception as e:
            raise RuntimeError(f"Não consegui ler os scalers de {kind} do banco ENUNU: {e}") from e
        if not all(hasattr(scaler_in, attr) for attr in ("min_", "scale_")):
            raise RuntimeError(f"Scaler de entrada de {kind} não é compatível com NNSVS.")
        if not all(hasattr(scaler_out, attr) for attr in ("mean_", "var_", "scale_")):
            raise RuntimeError(f"Scaler de saída de {kind} não é compatível com NNSVS.")
        for suffix, value in (("min", scaler_in.min_), ("scale", scaler_in.scale_)):
            np.save(os.path.join(out_dir, f"in_{kind}_scaler_{suffix}.npy"), np.asarray(value))
        for suffix, value in (("mean", scaler_out.mean_), ("var", scaler_out.var_),
                              ("scale", scaler_out.scale_)):
            np.save(os.path.join(out_dir, f"out_{kind}_scaler_{suffix}.npy"), np.asarray(value))

    acoustic_options = config.get("acoustic") or {}
    converted_models["acoustic"].update({
        "subphone_features": acoustic_options.get("subphone_features", "coarse_coding"),
        "relative_f0": bool(acoustic_options.get("relative_f0", False)),
        "force_clip_input_features": True,
    })
    for kind, model_config in converted_models.items():
        with open(os.path.join(out_dir, f"{kind}_model.yaml"), "w", encoding="utf-8") as f:
            yaml.safe_dump(model_config, f, sort_keys=False, allow_unicode=True)

    global_config = {
        "feature_type": config.get("feature_type", "world"),
        "sample_rate": int(config.get("sample_rate", 48000)),
        "frame_period": float(config.get("frame_period", 5)),
        "log_f0_conditioning": bool(config.get("log_f0_conditioning", True)),
        "timelag": {
            "allowed_range": (config.get("timelag") or {}).get("allowed_range", [-20, 19]),
            "allowed_range_rest": (config.get("timelag") or {}).get("allowed_range_rest", [-40, 39]),
            "force_clip_input_features": True,
        },
        "duration": {"force_clip_input_features": True},
        "acoustic": {
            "relative_f0": bool(acoustic_options.get("relative_f0", False)),
        },
    }
    with open(os.path.join(out_dir, "config.yaml"), "w", encoding="utf-8") as f:
        yaml.safe_dump(global_config, f, sort_keys=False, allow_unicode=True)
    return sources


def read_meta(root: str) -> dict:
    meta = {"name": "", "author": "", "description": ""}
    yaml_path = os.path.join(root, "character.yaml")
    try:
        import yaml
    except ImportError:
        yaml = None
    if yaml is not None:
        try:
            with open(yaml_path, encoding="utf-8-sig") as f:
                data = yaml.safe_load(f)
            if isinstance(data, dict):
                for key in meta:
                    if data.get(key):
                        meta[key] = str(data[key])
        except (OSError, yaml.YAMLError):
            pass
    cp = os.path.join(root, "character.txt")
    if os.path.isfile(cp):
        from core.voicebank import decode_text, parse_config
        with open(cp, "rb") as f:
            m, _ = parse_config(decode_text(f.read()))
        for k in ("name", "author", "description"):
            if m.get(k) and not meta[k]:
                meta[k] = m[k]
    meta["name"] = meta["name"] or os.path.basename(root.rstrip("/\\"))
    return meta


def _find_table(root: str, model_dir: str) -> str | None:
    """Tabela kana→fonemas: a que o enuconfig.yaml indica, ou a primeira *.table encontrada."""
    for d in (model_dir, root):
        for name in ("enuconfig.yaml", "enunu.yaml"):
            p = os.path.join(d, name)
            if os.path.isfile(p):
                try:
                    import yaml
                    with open(p, encoding="utf-8") as f:
                        t = (yaml.safe_load(f) or {}).get("table_path")
                    if t:
                        for b in (d, root, model_dir):
                            c = _bank_path(root, t, b)
                            if os.path.isfile(c):
                                return c
                except Exception:
                    pass
    for d in (model_dir, root):
        p = os.path.join(d, "kana2phonemes.table")
        if os.path.isfile(p):
            return p
    for d in (model_dir, root):
        for r, _, files in os.walk(d):
            for fn in files:
                if fn.lower().endswith(".table"):
                    return os.path.join(r, fn)
    return None


_EXT_LOCK = threading.Lock()   # o editor corre com sys.argv/cwd globais: serializa entre frases paralelas


def _timing_editor_path(root: str):
    """Caminho do timing_editor declarado em «enuconfig.yaml» (aliases %v = pasta do voicebank), como no ENUNU."""
    cfg = os.path.join(root, "enuconfig.yaml")
    if not os.path.isfile(cfg):
        return None
    p = None
    try:
        import yaml
        with open(cfg, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        p = (data.get("extensions") or {}).get("timing_editor")
    except Exception:   # noqa: BLE001  (yaml inválido/ausente → leitura à mão da chave)
        try:
            in_ext = False
            with open(cfg, encoding="utf-8") as f:
                for line in f:
                    s = line.split("#", 1)[0].rstrip()
                    if not s.strip():
                        continue
                    if not s.startswith((" ", "\t")):
                        in_ext = s.strip().startswith("extensions")
                        continue
                    if in_ext and s.strip().startswith("timing_editor"):
                        p = s.split(":", 1)[1].strip().strip("\"'")
                        break
        except Exception:   # noqa: BLE001
            return None
    if not p:
        return None
    p = str(p).replace("%v", root)     # %e/%u (ENUNU/UTAU) não aplicam-se aqui
    return p if os.path.isfile(p) else None


def _run_extension_inprocess(path: str, argv):
    """Corre um script.py de extensão como o ENUNU (runpy, argv/cwd/pasta do script iguais ao subprocess)."""
    import runpy
    script_dir = os.path.dirname(os.path.abspath(path))
    old_argv, old_cwd, old_path = sys.argv, os.getcwd(), list(sys.path)
    old_modules = set(sys.modules)
    sys.argv = [path] + list(argv)
    sys.path.insert(0, script_dir)
    os.chdir(script_dir)
    try:
        runpy.run_path(path, run_name="__main__")
    except SystemExit as e:
        if e.code not in (None, 0):
            raise RuntimeError(f"timing_editor terminou com o código {e.code}") from e
    finally:
        sys.argv = old_argv
        sys.path[:] = old_path
        os.chdir(old_cwd)
        for name in set(sys.modules) - old_modules:
            mf = getattr(sys.modules.get(name), "__file__", None) or ""
            if os.path.abspath(mf).startswith(script_dir + os.sep):
                del sys.modules[name]


class NNSVSBank:
    kind = "nnsvs"
    LEAD = 0.25     # s de silêncio antes/depois de cada frase (rest do ENUNU)
    GAP = 1.0       # s de pausa que separa frases

    def __init__(self, root: str):
        self.root = root
        self._adapter_tmp = None
        self._source_files: list[str] = []
        legacy_model_dir = find_model_dir(root)
        if legacy_model_dir:
            self.model_dir = legacy_model_dir
        elif _is_enunu_bank(root):
            layout = _enunu_layout(root)
            self._adapter_tmp = tempfile.TemporaryDirectory(prefix="pip_enunu_")
            try:
                self._source_files = _prepare_enunu_model(root, layout, self._adapter_tmp.name)
            except Exception:
                self._adapter_tmp.cleanup()
                self._adapter_tmp = None
                raise
            self.model_dir = self._adapter_tmp.name
        else:
            self.model_dir = None
        if not self.model_dir:
            raise RuntimeError("Pasta NNSVS inválida (falta qst.hed / timelag_model.pth).")
        self.table = _find_table(root, self.model_dir)
        self.timing_editor = _timing_editor_path(root)
        if self._source_files and self.table:
            self._source_files.append(self.table)
        if self._source_files and self.timing_editor:
            self._source_files.append(self.timing_editor)
        self.meta = read_meta(root)
        self._svs: dict[int, object] = {}
        self._locks: dict[int, threading.Lock] = {}
        self._cache: dict[str, np.ndarray] = {}

    name = property(lambda self: self.meta["name"])
    source = None
    image = None   # o retrato vem da pasta (library.image); o main_window pede este atributo

    def signature(self) -> str:
        if self._source_files:
            h = hashlib.blake2b(digest_size=12)
            for path in sorted(set(self._source_files)):
                try:
                    st = os.stat(path)
                    h.update(f"{path}|{st.st_mtime_ns}|{st.st_size}".encode("utf-8"))
                except OSError:
                    h.update(f"{path}|missing".encode("utf-8"))
            return f"{os.path.abspath(self.root)}|{h.hexdigest()}"
        st = os.stat(os.path.join(self.model_dir, "vocoder_model.pth")) if os.path.isfile(
            os.path.join(self.model_dir, "vocoder_model.pth")) else None
        try:
            te = os.stat(self.timing_editor).st_mtime_ns if self.timing_editor else 0
        except OSError:
            te = 0
        return f"{self.model_dir}|{st.st_mtime_ns if st else 0}|{te}"

    def svs(self, slot: int = 0):
        _fix_std()
        self._locks.setdefault(slot, threading.Lock())
        if slot not in self._svs:
            try:
                import torch  # noqa: F401
                from nnsvs.svs import SPSVS
            except ImportError as e:
                raise RuntimeError("Faltam pacotes para NNSVS: pip install torch nnsvs nnmnkwii utaupy hydra-core "
                                   f"omegaconf ({e})")
            try:
                self._svs[slot] = SPSVS(self.model_dir, device="cpu")
            except Exception as e:  # noqa: BLE001
                msg = str(e)
                for mod, repo in (("usfgan", "https://github.com/nnsvs/HN-UnifiedSourceFilterGAN"),
                                  ("wavehax", "https://github.com/chomeyama/wavehax")):
                    if mod in msg:
                        raise RuntimeError(f"Falta o vocoder «{mod}» deste modelo. Feche e volte a abrir o "
                                           f"iniciar.bat (instala-o sozinho) ou use: pip install {repo}/archive/HEAD.zip "
                                           f"--no-deps --no-build-isolation") from e
                raise
        if self.timing_editor:
            self._install_timing_editor(self._svs[slot])
        return self._svs[slot]

    def _install_timing_editor(self, svs):
        """Envolve o predict_timing para correr o timing_editor do enuconfig entre a duração prevista e o acústico."""
        if getattr(svs, "_pip_timing_editor", False):
            return
        svs._pip_timing_editor = True
        orig = svs.predict_timing

        def wrapped(labels, _orig=orig, _bank=self):
            timed = _orig(labels)
            try:
                return _bank._apply_timing_editor(labels, timed)
            except Exception as e:  # noqa: BLE001 — editor opcional: erro não pode matar a síntese
                if os.path.isfile(_DEBUG_FLAG):
                    try:
                        d = os.path.join(os.path.dirname(_DEBUG_FLAG), "nnsvs_debug")
                        os.makedirs(d, exist_ok=True)
                        with open(os.path.join(d, "erro.txt"), "a", encoding="utf-8") as f:
                            f.write(f"timing_editor: {type(e).__name__}: {e}\n")
                    except Exception:   # noqa: BLE001
                        pass
                return timed

        svs.predict_timing = wrapped

    def _apply_timing_editor(self, score_labels, timed):
        """Como o ENUNU edit_timing: mono_score (partitura) + mono_timing (modelo) → script do voicebank →
        tempos corrigidos copiados de volta para as labels full → round_ ao frame."""
        from nnsvs.io.hts import full_to_mono
        path = self.timing_editor
        if not path or not os.path.isfile(path):
            return timed
        with tempfile.TemporaryDirectory(prefix="pip_te_") as td:
            ps, pt = os.path.join(td, "score.lab"), os.path.join(td, "timing.lab")
            with open(ps, "w", encoding="utf-8", newline="\n") as f:
                f.write(str(full_to_mono(score_labels)))
            with open(pt, "w", encoding="utf-8", newline="\n") as f:
                f.write(str(full_to_mono(timed)))
            with _EXT_LOCK:
                _run_extension_inprocess(path, ["--mono_score", ps, "--mono_timing", pt])
            rows = []
            with open(pt, encoding="utf-8") as f:
                for line in f:
                    c = line.split()
                    if len(c) >= 2:
                        rows.append((int(c[0]), int(c[1])))
        if len(rows) != len(timed):
            return timed
        # Só os tempos mudam (merge_mono_time_change_to_full); os contextos full ficam como estão.
        timed.start_times = [a for a, _ in rows]
        timed.end_times = [b for _, b in rows]
        return timed.round_()


def _phrases(notes, spb):
    notes = sorted(notes, key=lambda n: n.start)
    out, cur = [], []
    for n in notes:
        if cur and (n.start - cur[-1].end) * spb >= NNSVSBank.GAP:
            out.append(cur)
            cur = []
        cur.append(n)
    if cur:
        out.append(cur)
    return out


def _lyric_keys(phrase):
    """Notas com fonemas à mão → chave própria na tabela (zzph1, zzph2…)."""
    keys, extra = {}, {}
    for n in phrase:
        ph = (getattr(n, "phonemes", "") or "").strip()
        if ph and ph not in keys:
            keys[ph] = f"zzph{len(keys) + 1}"
            extra[keys[ph]] = ph
    return keys, extra


def _write_ust(path, phrase, tempo, spb, lead, keys=None):
    ticks = lambda beats: max(1, int(round(beats * 480)))
    lines = ["[#SETTING]", f"Tempo={tempo:.2f}", "Tracks=1", "ProjectName=pip", "Mode2=True"]
    k = 0

    def add(length, lyric, num):
        nonlocal k
        lines.extend([f"[#{k:04d}]", f"Length={length}", f"Lyric={lyric}", f"NoteNum={num}",
                      "PreUtterance=", "Intensity=100", "Moduration=0"])
        k += 1
    add(ticks(lead / spb), "R", 60)
    for i, n in enumerate(phrase):
        if i:
            gap = n.start - phrase[i - 1].end
            if gap > 1e-3:
                add(ticks(gap), "R", 60)
        ph = (getattr(n, "phonemes", "") or "").strip()
        add(ticks(n.length), (keys or {}).get(ph) if ph else ((n.lyric or "あ").strip() or "あ"), int(n.pitch))
    add(ticks(lead / spb), "R", 60)
    lines.append("[#TRACKEND]")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def _ust_to_hts(utaupy, ust, lab, table):
    """UST → label HTS com o utaupy; as versões do utaupy diferem, por isso tenta as variantes conhecidas."""
    import importlib
    errs = []
    try:   # API usada pelo próprio nnsvs (utils/run_svs.py)
        from utaupy.utils import ust2hts as _u2h
        _u2h(ust, lab, table, strict_sinsy_style=False, as_mono=False)
        return
    except Exception as e:  # noqa: BLE001
        errs.append(f"utaupy.utils.ust2hts: {type(e).__name__}: {e}")
    for modname, fn in (("utaupy.ust2hts", "ust2hts"), ("utaupy.utauplugin2hts", "utauplugin2hts"),
                        ("utaupy.ust2hts", "ust2hts_for_enunu")):
        try:
            mod = importlib.import_module(modname)
        except Exception as e:  # noqa: BLE001
            errs.append(f"{modname}: {e}")
            continue
        f = getattr(mod, fn, None)
        if f is None:
            errs.append(f"{modname} não tem {fn}")
            continue
        try:
            if fn == "utauplugin2hts":
                plugin = utaupy.utauplugin.load(ust)
                f(plugin, table, lab, strict_sinsy_style=False)
            else:
                f(ust, lab, table, strict_sinsy_style=False)
            return
        except Exception as e:  # noqa: BLE001
            errs.append(f"{modname}.{fn}: {type(e).__name__}: {e}")
    raise RuntimeError("Não consegui converter UST → HTS com o utaupy ("
                       + getattr(utaupy, "__version__", "?") + "):\n" + "\n".join(errs))


_DEBUG_FLAG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "nnsvs_debug.txt")
_dbg_n = [0]


def _debug_dump(svs, phrase, tempo, ust_text, lab_text, labels):
    """Diagnóstico: se existir «nnsvs_debug.txt» na pasta do programa, guarda por frase o UST enviado, as etiquetas
    da partitura e as etiquetas com os tempos previstos pelo modelo, em «nnsvs_debug/»."""
    if not os.path.isfile(_DEBUG_FLAG):
        return
    try:
        d = os.path.join(os.path.dirname(_DEBUG_FLAG), "nnsvs_debug")
        os.makedirs(d, exist_ok=True)
        _dbg_n[0] += 1
        base = os.path.join(d, f"frase{_dbg_n[0]:03d}_{int(phrase[0].start * 1000)}")
        with open(base + "_enviado.ust", "w", encoding="utf-8") as f:
            f.write(ust_text)
        with open(base + "_partitura.lab", "w", encoding="utf-8") as f:
            f.write(lab_text)
        with open(base + "_notas.txt", "w", encoding="utf-8") as f:
            f.write(f"tempo={tempo}\n")
            for n in phrase:
                f.write(f"start={n.start:.4f} len={n.length:.4f} pitch={n.pitch} lyric={n.lyric} ph={n.phonemes}\n")
        timed = svs.predict_timing(labels)
        with open(base + "_previsto.lab", "w", encoding="utf-8") as f:
            f.write(str(timed))
    except Exception as e:  # noqa: BLE001
        try:
            with open(os.path.join(os.path.dirname(_DEBUG_FLAG), "nnsvs_debug", "erro.txt"), "a", encoding="utf-8") as f:
                f.write(f"{type(e).__name__}: {e}\n")
        except Exception:  # noqa: BLE001
            pass


_VOWELS = {"a", "i", "u", "e", "o", "A", "I", "U", "E", "O"}
_NOT_CONS = _VOWELS | {"pau", "sil", "cl", "N", "br", "xx"}
_CONS_MIN = 0.03   # s que a consoante mantém, no mínimo


def _ph_of(ctx: str) -> str:
    a = ctx.find("-")
    b = ctx.find("+", a + 1)
    return ctx[a + 1:b] if 0 <= a < b else ""


def _enforce_min_vowel(labels, min_s: float):
    """Vogais com menos de min_s ganham tempo da consoante anterior; o total da nota não muda."""
    st, en, cx = labels.start_times, labels.end_times, labels.contexts
    need_t, cmin = int(min_s * 1e7), int(_CONS_MIN * 1e7)
    for i in range(1, len(cx)):
        if _ph_of(cx[i]) not in _VOWELS or _ph_of(cx[i - 1]) in _NOT_CONS or en[i - 1] != st[i]:
            continue
        need = need_t - (en[i] - st[i])
        give = min(need, (en[i - 1] - st[i - 1]) - cmin)
        if need > 0 and give > 0:
            en[i - 1] -= give
            st[i] -= give
    return labels


def _align_vowels(score, timed):
    """A vogal de cada nota começa no início da nota e a consoante vem antes (estilo UTAU / N-Editor).

    O modelo põe as vogais, em média, ~57 ms depois do início da nota, o que as encurta. Aqui a vogal recua até
    ao início da nota (tempo da partitura) e a consoante recua com ela, mantendo a sua duração; o fim da vogal
    anterior encurta no mesmo valor. As fronteiras continuam contíguas e o total não muda."""
    sc = list(score.start_times)
    st, en, cx = timed.start_times, timed.end_times, timed.contexts
    if len(sc) != len(st):
        return timed
    prev_min = int(0.04 * 1e7)
    cmin = int(_CONS_MIN * 1e7)
    for i in range(1, len(cx)):
        if _ph_of(cx[i]) not in _VOWELS:
            continue
        target = sc[i]
        if st[i] <= target + 10000:      # já está na batida (ou antes)
            continue
        c = i - 1
        has_c = _ph_of(cx[c]) not in _NOT_CONS and en[c] == st[i] and c >= 1
        if has_c:
            cdur = en[c] - st[c]
            floor = st[c - 1] + min(prev_min, en[c - 1] - st[c - 1])   # não aperta mais o que já é curto
            new_c = max(target - cdur, floor)
            if new_c >= st[c] or new_c > target - cmin:
                continue
            en[c - 1] = new_c
            st[c] = new_c
            en[c] = target
            st[i] = target
        else:
            new_b = max(target, st[c] + min(prev_min, en[c] - st[c]))
            if new_b >= st[i]:
                continue
            en[c] = new_b
            st[i] = new_b
    return timed


# ──────────────────────────────────────────────────────────────────
# Silenciar o ruído do modelo nos restos (como o N-Editor)
# ──────────────────────────────────────────────────────────────────

def _mute_rests(wav, sr, phrase, tempo):
    """Silencia o ruído do modelo nos restos (inicial, final e gaps), como o N-Editor.

    O NNSVS gera ruído (não silêncio) nos restos: no resto final da frase, no resto
    inicial (sem contexto anterior) e nos gaps longos entre notas. Sem isto, os
    renders saem com «hiss» nas pausas. As respirações são preservadas pelo gate:
    blocos curtos (< 900 ms) com silêncio antes são respiração; o resto é ruído."""
    if wav is None or wav.size == 0 or not phrase:
        return wav
    spb = 60.0 / float(tempo or 120.0)
    lead = NNSVSBank.LEAD
    base = float(phrase[0].start)
    # tempos das notas dentro de w: o UST tem um rest de LEAD s antes da primeira nota
    sung = []
    for n in phrase:
        if int(getattr(n, "pitch", 0) or 0) <= 0:
            continue
        sung.append((lead + (float(n.start) - base) * spb,
                     lead + (float(n.end) - base) * spb))
    if not sung:
        return wav
    n = int(wav.shape[0])
    fade = max(1, int(round(sr * 0.008)))
    out = wav.copy()
    # RMS de referência (só as notas cantadas): base do gate relativo
    parts = [wav[max(0, int(round(s * sr))):min(n, int(round(e * sr)))] for s, e in sung]
    parts = [p for p in parts if p.size]
    if not parts:
        return wav
    ref = float(np.sqrt(np.mean(np.square(np.concatenate(parts)))))
    if ref <= 0.0:
        return wav
    on = ref * 10.0 ** (-32.0 / 20.0)
    off = ref * 10.0 ** (-42.0 / 20.0)
    hop = max(1, int(round(sr * 0.010)))   # envelope em frames de 10 ms

    def keep_from(s_ms, e_ms):
        """Onde começar a silenciar a pausa [s_ms, e_ms): fim da respiração, ou e_ms."""
        i0 = max(0, int(round(s_ms * sr / 1000.0)))
        i1 = min(n, int(round(e_ms * sr / 1000.0)))
        if i1 - i0 < 3 * hop:
            return e_ms
        num = (i1 - i0) // hop
        env = np.sqrt(np.mean(np.square(wav[i0:i0 + num * hop].reshape(num, hop)), axis=1))
        loud = np.nonzero(env >= on)[0]
        if not loud.size:
            return e_ms          # nada a soar → a pausa toda cai
        end = int(loud[-1])      # último bloco, estendido até ao limite off
        while end + 1 < num and env[end + 1] >= off:
            end += 1
        start = int(loud[-1])
        while start - 1 >= 0 and env[start - 1] >= off:
            start -= 1
        dur_ms = (end - start + 1) * 10.0
        gap_ms = (num - 1 - end) * 10.0
        pre = 0.0
        k = start - 1
        while k >= 0 and env[k] < off:
            pre += 10.0
            k -= 1
        win_ms = e_ms - s_ms
        breath = (dur_ms <= 900.0 and gap_ms <= 600.0
                  and (pre >= 120.0 or win_ms < 700.0))
        if not breath:
            return e_ms          # ruído do modelo → a pausa toda cai
        return max(s_ms, s_ms + start * 10.0 - 80.0)

    def mute(s_ms, e_ms, fade_in=False):
        s = max(0, int(round(s_ms * sr / 1000.0)))
        e = min(n, int(round(e_ms * sr / 1000.0)))
        if e - s <= 2 * fade:
            return
        if s > 0:
            # mantém o decay da nota anterior com um fade-out curto
            out[s:s + fade] *= np.linspace(1.0, 0.0, fade, endpoint=False).astype(out.dtype)
            s += fade
        if fade_in:
            # só quando se preserva uma respiração: a fronteira é silêncio
            out[e - fade:e] *= np.linspace(0.0, 1.0, fade, endpoint=False).astype(out.dtype)
            e -= fade
        out[s:e] = 0.0

    # resto final: depois da última nota → silêncio (trailing: sem respiração a guardar)
    mute(sung[-1][1] * 1000.0, n * 1000.0 / sr)
    # resto inicial: o R explícito do UST (LEAD) — silencia sempre: janela curta
    # demais para o gate e não há respiração antes da primeira nota no UST
    if sung[0][0] * 1000.0 >= 200.0:
        mute(0.0, sung[0][0] * 1000.0)
    # gaps longos (>= 800 ms) entre notas → gate que preserva respirações
    for (s1, e1), (s2, _e2) in zip(sung, sung[1:]):
        if (s2 - e1) * 1000.0 < 800.0:
            continue
        k = keep_from(e1 * 1000.0, s2 * 1000.0)
        mute(e1 * 1000.0, k, fade_in=k < s2 * 1000.0)
    return out


def _set_timing_fixes(svs, align: bool, min_ms: int):
    """Embrulha o predict_timing do modelo: alinha vogais à batida e/ou impõe a vogal mínima."""
    if not hasattr(svs, "_pip_predict_timing"):
        svs._pip_predict_timing = svs.predict_timing
    orig = svs._pip_predict_timing
    if not align and min_ms <= 0:
        svs.predict_timing = orig
        return

    def wrapped(labels, *a, **k):
        out = orig(labels, *a, **k)
        try:
            if align:
                out = _align_vowels(labels, out)
            if min_ms > 0:
                out = _enforce_min_vowel(out, min_ms / 1000.0)
        except Exception:  # noqa: BLE001  (nunca estraga a síntese)
            pass
        return out
    svs.predict_timing = wrapped


def _render_phrase(bank: NNSVSBank, phrase, tempo, opts, slot: int = 0):
    spb = 60.0 / tempo
    key = hashlib.sha1(repr((bank.signature(), tempo, [(round(n.start, 4), round(n.length, 4), n.pitch, n.lyric, n.phonemes)
                                                       for n in phrase], opts.get("nn_style", 0), int(opts.get("nn_speedup", 1)),
                                                       str(opts.get("nn_targets", "bap")),
                                                       int(opts.get("nn_mgc_steps", 0)),
                                                       int(opts.get("nn_min_vowel", 0)), bool(opts.get("nn_align_vowel", False)))).encode()).hexdigest()
    if key in bank._cache:
        return bank._cache[key]
    if not bank.table:
        raise RuntimeError("Não encontrei a tabela kana→fonemas (*.table) do modelo.")
    try:
        import utaupy
        from nnmnkwii.io import hts
    except ImportError as e:
        raise RuntimeError(f"Faltam pacotes para NNSVS: pip install utaupy nnmnkwii ({e})")
    with tempfile.TemporaryDirectory() as td:
        ust, lab = os.path.join(td, "in.ust"), os.path.join(td, "in.lab")
        keys, extra = _lyric_keys(phrase)
        table = bank.table
        if extra:   # tabela do modelo + as linhas «chave fonemas» das notas com fonemas à mão
            table = os.path.join(td, "custom.table")
            with open(bank.table, "rb") as f:
                txt = f.read().decode("utf-8", errors="replace")
            with open(table, "w", encoding="utf-8", newline="\n") as f:
                f.write(txt.rstrip("\r\n") + "\n" + "".join(f"{k} {v}\n" for k, v in extra.items()))
        _write_ust(ust, phrase, tempo, spb, NNSVSBank.LEAD, keys)
        _ust_to_hts(utaupy, ust, lab, table)
        labels = hts.HTSLabelFile()
        with open(lab, encoding="utf-8") as f:
            lab_text = f.read()
        for line in lab_text.splitlines():
            labels.append(line.split(), strict=False)
        with open(ust, encoding="utf-8") as f:
            ust_text = f.read()
    svs = bank.svs(slot)
    _debug_dump(svs, phrase, tempo, ust_text, lab_text, labels)
    with bank._locks[slot]:
        apply_speedup(svs, int(opts.get("nn_speedup", 1)), str(opts.get("nn_targets", "bap")),
                      int(opts.get("nn_mgc_steps", 0)))
        apply_onnx_denoiser(svs)
        _set_timing_fixes(svs, bool(opts.get("nn_align_vowel", False)), int(opts.get("nn_min_vowel", 0)))
        wav, sr = svs.svs(labels, vocoder_type="auto", post_filter_type="gv",
                                 style_shift=int(opts.get("nn_style", 0)),
                                 force_fix_vuv=True, dtype=np.float32)
    # O nnsvs devolve int16 (escala PCM) quando consegue converter, ou o float cru
    # quando não consegue (pico > 1: avisa "Unexpected waveform range"). O limiar
    # antigo (>2 → /32768) dividia áudio float legítimo por 32768 e dava silêncio;
    # reescalamos como o ENUNU (adjust_wav_gain_for_float32): int16 → /32768,
    # float só se for mesmo escala int16 (pico > 8).
    w = np.asarray(wav)
    if np.issubdtype(w.dtype, np.integer):
        w = w.astype(np.float32) / 32768.0
    else:
        w = w.astype(np.float32)
        if w.size and float(np.abs(w).max()) > 8.0:
            w = w / 32767.0
    if sr != SR:
        from math import gcd
        from scipy.signal import resample_poly
        g = gcd(int(sr), SR)
        w = resample_poly(w, SR // g, int(sr) // g).astype(np.float32)
    w = _mute_rests(w, SR, phrase, tempo)     # ruído do modelo nos restos (como o N-Editor)
    bank._cache[key] = w
    return w


def render_notes(bank: NNSVSBank, notes, tempo, opts, progress=None, pitch=None, cancel=None, from_sec=0.0,
                 skip_earlier=True, collect=True):
    """Devolve (áudio mono em SR, letras em falta). Uma frase NNSVS de cada vez."""
    import time
    spb = 60.0 / tempo
    phrases = _phrases(notes, spb)
    if not phrases:
        return (np.zeros(SR // 2, dtype=np.float32) if collect else None), set()
    end = max(n.end for n in notes) * spb + 1.0
    out = np.zeros(int(end * SR), dtype=np.float32) if collect else None
    todo = [p for p in phrases if skip_earlier is False or p[-1].end * spb >= from_sec]
    # Pré-render por partes: janela temporal + orçamento
    until = opts.get("_prerender_until")
    if until is not None and not collect:
        todo = [p for p in todo if p[0].start * spb <= float(until)]
    budget = opts.get("_prerender_budget")
    low = bool(opts.get("_low_priority"))
    # Em segundo plano: nunca paralelizar frases (evita congelar o PC)
    par = 1 if low else max(1, min(int(opts.get("nn_parallel", 1) or 1), len(todo) or 1))
    apply_perf(opts, par)
    done = [0]

    def put(ph, w):
        if not collect:
            return
        s0 = int(round((ph[0].start * spb - NNSVSBank.LEAD) * SR))
        a = max(0, -s0)
        seg = w[a:][:max(len(out) - (s0 + a), 0)]
        out[s0 + a:s0 + a + len(seg)] += seg

    def _cached(ph):
        key = hashlib.sha1(repr((bank.signature(), tempo,
                                 [(round(n.start, 4), round(n.length, 4), n.pitch, n.lyric, n.phonemes)
                                  for n in ph], opts.get("nn_style", 0), int(opts.get("nn_speedup", 1)),
                                 str(opts.get("nn_targets", "bap")),
                                 int(opts.get("nn_min_vowel", 0)),
                                 bool(opts.get("nn_align_vowel", False)))).encode()).hexdigest()
        return key in bank._cache

    if par <= 1:
        for k, ph in enumerate(todo):
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            if budget is not None and int(opts.get("_prerender_done", 0)) >= int(budget):
                opts["_prerender_more"] = True
                break
            if progress:
                progress(k, len(todo))
            was = _cached(ph)
            put(ph, _render_phrase(bank, ph, tempo, opts, 0))
            if not was and budget is not None:
                opts["_prerender_done"] = int(opts.get("_prerender_done", 0)) + 1
            if low and not was:
                time.sleep(0.05)
    else:   # várias frases ao mesmo tempo, cada uma com a sua cópia do modelo (usa mais memória)
        import queue
        from concurrent.futures import ThreadPoolExecutor
        slots = queue.Queue()
        for i in range(par):
            slots.put(i)

        def work(ph):
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            sl = slots.get()
            try:
                return ph, _render_phrase(bank, ph, tempo, opts, sl)
            finally:
                slots.put(sl)
        with ThreadPoolExecutor(max_workers=par) as ex:
            for ph, w in ex.map(work, todo):
                put(ph, w)
                done[0] += 1
                if progress:
                    progress(done[0], len(todo))
    if until is not None and not collect and any(p[0].start * spb > float(until) for p in phrases):
        opts["_prerender_more"] = True
    if progress:
        progress(len(todo), len(todo))
    return out, set()
