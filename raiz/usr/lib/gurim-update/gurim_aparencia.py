"""Gurim OS: aparência das janelas dos apps do Gurim (Player, Loja, Boas-vindas, Jogos, Segurança,
Teclado). Escolha global, guardada em ~/.config/gurim/apps.json e feita pelo menu de cada app:

  cores      "gurim"   aparência original do Gurim (padrão)
             "plasma"  "Usar tema do sistema": fundo e barra com as cores do esquema do Plasma (as do
                       Breeze GTK, que o Plasma atualiza ao trocar o esquema ou claro/escuro); vale na hora
  destaque   "gurim"   amarelo/cobalto do Gurim nos botões principais, abas e chaves (padrão)
             "sistema" "Cor de destaque do sistema": a cor de destaque do Plasma (kdeglobals); vale na
                       hora e acompanha a troca nas Configurações ao reabrir o app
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
from gi.repository import Gdk, GObject, Gtk  # noqa: E402

ARQUIVO = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                       "gurim", "apps.json")
PADRAO = {"cores": "gurim", "decoracao": "gurim", "destaque": "gurim"}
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


def destaque_do_sistema():
    """Cor de destaque do Plasma como '#rrggbb' (AccentColor do kdeglobals; sem ela, a cor de seleção
    do esquema de cores), ou '' se não der para ler."""
    caminho = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "kdeglobals")
    grupos, grupo = {}, ""
    try:
        with open(caminho, encoding="utf-8", errors="replace") as f:
            for linha in f:
                linha = linha.strip()
                if linha.startswith("[") and linha.endswith("]"):
                    grupo = linha[1:-1]
                elif "=" in linha:
                    k, _, v = linha.partition("=")
                    grupos.setdefault(grupo, {})[k.strip()] = v.strip()
    except OSError:
        return ""
    for g, k in (("General", "AccentColor"), ("Colors:Selection", "BackgroundNormal")):
        v = grupos.get(g, {}).get(k, "")
        partes = [p for p in v.split(",") if p.strip().isdigit()]
        if len(partes) >= 3:
            r, gr, b = (max(0, min(255, int(x))) for x in partes[:3])
            return f"#{r:02x}{gr:02x}{b:02x}"
        if v.startswith("#") and len(v) in (7, 9):
            return v[:7]
    return ""


def texto_sobre(cor):
    """Preto azulado ou branco, o que ler melhor em cima da cor."""
    r, g, b = (int(cor[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return "#0c1a42" if lum > 0.55 else "#ffffff"


def css_destaque(classe, cor):
    """Troca o destaque do Gurim pela cor do sistema: nos apps do motor (@m_destaque) e, nos que
    têm cores próprias, nos botões principais, abas, chaves, caixas e barras de progresso."""
    c, t = f".{classe}", texto_sobre(cor)
    return f"""
@define-color m_destaque {cor};
@define-color m_sobre_destaque {t};
{c} button.{classe}-primario {{ background-image: none; background-color: {cor}; color: {t}; }}
{c} button.{classe}-primario label {{ color: {t}; }}
{c} stackswitcher button:checked {{ border-bottom-color: {cor}; }}
{c} notebook tab:checked {{ box-shadow: inset 0 -2px {cor}; }}
{c} switch:checked {{ background-color: {cor}; border-color: {cor}; }}
{c} check:checked, {c} radio:checked {{ background-color: {cor}; border-color: {cor}; color: {t}; }}
{c} progressbar progress {{ background-image: none; background-color: {cor}; }}
{c} .cartao.marcado {{ border-color: {cor}; }}
""".encode()


def _aplicar_cores(janela, classe, provedor):
    tela = Gdk.Screen.get_default()
    Gtk.StyleContext.remove_provider_for_screen(tela, provedor)
    cfg = ler()
    css = b""
    if cfg["cores"] == "plasma":
        css += css_plasma(classe)
    cor = destaque_do_sistema() if cfg["destaque"] == "sistema" else ""
    if cor:
        css += css_destaque(classe, cor)
    if css:
        provedor.load_from_data(css)
        # acima do CSS do próprio app (APPLICATION), abaixo do gtk.css do usuário (USER)
        Gtk.StyleContext.add_provider_for_screen(tela, provedor, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)


# Menus suspensos e menus de contexto: no GTK3 a lista de uma caixa de seleção abre por cima do item
# escolhido e, perto da borda da tela ou com o Wayland limitando a posição, fica cortada com setinhas
# de rolagem. Com wrap_width a lista abre embaixo do campo, inteira, como num menu normal.
# Os menus são janelas à parte (não herdam a classe da janela do app): CSS para a tela toda do app,
# com as cores @gm_* do jeito do app: "escuro" (Segurança, Jogos, Boas-vindas, Teclado: sempre marinho),
# "motor" (Layout, Update: claro/escuro do sistema pelo gurim_motor); "Usar tema do sistema" e "Cor de
# destaque do sistema" valem por cima dos dois.
CSS_MENUS = b"""
window.popup, window.popup decoration { background-color: transparent; box-shadow: none; border-radius: 8px; }
menu, .menu, .context-menu {
    background-color: @gm_fundo; background-image: none; color: @gm_texto;
    border: 1px solid @gm_borda; border-radius: 8px; padding: 5px;
}
menu menuitem {
    min-height: 30px; padding: 2px 12px; border-radius: 5px; margin: 1px 0; border: none; outline: none;
    color: @gm_texto; background-image: none; text-shadow: none;
}
menu menuitem:hover { background-color: alpha(@gm_destaque, 0.18); color: @gm_texto;
    box-shadow: none; border: none; outline: none; }
