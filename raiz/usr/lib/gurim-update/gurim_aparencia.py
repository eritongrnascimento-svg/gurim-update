"""Gurim OS: aparência das janelas dos apps do Gurim (Player, Loja, Boas-vindas, Jogos, Segurança,
Teclado). Escolha global, guardada em ~/.config/gurim/apps.json e feita pelo menu de cada app:

  cores      "gurim"   azul-marinho do Gurim (padrão)
             "plasma"  fundo e barra com as cores do esquema do Plasma (as do Breeze GTK, que o
                       Plasma atualiza ao trocar o esquema ou claro/escuro); vale na hora
  decoracao  "gurim"   barra própria do app, com os botões do Gurim (padrão)
             "sistema" barra de título do KWin (igual ao Dolphin); a barra do app vira uma faixa
                       dentro da janela; vale ao reabrir o app

Uso no app:
    import gurim_aparencia as AP
    AP.preparar(self, barra, "loja")   # no lugar de self.set_titlebar(barra)
    AP.adicionar(self, corpo)          # no lugar de self.add(corpo)
    AP.dialogo(self)                   # item "Aparência da janela…" do menu
    AP.botao(barra, self)              # apps sem menu: botão na barra que abre o diálogo
"""
import json
import os

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

ARQUIVO = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                       "gurim", "apps.json")
PADRAO = {"cores": "gurim", "decoracao": "gurim"}
_janelas = []   # (janela, classe, provedor) para trocar as cores na hora


def ler():
    try:
        with open(ARQUIVO, encoding="utf-8") as f:
            dados = json.load(f)
    except (OSError, ValueError):
        dados = {}
    cfg = dict(PADRAO)
    for k, v in dados.items():
        if k in cfg and isinstance(v, str):
            cfg[k] = v
    return cfg


def gravar(cfg):
    os.makedirs(os.path.dirname(ARQUIVO), exist_ok=True)
    tmp = ARQUIVO + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1)
    os.replace(tmp, ARQUIVO)


def decoracao_do_sistema():
    return ler()["decoracao"] == "sistema"


def css_plasma(classe):
    """Fundo, barra e texto com as cores do Plasma (nomes do Breeze GTK)."""
    c = f".{classe}"
    return f"""
{c}, {c}.opaco {{ background-color: @theme_bg_color; background-image: none; color: @theme_fg_color; }}
{c} headerbar, {c}.opaco headerbar {{ background-color: @theme_header_background_breeze;
    background-image: none; color: @theme_header_foreground_breeze; }}
{c} headerbar:backdrop, {c}.opaco headerbar:backdrop {{
    background-color: @theme_header_background_backdrop_breeze; }}
{c} .barra-gurim {{ border-bottom: 1px solid alpha(@theme_fg_color, 0.10); }}
""".encode()


def _aplicar_cores(janela, classe, provedor):
    tela = Gdk.Screen.get_default()
    Gtk.StyleContext.remove_provider_for_screen(tela, provedor)
    if ler()["cores"] == "plasma":
        provedor.load_from_data(css_plasma(classe))
        # acima do CSS do próprio app (APPLICATION), abaixo do gtk.css do usuário (USER)
        Gtk.StyleContext.add_provider_for_screen(tela, provedor, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)


def preparar(janela, barra, classe, cores=True):
    """No lugar de janela.set_titlebar(barra). cores=False: o app tem temas próprios (Player)
    e a opção "Cores do Plasma" não vale para ele."""
    janela._gurim_cores = cores
    if cores:
        provedor = Gtk.CssProvider()
        _janelas.append((janela, classe, provedor))
        _aplicar_cores(janela, classe, provedor)
    if decoracao_do_sistema():
        # sem barra própria o GTK pede a decoração ao KWin (protocolo server-decoration)
        barra.set_show_close_button(False)
        barra.get_style_context().add_class("barra-gurim")
        janela._gurim_barra = barra
    else:
        janela._gurim_barra = None
        janela.set_titlebar(barra)


def adicionar(janela, conteudo):
    """No lugar de janela.add(conteudo): com a decoração do sistema a barra do app entra no topo."""
    barra = getattr(janela, "_gurim_barra", None)
    if barra is None:
        janela.add(conteudo)
        return
    caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    caixa.pack_start(barra, False, False, 0)
    caixa.pack_start(conteudo, True, True, 0)
    caixa.show_all()
    janela.add(caixa)


def recarregar_cores():
    for janela, classe, provedor in _janelas:
        _aplicar_cores(janela, classe, provedor)


def dialogo(pai):
    cfg = ler()
    d = Gtk.Dialog(title="Aparência da janela", transient_for=pai, modal=True, use_header_bar=False)
    d.add_button("Fechar", Gtk.ResponseType.CLOSE)
    grade = Gtk.Grid(row_spacing=10, column_spacing=14, margin=18)
    d.get_content_area().add(grade)

    def linha(n, rotulo, chave, opcoes, nota):
        r = Gtk.Label(label=rotulo, xalign=1)
        combo = Gtk.ComboBoxText()
        for valor, texto in opcoes:
            combo.append(valor, texto)
        combo.set_active_id(cfg[chave])
        grade.attach(r, 0, n, 1, 1)
        grade.attach(combo, 1, n, 1, 1)
        dica = Gtk.Label(label=nota, xalign=0, wrap=True, max_width_chars=44)
        dica.get_style_context().add_class("dim-label")
        grade.attach(dica, 1, n + 1, 1, 1)

        def mudou(c):
            cfg[chave] = c.get_active_id()
            gravar(cfg)
            if chave == "cores":
                recarregar_cores()
        combo.connect("changed", mudou)

    n = 0
    if getattr(pai, "_gurim_cores", True):
        linha(0, "Cores", "cores", (("gurim", "Azul-marinho do Gurim"), ("plasma", "Cores do Plasma")),
              "As cores do Plasma acompanham o esquema de cores e o modo claro/escuro.")
        n = 2
    linha(n, "Barra de título", "decoracao",
          (("gurim", "Barra do app"), ("sistema", "Decoração do sistema (KWin)")),
          "Vale para todos os apps do Gurim. A decoração muda ao reabrir o app.")
    d.show_all()
    d.run()
    d.destroy()


def botao(barra, janela):
    """Botão de engrenagem na barra, para os apps que não têm menu."""
    b = Gtk.Button(image=Gtk.Image.new_from_icon_name("preferences-desktop-theme-symbolic", Gtk.IconSize.BUTTON),
                   relief=Gtk.ReliefStyle.NONE, tooltip_text="Aparência da janela")
    b.connect("clicked", lambda *_: dialogo(janela))
    barra.pack_end(b)
    return b
