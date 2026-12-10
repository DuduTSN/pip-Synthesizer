"""Janela «O que há de novo nesta atualização?».

Para a próxima versão: acrescente um bloco no início de `releases()` e atualize `VERSION`
em ui/splash.py. A janela abre sozinha uma vez por versão e também em Ajuda → O que há de novo.
Os textos passam por tr() para entrarem no catálogo de inglês (core/i18n_en.py).
"""
from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout

from core.i18n import tr


def releases() -> list[tuple[str, list[tuple[str, str]]]]:
    """[(versão, [(título, descrição), …]), …] — a mais recente primeiro."""
    return [
        ("1.02", [
            (tr("Linhas de pitch"),
             tr("Novos botões na barra de topo do piano roll: «Linhas de pitch» desenha a curva de afinação da "
                "faixa por cima das notas (só aparece quando o botão está ligado) e «Pitch automático» analisa "
                "as notas e escreve as expressões de uma vez.")),
            (tr("Pitch automático"),
             tr("O «Pitch automático» tem quatro estilos: Normal (só vibrato no fim das notas longas), Cool "
                "(vibrato e vocal fry à entrada), Solid (tom reto e firme) e Sweet (idol fofa: a curva começa e "
                "acaba no topo de cada nota). Está na barra de topo, ao lado de «Timing dos fonemas», e "
                "desfaz-se com Ctrl+Z.")),
            (tr("Género"),
             tr("Nas propriedades da faixa há o controlo «Género»: muda o timbre da voz para grave (−) ou "
                "agudo (+) em semitons, sem desafinar. Funciona nos motores WORLD e DiffSinger e no resampler "
                "externo (flag g do UTAU).")),
        ]),
        ("1.01", [
            (tr("Suplementos"),
             tr("Nova página «Suplementos» no menu inicial: ponha ficheiros .pipsynth na pasta ext/ ao lado do "
                "programa e ative-os um a um — vozes, temas, resamplers, vocoders e phonemizers novos, sem "
                "mexer no resto.")),
            (tr("Códigos de licença"),
             tr("Um suplemento pode exigir o código de licença do comprador. Escreva-o em «Introduzir código "
                "de licença…» na página Suplementos e o suplemento passa a poder ser ativado.")),
            (tr("Ferramenta de empacotamento"),
             tr("O ext_pack_tool.py cria pastas modelo, empacota .pipsynth (com assinatura e criptografia AES) "
                "e gera códigos de licença — tem interface gráfica e comandos para linha de comandos.")),
        ]),
        ("1.0", [
            (tr("Primeira versão oficial"),
             tr("A Pip!Synthesizer chega à versão 1.0, a primeira versão oficial: um editor de voz ao estilo "
                "Vocaloid com piano roll, transporte, várias faixas, curva de pitch, dicionário de fonemas, "
                "controlo de sílabas e suporte aos motores UTAU (HTS), DiffSinger e NNSVS/ENUNU — com temas, "
                "idioma e retrato do cantor personalizáveis.")),
            (tr("Somatório das novidades"),
             tr("0.5 — curva de pitch e voicebanks DiffSinger (experimental). 0.7 — suporte NNSVS/ENUNU com "
                "controlo dos passos de difusão, núcleos/threads e instalação automática. 0.8 — fonemas e "
                "sílabas à mão, dicionário do projeto e duração de consonante. 0.9 — novo visual azul, editor "
                "reorganizado e ferramenta borracha. 1.0 — render NNSVS sem ruído (pausas abafadas, como o "
                "N-Editor), mais rápido (ONNX + passos de difusão leves) e retrato do cantor sobre o piano "
                "roll com opacidade ajustável.")),
            (tr("Cantores NNSVS sem ruído e mais rápidos"),
             tr("O render dos cantores NNSVS deixou de ter o ruído da difusão e passou a correr o modelo "
                "acústico com o ONNX Runtime, muito mais rápido em CPU. O ruído que o modelo gera nas pausas "
                "(restos inicial, final e gaps longos) é abafado, como no N-Editor, sem apagar as respirações. "
                "Na aba Motor, a nova opção «Passos da difusão do mgc:» define a qualidade do espetro: 5 = "
                "leggeri (como o N-Editor, ~20× mais rápido), 0 = qualidade máxima (todos os passos); e "
                "«Aceleração aplicada a:» escolhe o que acelerar na aperiodicidade (bap).")),
            (tr("Retrato do cantor à sua maneira"),
             tr("Nas Definições há o grupo «Retrato do cantor»: o retrato pode ficar sobre o piano roll, com "
                "opacidade ajustável, ou no painel lateral como antes. Com uma portrait PNG transparente, por "
                "trás fica a cor do tema.")),
        ]),
        ("0.9", [
            (tr("Novo visual"),
             tr("O programa tem um novo desenho em azul, com o tema Verde como alternativa (em Definições). Há um novo ecrã de arranque, uma nova janela «Sobre» e os logótipos novos.")),
            (tr("Editor reorganizado"),
             tr("As ferramentas (pincel, borracha e selecionar) ficaram na barra de topo, ao lado de uma caixa com o motor e a versão. O retrato do cantor (portrait.png da pasta do voicebank) passou para a coluna da direita.")),
            (tr("Ferramenta Borracha"),
             tr("Nova ferramenta Borracha (tecla E): clique ou arraste sobre as notas para as apagar.")),
        ]),
        ("0.8", [
            (tr("Controlo de fonemas e sílabas"),
             tr("Duplo clique numa nota abre agora a sílaba, os fonemas à mão (ex.: «k a») e a duração da consonante. "
                "Funciona em todos os motores: aliases UTAU, fonemas DiffSinger e fonemas NNSVS/HTS.")),
            (tr("Dicionário do projeto"),
             tr("A aba Motor tem um dicionário «letra = fonemas» que troca os fonemas dessa letra em todas as notas, "
                "como nos dicionários do OpenUtau. Os fonemas escritos numa nota têm prioridade.")),
            (tr("Consonantes mais longas ou curtas"),
             tr("A duração da consonante (25 % a 400 %) controla o preutterance/velocity nos voicebanks UTAU e o "
                "início da sílaba no DiffSinger. No NNSVS não tem efeito, porque o modelo decide os tempos.")),
        ]),
        ("0.7", [
            (tr("Suporte NNSVS / ENUNU"),
             tr("Já se podem usar cantores treinados no ENUNU Training Kit (pastas com qst.hed e os modelos .pth). "
                "O programa converte as notas em labels HTS, prevê tempos e acústica e usa o vocoder do modelo "
                "(World, Parallel WaveGAN ou Wavehax).")),
            (tr("Controlo dos passos de render"),
             tr("Na aba Motor, o grupo «NNSVS / ENUNU» tem a aceleração dos passos de difusão: quanto maior, "
                "menos passos e mais rápido o render, com um pouco menos de qualidade.")),
            (tr("Núcleos e threads"),
             tr("Pode escolher quantos núcleos do processador o NNSVS usa, quantas threads de cálculo e quantas "
                "frases são renderizadas ao mesmo tempo (cada uma com a sua cópia do modelo, o que gasta mais memória).")),
            (tr("Instalação automática"),
             tr("O iniciar.bat e o build_exe.bat instalam sozinhos as dependências do NNSVS, incluindo o compilador "
                "C++, o Wavehax e o fork do nnsvs necessário, e o .exe já as leva lá dentro.")),
        ]),
        ("0.5", [
            (tr("Edição de pitch"),
             tr("A barra «Pitch» por baixo do piano roll deixa desenhar a curva de afinação da faixa: "
                "botão esquerdo = pincel, botão direito = borracha, «Limpar» apaga tudo e Ctrl+Z desfaz. "
                "A curva é guardada no projeto.")),
            (tr("Voicebanks DiffSinger (experimental)"),
             tr("Já se podem importar cantores DiffSinger no formato do OpenUtau (modelos ONNX com vocoder "
                "NSF-HiFiGAN). Por agora só há phonemizer japonês, e o suporte ainda é experimental: pode "
                "haver erros e a renderização é mais lenta do que com um voicebank normal.")),
            (tr("Modelos de variância (experimental)"),
             tr("Os voicebanks DiffSinger com as pastas dsdur, dspitch e dsvariance passam a usar os modelos de "
                "duração, de pitch e de energia/respiração/voicing/tensão. Cada um liga-se ou desliga-se na aba "
                "Motor, e se um modelo falhar a síntese continua sem ele.")),
            (tr("Importar pasta"),
             tr("O botão «Importar pasta…» já não diz «UTAU», porque aceita vários tipos de voicebank "
                "(UTAU e DiffSinger).")),
        ]),
    ]


def html() -> str:
    parts = []
    for ver, items in releases():
        parts.append(f"<h2>{escape(tr('Versão {v}', v=ver))}</h2><ul>")
        for title, text in items:
            parts.append(f"<li><p><b>{escape(title)}</b><br>{escape(text)}</p></li>")
        parts.append("</ul>")
    return "".join(parts)


class WhatsNewDialog(QDialog):
    def __init__(self, version: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("O que há de novo nesta atualização?"))
        self.resize(560, 470)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(12)

        head = QLabel(tr("O que há de novo na v{v}", v=version))
        head.setStyleSheet("font-size:17pt; font-weight:700;")
        lay.addWidget(head)

        body = QTextBrowser()
        body.setOpenLinks(False)
        body.setFrameShape(QTextBrowser.NoFrame)
        body.setHtml(html())
        lay.addWidget(body, 1)

        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton(tr("Fechar"))
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.setCursor(Qt.PointingHandCursor)
        ok.clicked.connect(self.accept)
        row.addWidget(ok)
        lay.addLayout(row)
