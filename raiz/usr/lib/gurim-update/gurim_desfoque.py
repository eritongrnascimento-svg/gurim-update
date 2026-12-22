"""Desfoque de verdade atrás das janelas GTK3, igual ao da Ilha.

A Ilha usa o KWindowEffects (Qt). O GTK3 não tem isso, então o pedido vai direto ao KWin pelo mesmo
protocolo (org_kde_kwin_blur), na conexão que o GTK já abriu. A região enviada é só a da janela, com os
cantos redondos: a sombra em volta fica de fora, senão apareceria um quadrado borrado.

    disponivel()              True se o KWin desta sessão oferece o desfoque agora
    ligar(janela, raio)       pede o desfoque e acompanha o tamanho da janela
    desligar(janela)

Fora do Wayland, sem o efeito ligado ou com qualquer erro, nada muda e disponivel() devolve False.
"""
import ctypes as C
import math

import gi

gi.require_version("Gdk", "3.0")
from gi.repository import Gdk  # noqa: E402

P = C.c_void_p


class _Interface(C.Structure):
    pass


class _Mensagem(C.Structure):
    _fields_ = [("nome", C.c_char_p), ("assinatura", C.c_char_p), ("tipos", C.POINTER(P))]


_Interface._fields_ = [("nome", C.c_char_p), ("versao", C.c_int), ("n_pedidos", C.c_int),
                       ("pedidos", C.POINTER(_Mensagem)), ("n_eventos", C.c_int), ("eventos", C.POINTER(_Mensagem))]

_vazio = (P * 4)()
_pedidos_blur = (_Mensagem * 3)((b"commit", b"", _vazio), (b"set_region", b"?o", _vazio), (b"release", b"", _vazio))
_blur = _Interface(b"org_kde_kwin_blur", 1, 3, _pedidos_blur, 0, None)
_tipos_criar = (P * 2)(C.addressof(_blur), None)
_pedidos_gerente = (_Mensagem * 2)((b"create", b"no", _tipos_criar), (b"unset", b"o", _vazio))
_gerente_i = _Interface(b"org_kde_kwin_blur_manager", 1, 2, _pedidos_gerente, 0, None)

_AO_CHEGAR = C.CFUNCTYPE(None, P, P, C.c_uint32, C.c_char_p, C.c_uint32)
_AO_SAIR = C.CFUNCTYPE(None, P, P, C.c_uint32)
_e = {"libs": None, "gerente": None, "nome": None}


def _libs():
    if _e["libs"] is None:
        tela = Gdk.Display.get_default()
        if tela is None or "Wayland" not in type(tela).__name__:
            raise OSError("sem Wayland")
        w, g = C.CDLL("libwayland-client.so.0"), C.CDLL("libgdk-3.so.0")
        for f, r, a in (("wl_display_create_queue", P, [P]), ("wl_event_queue_destroy", None, [P]),
                        ("wl_proxy_create_wrapper", P, [P]), ("wl_proxy_wrapper_destroy", None, [P]),
                        ("wl_proxy_set_queue", None, [P, P]), ("wl_display_roundtrip_queue", C.c_int, [P, P]),
                        ("wl_proxy_add_listener", C.c_int, [P, P, P]), ("wl_proxy_destroy", None, [P])):
            fn = getattr(w, f)
            fn.restype, fn.argtypes = r, a
        w.wl_proxy_marshal.restype = None
        w.wl_proxy_marshal_constructor.restype = P
        w.wl_proxy_marshal_constructor_versioned.restype = P
        for f in ("gdk_wayland_display_get_wl_display", "gdk_wayland_display_get_wl_compositor",
                  "gdk_wayland_window_get_wl_surface"):
            fn = getattr(g, f)
            fn.restype, fn.argtypes = P, [P]
        _e["libs"] = (w, g, P(g.gdk_wayland_display_get_wl_display(hash(tela))),
                      P(g.gdk_wayland_display_get_wl_compositor(hash(tela))))
    return _e["libs"]


def _interface(w, nome):
    return P(C.addressof(C.c_char.in_dll(w, nome)))


def procurar():
    """Pergunta ao KWin se há desfoque agora (o efeito pode ser ligado e desligado com o app aberto)."""
    try:
        w, _g, tela, _comp = _libs()
        achado = []

        @_AO_CHEGAR
        def chegou(_d, _r, nome, interface, _v):
            if interface == b"org_kde_kwin_blur_manager":
                achado.append(nome)

        @_AO_SAIR
        def saiu(_d, _r, nome):
            if nome in achado:
                achado.remove(nome)
        fila = P(w.wl_display_create_queue(tela))
        copia = P(w.wl_proxy_create_wrapper(tela))
        w.wl_proxy_set_queue(copia, fila)
        registro = P(w.wl_proxy_marshal_constructor(copia, C.c_uint32(1), _interface(w, "wl_registry_interface"),
                                                    None))
        w.wl_proxy_wrapper_destroy(copia)
        ouvintes = (P * 2)(C.cast(chegou, P), C.cast(saiu, P))
        w.wl_proxy_add_listener(registro, ouvintes, None)
        w.wl_display_roundtrip_queue(tela, fila)
        nome = achado[-1] if achado else None
        if nome != _e["nome"]:
            _e["nome"], _e["gerente"] = nome, None
            if nome is not None:
                gerente = P(w.wl_proxy_marshal_constructor_versioned(
                    registro, C.c_uint32(0), C.byref(_gerente_i), C.c_uint32(1), C.c_uint32(nome),
                    C.c_char_p(_gerente_i.nome), C.c_uint32(1), None))
                # sem eventos: volta para a fila do GTK, porque a daqui é apagada
                w.wl_proxy_set_queue(gerente, None)
                _e["gerente"] = gerente
        w.wl_proxy_destroy(registro)
        w.wl_event_queue_destroy(fila)
    except (OSError, AttributeError, ValueError):
        _e["gerente"] = None
    return _e["gerente"] is not None