menu menuitem:disabled { color: @gm_fraco; }
menu menuitem accelerator { color: @gm_fraco; }
menu menuitem arrow, menu menuitem check, menu menuitem radio { min-width: 16px; min-height: 16px; }
menu separator { background-color: @gm_linha; min-height: 1px; margin: 4px 6px; }
menu > arrow { background-color: @gm_fundo; color: @gm_fraco; border: none; min-height: 18px; }
"""
_menus = {"ligado": False, "modo": "escuro", "cores": None}


def _css_cores_menus():
    cfg = ler()
    if cfg["cores"] == "plasma":
        c = {"fundo": "@theme_bg_color", "texto": "@theme_fg_color", "borda": "alpha(@theme_fg_color, 0.18)",
             "linha": "alpha(@theme_fg_color, 0.10)", "fraco": "alpha(@theme_fg_color, 0.50)",
             "destaque": "@theme_selected_bg_color"}
    elif _menus["modo"] == "motor":
        c = {"fundo": "@m_opaco", "texto": "@m_texto", "borda": "@m_linha2", "linha": "@m_linha",
             "fraco": "@m_fraco", "destaque": "@m_destaque"}
    else:
        c = {"fundo": "#0a1430", "texto": "#e8ecf6", "borda": "alpha(white, 0.18)", "linha": "alpha(white, 0.09)",
             "fraco": "alpha(#e8ecf6, 0.50)", "destaque": "#F6B800"}
    cor = destaque_do_sistema() if cfg["destaque"] == "sistema" else ""
    if cor:
        c["destaque"] = cor
    return "".join(f"@define-color gm_{k} {v};\n" for k, v in c.items()).encode()


def _recarregar_menus():
    prov = _menus["cores"]
    if prov is not None:
        prov.load_from_data(_css_cores_menus())


def _combo_embaixo(combo, *_):
    # o gancho vale para o sinal "realize" de qualquer widget: filtrar as caixas de seleção
    if not isinstance(combo, Gtk.ComboBox):
        return True
    try:
        if not combo.get_wrap_width() and combo.get_model() is not None and not combo.get_has_entry():
            combo.set_wrap_width(1)
            combo.connect("size-allocate", _largura_da_lista)
            _largura_da_lista(combo)
    except Exception:
        pass
    return True


def _largura_da_lista(combo, *_):
    """Com wrap_width o GTK não alarga a lista até o campo: no mínimo a largura do campo (acertada
    antes de abrir, a cada mudança de tamanho do campo)."""
    acc = combo.get_popup_accessible()
    menu = acc.get_widget() if acc else None
    largura = combo.get_allocated_width() - 10   # 10 = padding do menu
    if menu is not None and largura > 0 and menu.get_size_request()[0] != largura:
        menu.set_size_request(largura, -1)


def _ligar_menus(modo):
    if _menus["ligado"]:
        return
    _menus["ligado"] = True
    _menus["modo"] = modo
    tela = Gdk.Screen.get_default()
    if modo == "motor":
        try:
            import gurim_motor as M
            M.aplicar(None)   # garante as cores @m_* na tela
            M.ao_mudar(lambda _e: _recarregar_menus())
        except Exception:
            _menus["modo"] = "escuro"
    cores = _menus["cores"] = Gtk.CssProvider()
    cores.load_from_data(_css_cores_menus())
    Gtk.StyleContext.add_provider_for_screen(tela, cores, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
    prov = Gtk.CssProvider()
    prov.load_from_data(CSS_MENUS)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                             Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    # toda caixa de seleção do processo, inclusive as dos diálogos abertos depois
    GObject.add_emission_hook(Gtk.ComboBox, "realize", _combo_embaixo)


def preparar(janela, barra, classe, cores=True, menus="escuro"):
    """No lugar de janela.set_titlebar(barra). cores=False: o app tem temas próprios (Player)
    e a opção "Cores do Plasma" não vale para ele. menus: "escuro" (app sempre marinho) ou "motor"
    (app que segue o claro/escuro do sistema pelo gurim_motor)."""
    janela._gurim_cores = cores
    _ligar_menus(menus)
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
    _recarregar_menus()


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
            if chave in ("cores", "destaque"):
                recarregar_cores()
        combo.connect("changed", mudou)

    n = 0
    if getattr(pai, "_gurim_cores", True):
        linha(0, "Aparência", "cores", (("gurim", "Original do Gurim"), ("plasma", "Usar tema do sistema")),
              "O tema do sistema segue o esquema de cores do Plasma e o modo claro/escuro.")
        linha(2, "Cor de destaque", "destaque", (("gurim", "Do Gurim"), ("sistema", "Cor de destaque do sistema")),
              "Botões principais, abas e chaves na cor escolhida nas Configurações do Plasma.")
        n = 4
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
