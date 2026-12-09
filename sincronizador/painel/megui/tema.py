# -*- coding: utf-8 -*-
"""Folha de estilo MegUI para PySide6, montada só a partir dos tokens.

Nenhum valor visual é escrito aqui: cores vêm de `tema_tokens.CLARO/ESCURO`,
medidas de ESPACO/RAIOS/DENSIDADES/LAYOUT, tipo de FONT_*/PESOS/ESCALA_TIPO.
`tema_tokens.py` é gerado por `gerar/gerar_tema.py` a partir de
`megui.tokens.json`; valor que falta entra no JSON, nunca aqui.

O que o QSS não alcança é aplicado por código: a sombra elevada do cartão
(`sombra()`), o brilho da ação primária (`brilho_acao()`) e o ajuste do
cabeçalho de tabela (`preparar_tabela()`).

Limites do Qt assumidos: QSS não faz box-shadow nem transform, então a
subida de 2px no hover não existe e só a primeira camada de sombra é usada;
a pílula usa raio = metade da altura (o Qt desenha errado raios maiores).

Papéis visuais são a propriedade dinâmica `role` (ver `definir_papel`):
    barraTitulo, app, contexto, marca, botaoJanela   barra de título
    cartao, tituloCartao, linha                      cartão e o que vai nele
    titulo, destaque, secao, rotuloCampo, dica,      tipografia
    info, mono, ok, aviso, erro, solte, indicador
    acaoPrimaria, perigo                             botões
    divisor, rodape                                  estrutura
"""

import os
import re

from PySide6.QtCore import QEvent, QObject, QPointF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import QComboBox, QGraphicsDropShadowEffect

from . import icones
from .tema_tokens import (CLARO, DENSIDADES, ELEVACAO, ESCALA_TIPO, ESCURO,
                          ESPACO, FONT_MONO, FONT_UI, LAYOUT, PESOS, RAIOS)


def _primeira_familia(pilha):
    return pilha.split(",")[0].strip().strip('"')


FAMILIA_UI = _primeira_familia(FONT_UI)
FAMILIA_MONO = _primeira_familia(FONT_MONO)
PESO_NORMAL, PESO_MEDIO, PESO_FORTE = PESOS
ACAO = LAYOUT["acaoFlutuante"]

# Densidade: muda alturas de controle e de linha; cor, borda e raio não.
_densidade = "normal"
CONTROLE = DENSIDADES[_densidade]["alturaControle"]
LINHA = DENSIDADES[_densidade]["alturaLinha"]


def definir_densidade(nome):
    """'normal' ou 'compacta'. Reaplique a folha de estilo depois."""
    global _densidade, CONTROLE, LINHA
    if nome in DENSIDADES:
        _densidade = nome
        CONTROLE = DENSIDADES[nome]["alturaControle"]
        LINHA = DENSIDADES[nome]["alturaLinha"]
    return _densidade


def densidade():
    return _densidade


def px(nome):
    return ESCALA_TIPO[nome]["px"]


def esp(n):
    return ESPACO[str(n)]


def pilula(altura):
    """Raio de pílula que o Qt desenha certo: metade da altura."""
    return altura // 2


_ativa = CLARO


def atual():
    return _ativa


def definir_escuro(escuro):
    global _ativa
    _ativa = ESCURO if escuro else CLARO
    return _ativa


def e_escuro():
    return _ativa is ESCURO


def carregar_fontes():
    """Registra Inter e JetBrains Mono (OFL, TTF) da pasta fontes/ e devolve a fonte da UI.

    O Qt não lê woff2: a pasta leva as mesmas fontes do sistema convertidas para TTF.
    """
    pasta = os.path.join(os.path.dirname(__file__), "fontes")
    if os.path.isdir(pasta):
        for nome in os.listdir(pasta):
            if nome.lower().endswith((".ttf", ".otf")):
                QFontDatabase.addApplicationFont(os.path.join(pasta, nome))
    fonte = QFont(FAMILIA_UI)
    fonte.setPixelSize(px("corpo"))
    fonte.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return fonte


