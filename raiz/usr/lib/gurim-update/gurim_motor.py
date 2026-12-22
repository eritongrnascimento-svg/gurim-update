"""Gurim OS: motor "vidro fino" dos apps do Gurim (GTK 3), com tema claro e escuro.

Um lugar só para as cores. O app escreve o próprio CSS usando as cores nomeadas abaixo
(@m_texto, @m_card...) e chama motor.aplicar(janela): o motor define as cores conforme o tema
do sistema e troca na hora quando o sistema passa de claro para escuro (ou o contrário).

    import gurim_motor as M
    M.aplicar(janela, css_do_app)       # css_do_app usa @m_pagina, @m_texto, @m_destaque...
    M.escuro()                          # True/False, o tema que está valendo

Cores (as mesmas da skill motor-vidro):
    m_pagina m_opaco   fundo da janela (vidro / opaco)
    m_texto m_suave m_fraco    texto principal, secundário e terciário
    m_card m_card2     fundo dos cards (normal / em destaque)
    m_linha m_linha2   bordas finas
    m_campo            fundo de campos e caixas de seleção
    m_destaque         cor de ação (amarelo no escuro, cobalto no claro: amarelo em fundo claro não lê)
    m_sobre_destaque   texto em cima de m_destaque
    m_marca            amarelo da marca (preenchimentos: barras de progresso, marcadores)
    m_ok m_aviso m_perigo     estados, com contraste certo em cada tema
    m_registro m_registro_texto    caixa de registro (log)

Qual tema vale: 1) o portal do sistema (org.freedesktop.appearance color-scheme); 2) se o portal
não responder, a claridade do fundo do tema GTK. GURIM_TEMA=claro|escuro força (testes).
"""
import os

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

AMARELO, COBALTO, MARINHO = "#F6B800", "#1F3F8F", "#0A1430"

TOKENS = {
    True: {   # escuro
        "m_pagina": f"alpha({MARINHO}, 0.88)", "m_opaco": MARINHO,
        "m_texto": "#e8ecf6", "m_suave": "alpha(#e8ecf6, 0.72)", "m_fraco": "alpha(#e8ecf6, 0.50)",
        "m_card": "alpha(white, 0.045)", "m_card2": "alpha(white, 0.08)",
        "m_linha": "alpha(white, 0.09)", "m_linha2": "alpha(white, 0.18)",
        "m_campo": "alpha(white, 0.06)",
        "m_destaque": AMARELO, "m_sobre_destaque": "#0c1a42", "m_marca": AMARELO,
        "m_ok": "#7fe7b8", "m_aviso": "#ffd46b", "m_perigo": "#ff9b9b",
        "m_registro": "alpha(black, 0.25)", "m_registro_texto": "#cfd6e6",
    },
    False: {  # claro
        "m_pagina": "alpha(#f3f4f8, 0.92)", "m_opaco": "#f3f4f8",
        "m_texto": "#0c1a42", "m_suave": "alpha(#0c1a42, 0.72)", "m_fraco": "alpha(#0c1a42, 0.52)",
        "m_card": "alpha(white, 0.70)", "m_card2": "alpha(white, 0.92)",
        "m_linha": "alpha(#0c1a42, 0.11)", "m_linha2": "alpha(#0c1a42, 0.22)",
        "m_campo": "alpha(white, 0.85)",
        "m_destaque": COBALTO, "m_sobre_destaque": "white", "m_marca": "#d99f00",
        "m_ok": "#1d7a4f", "m_aviso": "#8a5d00", "m_perigo": "#c0392b",
        "m_registro": "alpha(#0c1a42, 0.05)", "m_registro_texto": "#1c2a4f",
    },
}

_estado = {"escuro": None, "provedor": None, "ligado": False}


def _escuro_pelo_portal():
    """1 = escuro, 2 = claro, 0 = sem preferência. None se o portal não responder."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        r = bus.call_sync("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                          "org.freedesktop.portal.Settings", "ReadOne",
                          GLib.Variant("(ss)", ("org.freedesktop.appearance", "color-scheme")),
                          GLib.VariantType("(v)"), Gio.DBusCallFlags.NONE, 800, None)
        v = r.unpack()[0]
        return {1: True, 2: False}.get(int(v))
    except Exception:  # portal antigo, ausente ou lento
        return None


def _escuro_pelo_gtk():
    """Claridade do fundo do tema GTK (o Plasma troca Breeze/Breeze-Dark ao trocar o esquema)."""
    j = Gtk.Window()
    ok, cor = j.get_style_context().lookup_color("theme_bg_color")
    j.destroy()
    if not ok:
        nome = (Gtk.Settings.get_default().get_property("gtk-theme-name") or "").lower()
        return "dark" in nome or Gtk.Settings.get_default().get_property("gtk-application-prefer-dark-theme")
    return (0.2126 * cor.red + 0.7152 * cor.green + 0.0722 * cor.blue) < 0.5


def _decidir():
    forcado = os.environ.get("GURIM_TEMA", "").lower()
    if forcado in ("claro", "escuro"):
        return forcado == "escuro"
    p = _escuro_pelo_portal()
    return _escuro_pelo_gtk() if p is None else p


def escuro():
    if _estado["escuro"] is None:
        _estado["escuro"] = _decidir()
    return _estado["escuro"]


def css_cores(e=None):
    t = TOKENS[escuro() if e is None else e]
    return "".join(f"@define-color {k} {v};\n" for k, v in t.items())


def _carregar():
    tela = Gdk.Screen.get_default()
    prov = _estado["provedor"]
    if prov is None:
        prov = _estado["provedor"] = Gtk.CssProvider()
        # abaixo do CSS do app: as cores precisam existir antes dele, e o app pode redefini-las
        Gtk.StyleContext.add_provider_for_screen(tela, prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION - 1)
    prov.load_from_data(css_cores().encode())


def _mudou(*_):
    novo = _decidir()
    if novo != _estado["escuro"]:
        _estado["escuro"] = novo
        _carregar()
        for f in list(_avisar):
            f(novo)
    return False


_avisar = []


def ao_mudar(funcao):
    """funcao(escuro) quando o tema do sistema troca (para o app refazer o que desenha à mão)."""
    _avisar.append(funcao)


def _vigiar():
    if _estado["ligado"]:
        return
    _estado["ligado"] = True
    s = Gtk.Settings.get_default()
    s.connect("notify::gtk-theme-name", lambda *_: GLib.idle_add(_mudou))
    s.connect("notify::gtk-application-prefer-dark-theme", lambda *_: GLib.idle_add(_mudou))
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

        def sinal(_c, _r, _o, _i, _s, params):
            ns, chave, _v = params.unpack()
            if ns == "org.freedesktop.appearance" and chave == "color-scheme":
                GLib.idle_add(_mudou)
        bus.signal_subscribe("org.freedesktop.portal.Desktop", "org.freedesktop.portal.Settings",
                             "SettingChanged", "/org/freedesktop/portal/desktop", None,
                             Gio.DBusSignalFlags.NONE, sinal)
    except Exception:
        pass


def aplicar(janela, css_do_app=""):
    """Instala as cores (uma vez por processo) e o CSS do app (que usa as cores nomeadas)."""
    _ = escuro()
    _carregar()
    _vigiar()
    try:   # cantos redondos e fundo escolhido valem para todo app que usa as cores do Gurim
        import gurim_aparencia
        gurim_aparencia.ligar_moldura()
    except Exception:
        pass
    if css_do_app:
        prov = Gtk.CssProvider()
        prov.load_from_data(css_do_app.encode() if isinstance(css_do_app, str) else css_do_app)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        return prov
    return None