def disponivel():
    return _e["gerente"] is not None or procurar()


def recuo(raio, linha):
    """Quanto o canto redondo recua na linha dada (0 = a primeira), como em glass_region.h da Ilha."""
    d = raio - (linha + 0.5)
    return max(0, math.ceil(raio - math.sqrt(max(0.0, raio * raio - d * d)) - 0.5))


def faixas(x, y, larg, alt, raio):
    """Retângulos que cobrem a janela com os quatro cantos redondos."""
    raio = max(0, min(raio, larg // 2, alt // 2))
    lista = [(x, y + raio, larg, alt - 2 * raio)]
    for n in range(raio):
        r = recuo(raio, n)
        lista += [(x + r, y + n, larg - 2 * r, 1), (x + r, y + alt - 1 - n, larg - 2 * r, 1)]
    return lista


def retangulo(janela):
    """(x, y, largura, altura) da janela sem a sombra, contando a margem dos widgets de dentro."""
    lados = []
    for w in (janela.get_titlebar(), janela.get_child()):
        if w is not None and w.get_mapped():
            a = w.get_allocation()
            lados.append((a.x - w.get_margin_start(), a.y - w.get_margin_top(),
                          a.x + a.width + w.get_margin_end(), a.y + a.height + w.get_margin_bottom()))
    if not lados:
        return None
    x, y = min(l[0] for l in lados), min(l[1] for l in lados)
    return (x, y, max(l[2] for l in lados) - x, max(l[3] for l in lados) - y)


def area(janela):
    """O que desfocar. O KWin conta a partir do canto da janela, sem a sombra (e não do canto da superfície)."""
    r = retangulo(janela)
    return r and (0, 0, r[2], r[3])


def _pedir(janela, *_):
    raio = getattr(janela, "_gurim_desfoque", None)
    gdkw = janela.get_window()
    if raio is None or gdkw is None or not janela.get_mapped() or not disponivel():
        return False
    r = area(janela)
    solta = gdkw.get_state() & (Gdk.WindowState.MAXIMIZED | Gdk.WindowState.FULLSCREEN | Gdk.WindowState.TILED)
    pedido = (r, 0 if solta else raio, _e["nome"])
    if r is None or pedido == getattr(janela, "_gurim_desfoque_feito", None):
        return False
    w, g, _tela, comp = _libs()
    superficie = P(g.gdk_wayland_window_get_wl_surface(hash(gdkw)))
    if not superficie.value:
        return False
    regiao = P(w.wl_proxy_marshal_constructor(comp, C.c_uint32(1), _interface(w, "wl_region_interface"), None))
    for ret in faixas(*r, pedido[1]):
        w.wl_proxy_marshal(regiao, C.c_uint32(1), *(C.c_int32(int(v)) for v in ret))
    blur = P(w.wl_proxy_marshal_constructor(_e["gerente"], C.c_uint32(0), C.byref(_blur), None, superficie))
    w.wl_proxy_marshal(blur, C.c_uint32(1), regiao)
    w.wl_proxy_marshal(blur, C.c_uint32(0))
    w.wl_proxy_marshal(regiao, C.c_uint32(0))
    w.wl_proxy_destroy(regiao)
    # o KWin tira o desfoque quando o pedido é solto: o novo fica guardado e só o anterior sai
    _soltar(w, janela)
    janela._gurim_desfoque_pedido = blur
    janela._gurim_desfoque_feito = pedido
    janela.queue_draw()   # o KWin aplica no próximo quadro da janela
    return False


def _soltar(w, janela):
    antigo = getattr(janela, "_gurim_desfoque_pedido", None)
    if antigo is not None:
        janela._gurim_desfoque_pedido = None
        w.wl_proxy_marshal(antigo, C.c_uint32(2))
        w.wl_proxy_destroy(antigo)


def ligar(janela, raio=14):
    novo = getattr(janela, "_gurim_desfoque", None) is None
    janela._gurim_desfoque = raio
    if novo and not getattr(janela, "_gurim_desfoque_sinais", False):
        janela._gurim_desfoque_sinais = True
        janela.connect_after("size-allocate", _pedir)
        janela.connect_after("map-event", _pedir)
        janela.connect("unmap", lambda j: setattr(j, "_gurim_desfoque_feito", None))
    _pedir(janela)


def desligar(janela):
    if getattr(janela, "_gurim_desfoque", None) is None:
        return
    janela._gurim_desfoque = janela._gurim_desfoque_feito = None
    gdkw = janela.get_window()
    if gdkw is not None and _e["gerente"] is not None:
        w, g, _t, _c = _libs()
        w.wl_proxy_marshal(_e["gerente"], C.c_uint32(1), P(g.gdk_wayland_window_get_wl_surface(hash(gdkw))))
        _soltar(w, janela)
        janela.queue_draw()