def iniciar(app, escuro=False):
    """Prepara o QApplication antes de montar qualquer janela.

    - estilo base Fusion: o windowsvista corta o rótulo da coluna ordenada
      quando a seta vem do QSS, e cada estilo nativo mede subcontroles de um
      jeito; o Fusion segue a folha à risca;
    - Inter e JetBrains Mono registradas e Inter como fonte da UI;
    - folha aplicada já aqui: tabelas e cabeçalhos medem as colunas com a
      fonte e o padding do tema no momento em que são montados.
    """
    app.setStyle("Fusion")
    app.setFont(carregar_fontes())
    definir_escuro(escuro)
    app.setStyleSheet(folha_estilo())
    if not hasattr(app, "_megui_combos"):
        app._megui_combos = _PopupCombo(app)
        app.installEventFilter(app._megui_combos)


class _PopupCombo(QObject):
    """A lista do QComboBox é uma janela própria: sem fundo nem sombra, só o cartão arredondado do QSS pinta."""

    def eventFilter(self, alvo, evento):
        if evento.type() == QEvent.Type.Polish and isinstance(alvo, QComboBox):
            janela = alvo.view().window()
            if not janela.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground):
                janela.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
                janela.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        return False


def fonte_mono(tamanho="corpo"):
    f = QFont(FAMILIA_MONO)
    f.setPixelSize(px(tamanho))
    return f


def como_bool(valor, padrao=False):
    """QSettings no PySide6 devolve 'false' como string: verdadeira em Python."""
    if valor is None:
        return padrao
    if isinstance(valor, bool):
        return valor
    return str(valor).strip().lower() in ("1", "true", "sim", "yes")


def definir_papel(widget, papel):
    """Troca a propriedade `role` e força o QSS a reavaliar o widget."""
    widget.setProperty("role", papel)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def preparar_tabela(view):
    """Cabeçalho e linhas de uma QTableView/QTreeView no padrão MegUI.

    `highlightSections` desligado: o Qt põe em negrito a coluna da célula
    selecionada, e a seção, medida com o peso normal, corta o rótulo. Uma
    vez por tabela, ao montar.
    """
    from PySide6.QtCore import Qt
    cab = view.header() if hasattr(view, "header") else view.horizontalHeader()
    cab.setHighlightSections(False)
    cab.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    if hasattr(view, "verticalHeader"):
        view.verticalHeader().setDefaultSectionSize(LINHA)
        view.verticalHeader().setHighlightSections(False)


_SOMBRA = re.compile(r"(-?\d+)(?:px)?\s+(-?\d+)(?:px)?\s+(\d+)(?:px)?\s+(#[0-9A-Fa-f]{6,8})")


def _qcolor_css(hex_css):
    """#RRGGBBAA (CSS) → QColor (o Qt lê #AARRGGBB)."""
    h = hex_css.lstrip("#")
    cor = QColor("#" + h[:6])
    if len(h) == 8:
        cor.setAlpha(int(h[6:], 16))
    return cor


def sombra(widget, tipo="elevada"):
    """Aplica a primeira camada da sombra do token (o Qt só faz uma).

    Chame de novo a cada troca de tema (gancho `ao_trocar_tema` da janela).
    """
    m = _SOMBRA.search(ELEVACAO[_ativa.nome][tipo])
    if not m:
        return
    x, y, blur, cor = m.groups()
    efeito = QGraphicsDropShadowEffect(widget)
    efeito.setOffset(QPointF(int(x), int(y)))
    efeito.setBlurRadius(int(blur) * 2)
    efeito.setColor(_qcolor_css(cor))
    widget.setGraphicsEffect(efeito)


def brilho_acao(widget):
    """Brilho do acento embaixo da ação primária (megui-brilho-acao)."""
    y, blur = (int(v) for v in re.findall(r"\d+", ELEVACAO["brilhoAcao"])[1:3])
    r, g, b, a = re.findall(r"[\d.]+", ELEVACAO["brilho"])
    efeito = QGraphicsDropShadowEffect(widget)
    efeito.setOffset(QPointF(0, y // 2))
    efeito.setBlurRadius(blur)
    efeito.setColor(QColor(int(r), int(g), int(b), int(float(a) * 255)))
    widget.setGraphicsEffect(efeito)


def folha_estilo():
    """Folha completa do tema ativo, com os ícones desenhados em runtime."""
    p = _ativa
    art = icones.caminhos(p)
    corpo, dica, titulo, destaque = px("corpo"), px("dica"), px("titulo"), px("destaque")
    seta = dica                           # setas e marcas de controle na altura da dica
    caixa = esp(4)                        # caixa de marcar e botão de opção
    aba = CONTROLE - esp(1)               # aba dentro da faixa de abas
    campo_pad = esp(3)
    raio, raio_campo, raio_cartao = RAIOS["base"], RAIOS["campo"], RAIOS["cartao"]
    # Subcontrole de campo (setas do campo numérico e de data, lista do combo):
    # DENTRO do contorno, recuado meio-passo da borda, com raio concêntrico.
    # Na origem `border` o botão cobre a borda e o hover vaza pelo canto.
    recuo = esp("meio")
    passo_larg = esp(6)
    passo_alt = (CONTROLE - 2 - 2 * recuo) // 2
    passo_raio = raio_campo - 1 - recuo
    rolagem = esp(3)
    return f"""
/* ================================================================ base */
QWidget {{
    background: {p.bg}; color: {p.ink};
    font-family: "{FAMILIA_UI}"; font-size: {corpo}px;
}}
QMainWindow, QDialog, QMessageBox {{ background: {p.bg}; }}
QDialog[role="dialogo"] {{ background: transparent; }}
QLabel, QCheckBox, QRadioButton {{ background: transparent; }}
QMessageBox QLabel {{ color: {p.ink}; }}

/* ===================================================== barra de título */
QWidget[role="barraTitulo"] {{ background: {p.bg}; }}
QLabel[role="app"] {{ font-weight: {PESO_FORTE}; color: {p.ink}; }}
QLabel[role="contexto"] {{ color: {p.ink2}; }}
QLabel[role="marca"] {{
    background: {p.surface2}; color: {p.ink}; border: 1px solid {p.border};
    border-radius: {pilula(dica + esp(2))}px; padding: 0 {esp(2)}px;
    font-size: {dica}px; font-family: "{FAMILIA_MONO}";
}}
QLabel[role="marca"][aviso="true"] {{
    background: transparent; color: {p.warn}; border-color: {p.warn};
    font-family: "{FAMILIA_UI}"; font-weight: {PESO_FORTE};
}}
QToolButton[role="botaoJanela"] {{
    background: transparent; color: {p.ink2}; border: none; border-radius: {raio}px;
}}
QToolButton[role="botaoJanela"]:hover {{ background: {p.surface2}; color: {p.ink}; }}
QToolButton[role="botaoJanela"][perigo="true"]:hover {{ background: {p.bad}; color: {p.on_accent}; }}

/* ===================================================== faixa de abas */
QTabWidget::pane {{ border: none; background: transparent; }}
QTabBar {{ background: {p.bg}; qproperty-drawBase: 0; }}
QTabBar::tab {{
    background: transparent; color: {p.ink2};
    border: 1px solid transparent; border-radius: {pilula(aba)}px;
    min-height: {aba - 2}px; padding: 0 {esp(4)}px; margin-right: {esp(1)}px;
    font-weight: {PESO_MEDIO};
}}
QTabBar::tab:selected {{
    background: {p.surface2}; color: {p.ink}; border-color: {p.border};
    font-weight: {PESO_FORTE};
}}
QTabBar::tab:hover:!selected {{ color: {p.ink}; }}
QTabBar::tab:focus {{ border-color: {p.accent_linha}; }}
QTabBar::tab:disabled {{ color: {p.ink3}; }}
QTabBar::close-button {{
    image: url("{art['fechar']}"); subcontrol-position: right;
    width: {LAYOUT['aba']['fechar']}px; height: {LAYOUT['aba']['fechar']}px;
    border-radius: {raio}px;
}}
QTabBar::close-button:hover {{ image: url("{art['fechar_hover']}"); background: {p.border}; }}
QTabBar QToolButton {{ background: {p.bg}; border: none; border-radius: {raio}px; }}
QTabBar QToolButton:hover {{ background: {p.surface2}; }}
QTabBar QToolButton::left-arrow {{ image: url("{art['seta_esquerda']}"); width: {seta}px; height: {seta}px; }}
QTabBar QToolButton::right-arrow {{ image: url("{art['seta_direita']}"); width: {seta}px; height: {seta}px; }}
QTabBar QToolButton::left-arrow:disabled {{ image: url("{art['seta_esquerda_off']}"); }}
QTabBar QToolButton::right-arrow:disabled {{ image: url("{art['seta_direita_off']}"); }}

/* ============================================================ cartão */
QFrame[role="cartao"] {{
    background: {p.surface}; border: 1px solid {p.border}; border-radius: {raio_cartao}px;
}}
QFrame[role="cartao"] QLabel, QFrame[role="cartao"] QCheckBox,
QFrame[role="cartao"] QRadioButton {{ background: transparent; }}
QFrame[role="cartao"] QWidget[role="linha"] {{ background: transparent; }}
QFrame[role="cartao"] QAbstractItemView {{ border: none; border-radius: 0; }}
QFrame[role="cartao"] > QWidget[role="barraTitulo"] {{
    border-top-left-radius: {raio_cartao - 1}px; border-top-right-radius: {raio_cartao - 1}px;
}}
QLabel[role="tituloCartao"] {{ font-weight: {PESO_FORTE}; }}
QGroupBox {{
    background: {p.surface}; border: 1px solid {p.border}; border-radius: {raio_cartao}px;
    margin-top: 0; padding: {esp(8) + esp(2)}px {esp(4) + esp(1)}px {esp(4) + esp(1)}px;
    font-weight: {PESO_FORTE};
}}
QGroupBox::title {{
    subcontrol-origin: padding; subcontrol-position: top left;
    left: {esp(4) + esp(1)}px; top: {esp(4) + esp(1)}px; background: transparent;
}}
QGroupBox QLabel, QGroupBox QCheckBox, QGroupBox QRadioButton {{
    background: transparent; font-weight: {PESO_NORMAL};
}}
QGroupBox QWidget[role="linha"] {{ background: transparent; }}
QGroupBox::indicator {{ width: {caixa}px; height: {caixa}px; }}

/* ========================================================== tipografia */
QLabel[role="titulo"] {{ font-size: {titulo}px; font-weight: {PESO_FORTE}; }}
QLabel[role="destaque"] {{ font-size: {destaque}px; font-weight: {PESO_FORTE}; }}
QLabel[role="secao"] {{ font-size: {dica}px; font-weight: {PESO_FORTE}; letter-spacing: 1px; color: {p.ink2}; }}
QLabel[role="rotuloCampo"] {{ color: {p.ink2}; font-size: {dica}px; font-weight: {PESO_FORTE}; }}
QWidget[role="campo"], QWidget[role="linha"] {{ background: transparent; }}
QLabel[role="dica"] {{ color: {p.ink3}; font-size: {dica}px; }}
QLabel[role="info"] {{ color: {p.ink2}; }}
QLabel[role="mono"] {{ font-family: "{FAMILIA_MONO}"; color: {p.ink}; padding: 0; border: none; }}
QLabel[role="ok"] {{ color: {p.ok}; font-weight: {PESO_FORTE}; }}
QLabel[role="aviso"] {{ color: {p.warn}; font-weight: {PESO_FORTE}; }}
QLabel[role="erro"] {{ color: {p.bad}; font-weight: {PESO_FORTE}; }}
QLabel[role="solte"] {{
    color: {p.ink3}; border: 1px dashed {p.border2};
    border-radius: {raio_campo}px; padding: {esp(4)}px;
}}
QLabel[role="indicador"] {{
    background: {p.surface}; color: {p.ink}; border: 1px solid {p.border2};
    border-radius: {pilula(CONTROLE)}px; min-height: {CONTROLE - 2}px; padding: 0 {esp(4)}px;
    font-weight: {PESO_MEDIO};
}}
QFrame[role="divisor"] {{ background: {p.border}; border: none; max-height: 1px; min-height: 1px; }}
QFrame[role="divisor"][vertical="true"] {{ max-height: 16777215px; max-width: 1px; min-width: 1px; }}

/* ============================================================= botões */
QPushButton {{
    background: {p.surface}; color: {p.ink};
    border: 1px solid {p.border}; border-radius: {pilula(CONTROLE)}px;
    min-height: {CONTROLE - 2}px; padding: 0 {esp(4)}px;
    font-weight: {PESO_MEDIO};
}}
QPushButton:hover {{ border-color: {p.border2}; }}
QPushButton:pressed {{ background: {p.surface2}; border-color: {p.border2}; }}
QPushButton:checked {{ background: {p.accent_soft}; border-color: {p.accent_linha}; }}
QPushButton:focus {{ border-color: {p.accent_linha}; }}
QPushButton:disabled {{ background: transparent; color: {p.ink3}; border-color: {p.border}; }}
QPushButton::menu-indicator {{
    image: url("{art['seta_baixo']}"); width: {seta}px; height: {seta}px;
    subcontrol-origin: padding; subcontrol-position: center right; right: {esp(3)}px;
}}
QPushButton[role="acaoPrimaria"] {{
    background: {p.accent}; color: {p.on_accent};
    border: 1px solid {p.accent_hover}; border-radius: {pilula(ACAO['tamanho'])}px;
    min-height: {ACAO['tamanho'] - 2}px; padding: 0 {esp(6)}px;
    font-weight: {PESO_MEDIO};
}}
QPushButton[role="acaoPrimaria"]:hover, QPushButton[role="acaoPrimaria"]:pressed {{
    background: {p.accent_hover};
}}
QPushButton[role="acaoPrimaria"]:focus {{ border-color: {p.accent_linha}; }}
QPushButton[role="acaoPrimaria"]:disabled {{
    background: {p.surface2}; color: {p.ink3}; border-color: {p.border};
}}
QPushButton[role="perigo"] {{ background: transparent; color: {p.bad}; border-color: {p.bad}; }}
QPushButton[role="perigo"]:hover, QPushButton[role="perigo"]:pressed {{
    background: {p.bad}; color: {p.on_accent};
}}
QPushButton[role="perigo"]:disabled {{ color: {p.ink3}; border-color: {p.border}; }}

QToolBar {{ background: {p.bg}; border: none; spacing: {esp(2)}px; padding: {esp(1)}px {esp(4)}px; }}
QToolBar::separator {{ background: {p.border}; width: 1px; margin: {esp(2)}px {esp(1)}px; }}
QToolButton {{
    background: transparent; color: {p.ink}; border: 1px solid transparent;
    border-radius: {pilula(CONTROLE)}px; min-height: {CONTROLE - 2}px; padding: 0 {esp(3)}px;
    font-weight: {PESO_MEDIO};
}}
QToolButton:hover {{ background: {p.surface2}; }}
QToolButton:pressed {{ background: {p.surface2}; border-color: {p.border2}; }}
QToolButton:checked {{ background: {p.accent_soft}; border-color: {p.accent_linha}; }}
QToolButton:focus {{ border-color: {p.accent_linha}; }}
QToolButton:disabled {{ color: {p.ink3}; }}
QToolButton[popupMode="1"], QToolButton[popupMode="2"] {{ padding-right: {esp(6)}px; }}
QToolButton::menu-button {{ border: none; width: {esp(6) - esp(1)}px; }}
QToolButton::menu-indicator, QToolButton::menu-arrow {{
    image: url("{art['seta_baixo']}"); width: {seta}px; height: {seta}px;
    subcontrol-origin: padding; subcontrol-position: center right; right: {esp(2)}px;
}}
QToolButton::menu-indicator:disabled, QToolButton::menu-arrow:disabled {{ image: url("{art['seta_baixo_off']}"); }}

/* ============================================================= campos */
QLineEdit, QComboBox, QAbstractSpinBox {{
    background: {p.surface2}; color: {p.ink};
    border: 1px solid transparent; border-radius: {raio_campo}px;
    min-height: {CONTROLE - 2}px; padding: 0 {campo_pad}px;
    selection-background-color: {p.accent_soft}; selection-color: {p.ink};
}}
QLineEdit[mono="true"], QAbstractSpinBox[mono="true"] {{ font-family: "{FAMILIA_MONO}"; }}
QLineEdit:hover, QComboBox:hover, QAbstractSpinBox:hover {{ border-color: {p.border2}; }}
QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus {{ border-color: {p.accent_linha}; }}
QLineEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled {{
    background: transparent; color: {p.ink3}; border-color: {p.border};
}}
QLineEdit:read-only {{ background: {p.somente_leitura}; }}
QLineEdit[invalido="true"], QComboBox[invalido="true"], QAbstractSpinBox[invalido="true"] {{
    border-color: {p.bad};
}}
QPlainTextEdit, QTextEdit {{
    background: {p.sunken}; color: {p.ink};
    border: 1px solid {p.border2}; border-radius: {raio_campo}px; padding: {esp(1)}px {esp(2)}px;
    selection-background-color: {p.accent_soft}; selection-color: {p.ink};
}}
QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {p.accent_linha}; }}
QPlainTextEdit:disabled, QTextEdit:disabled {{ background: transparent; color: {p.ink3}; border-color: {p.border}; }}

QComboBox {{ padding-left: {campo_pad + 2}px; padding-right: {esp(8)}px; combobox-popup: 0; }}
QComboBox::drop-down {{
    subcontrol-origin: padding; subcontrol-position: center right;
    width: {passo_larg}px; height: {CONTROLE - 2 - 2 * recuo}px; right: {recuo}px;
    border: none; border-radius: {passo_raio}px; background: transparent;
}}
QComboBox::drop-down:hover {{ background: {p.border}; }}
QComboBox::down-arrow {{ image: url("{art['seta_baixo']}"); width: {seta}px; height: {seta}px; }}
QComboBox::down-arrow:disabled {{ image: url("{art['seta_baixo_off']}"); }}
QComboBox QAbstractItemView {{
    background: {p.surface}; color: {p.ink}; border: 1px solid {p.border};
    border-radius: {raio}px; padding: {esp(1)}px; outline: none;
    selection-background-color: {p.accent_soft}; selection-color: {p.ink};
}}

QAbstractSpinBox {{ padding-right: {passo_larg + esp(2)}px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{
    subcontrol-origin: padding; width: {passo_larg}px; height: {passo_alt}px;
    border: none; background: transparent; border-radius: {passo_raio}px;
}}
QAbstractSpinBox::up-button {{
    subcontrol-position: top right; position: relative; top: {recuo}px; right: {recuo}px;
}}
QAbstractSpinBox::down-button {{
    subcontrol-position: bottom right; position: relative; top: -{recuo}px; right: {recuo}px;
}}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {p.border}; }}
QAbstractSpinBox::up-arrow {{ image: url("{art['seta_cima']}"); width: {seta - 2}px; height: {seta - 2}px; }}
QAbstractSpinBox::down-arrow {{ image: url("{art['seta_baixo']}"); width: {seta - 2}px; height: {seta - 2}px; }}
QAbstractSpinBox::up-arrow:disabled, QAbstractSpinBox::up-arrow:off {{ image: url("{art['seta_cima_off']}"); }}
QAbstractSpinBox::down-arrow:disabled, QAbstractSpinBox::down-arrow:off {{ image: url("{art['seta_baixo_off']}"); }}
QDateEdit::drop-down, QDateTimeEdit::drop-down {{
    subcontrol-origin: padding; subcontrol-position: center right;
    width: {passo_larg}px; height: {CONTROLE - 2 - 2 * recuo}px; right: {recuo}px;
    border: none; border-radius: {passo_raio}px; background: transparent;
}}
QDateEdit::drop-down:hover, QDateTimeEdit::drop-down:hover {{ background: {p.border}; }}
QDateEdit::down-arrow, QDateTimeEdit::down-arrow {{ image: url("{art['seta_baixo']}"); width: {seta}px; height: {seta}px; }}

/* ============================================ caixa de marcar e opção */
QCheckBox, QRadioButton {{ color: {p.ink}; spacing: {esp(2)}px; }}
QCheckBox:disabled, QRadioButton:disabled {{ color: {p.ink3}; }}
QCheckBox::indicator, QGroupBox::indicator, QRadioButton::indicator,
QAbstractItemView::indicator {{
    width: {caixa}px; height: {caixa}px; border: 1px solid {p.border2};
    border-radius: {raio}px; background: {p.surface};
}}
QRadioButton::indicator {{ border-radius: {pilula(caixa + 2)}px; }}
QCheckBox::indicator:hover, QCheckBox::indicator:focus, QRadioButton::indicator:hover,
QRadioButton::indicator:focus, QGroupBox::indicator:hover {{ border-color: {p.accent_linha}; }}
QCheckBox::indicator:checked, QGroupBox::indicator:checked, QAbstractItemView::indicator:checked {{
    background: {p.accent_linha}; border-color: {p.accent_linha}; image: url("{art['check']}");
}}
QRadioButton::indicator:checked {{
    background: {p.accent_linha}; border-color: {p.accent_linha}; image: url("{art['ponto']}");
}}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled, QGroupBox::indicator:disabled {{
    background: transparent; border-color: {p.border};
}}
QCheckBox::indicator:checked:disabled, QRadioButton::indicator:checked:disabled {{
    background: {p.border2}; border-color: {p.border2};
}}

/* =============================================== tabela, árvore e lista */
QTableView, QTreeView, QListView {{
    background: {p.surface}; alternate-background-color: {p.linha_alt};
    color: {p.ink}; gridline-color: {p.border};
    border: 1px solid {p.border}; border-radius: {raio_cartao}px;
    selection-background-color: {p.accent_soft}; selection-color: {p.ink};
    outline: none;
}}
QTableView::item, QTreeView::item, QListView::item {{ padding: 0 {esp(2)}px; min-height: {LINHA}px; }}
QTableView::item:selected, QTreeView::item:selected, QListView::item:selected {{
    background: {p.accent_soft}; color: {p.ink};
}}
QTreeView::item:hover, QListView::item:hover {{ background: {p.surface2}; }}
QTreeView::item:selected:hover, QListView::item:selected:hover {{ background: {p.accent_soft}; }}
QTreeView::branch {{ background: transparent; }}
QTreeView::branch:has-children:closed {{ image: url("{art['seta_direita']}"); }}
QTreeView::branch:has-children:open {{ image: url("{art['seta_baixo']}"); }}
QTableView QLineEdit {{ border-radius: 0; min-height: 0; padding: 0 {esp(2)}px; border-color: {p.accent_linha}; }}
QHeaderView {{ background: transparent; border: none; font-weight: {PESO_FORTE}; }}
QHeaderView::section {{
    background: transparent; color: {p.ink2}; border: none;
    border-bottom: 1px solid {p.border}; min-height: {LINHA}px;
    /* a seta de ordenação fica sobre o padding da direita: o Qt não soma a
       seta posicionada pelo QSS na medida da seção */
    padding: 0 {esp(2) + seta + esp(1)}px 0 {esp(2)}px;
}}
QHeaderView::section:hover {{ color: {p.ink}; }}
QHeaderView::section:vertical {{ border-bottom: none; border-right: 1px solid {p.border}; padding: 0 {esp(2)}px; }}
QHeaderView::up-arrow, QHeaderView::down-arrow {{
    width: {seta}px; height: {seta}px; subcontrol-position: center right; right: {esp(2)}px;
}}
QHeaderView::up-arrow {{ image: url("{art['seta_cima']}"); }}
QHeaderView::down-arrow {{ image: url("{art['seta_baixo']}"); }}
QTableCornerButton::section {{ background: {p.surface}; border: none; }}

/* ================================================================ menu */
QMenuBar {{ background: {p.bg}; color: {p.ink}; }}
QMenuBar::item {{ background: transparent; padding: {esp(1)}px {esp(3)}px; border-radius: {raio}px; }}
QMenuBar::item:selected {{ background: {p.surface2}; }}
QMenu {{
    background: {p.surface}; color: {p.ink}; border: 1px solid {p.border};
    border-radius: {raio}px; padding: {esp(1)}px;
}}
QMenu::item {{ padding: {esp(2)}px {esp(6)}px; border-radius: {raio}px; }}
QMenu::item:selected {{ background: {p.accent_soft}; color: {p.ink}; }}
QMenu::item:disabled {{ color: {p.ink3}; }}
QMenu::indicator {{ width: {seta}px; height: {seta}px; left: {esp(2)}px; }}
QMenu::indicator:checked {{ image: url("{art['check_menu']}"); }}
QMenu::right-arrow {{ image: url("{art['seta_direita']}"); width: {seta}px; height: {seta}px; right: {esp(2)}px; }}
QMenu::right-arrow:disabled {{ image: url("{art['seta_direita_off']}"); }}
QMenu::separator {{ height: 1px; background: {p.border}; margin: {esp(1)}px {esp(2)}px; }}
QToolTip {{
    background: {p.ink}; color: {p.bg}; border: none;
    border-radius: {raio}px; padding: {esp(1)}px {esp(2)}px; font-size: {dica}px;
}}

/* ============================================ progresso e deslizante */
QProgressBar {{
    background: {p.surface2}; border: none; border-radius: {esp(1)}px;
    max-height: {esp(2)}px; min-height: {esp(2)}px; text-align: center; color: transparent;
}}
QProgressBar::chunk {{ background: {p.ink2}; border-radius: {esp(1)}px; }}
QSlider {{ background: transparent; }}
QSlider::groove:horizontal {{ background: {p.surface2}; height: {esp(1)}px; border-radius: {esp('meio')}px; }}
QSlider::sub-page:horizontal {{ background: {p.accent_linha}; border-radius: {esp('meio')}px; }}
QSlider::handle:horizontal {{
    background: {p.surface}; border: 1px solid {p.border2};
    width: {caixa}px; margin: -{(caixa - esp(1)) // 2 + 1}px 0; border-radius: {pilula(caixa + 2)}px;
}}
QSlider::handle:horizontal:hover {{ border-color: {p.accent_linha}; }}

/* ========================================== rolagem, divisores, rodapé */
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: {rolagem}px; margin: 0; }}
QScrollBar::handle:vertical {{
    background: {p.border2}; border-radius: {esp(1)}px; min-height: {esp(6)}px; margin: {esp('meio')}px;
}}
QScrollBar:horizontal {{ background: transparent; height: {rolagem}px; margin: 0; }}
QScrollBar::handle:horizontal {{
    background: {p.border2}; border-radius: {esp(1)}px; min-width: {esp(6)}px; margin: {esp('meio')}px;
}}
QScrollBar::handle:hover {{ background: {p.ink3}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QAbstractScrollArea::corner {{ background: transparent; }}
QSplitter::handle {{ background: {p.border}; }}
QSplitter::handle:hover {{ background: {p.accent_linha}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}

QWidget[role="rodape"], QStatusBar {{ background: {p.bg}; color: {p.ink2}; font-size: {dica}px; }}
QStatusBar::item {{ border: none; }}
QWidget[role="rodape"] QLabel, QStatusBar QLabel {{ color: {p.ink2}; font-size: {dica}px; }}
QWidget[role="rodape"] QLabel[role="mono"], QStatusBar QLabel[role="mono"] {{ font-family: "{FAMILIA_MONO}"; }}
QWidget[role="rodape"] QLabel[role="ok"], QStatusBar QLabel[role="ok"] {{ color: {p.ok}; font-weight: {PESO_FORTE}; }}
QWidget[role="rodape"] QLabel[role="aviso"], QStatusBar QLabel[role="aviso"] {{ color: {p.warn}; font-weight: {PESO_FORTE}; }}
QWidget[role="rodape"] QLabel[role="erro"], QStatusBar QLabel[role="erro"] {{ color: {p.bad}; font-weight: {PESO_FORTE}; }}
"""
