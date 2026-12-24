"""Gurim Update: aba "Limpeza" — dependências que não são mais usadas, restos de programas removidos,
downloads de atualizações, runtimes Flatpak sem uso, registros antigos, temporários e relatórios de
travamento. Lê pelo ajudante em modo "plano" (sem senha) e limpa pelo ajudante root (pkexec), com uma
senha. Guarda aqui também a opção "Limpar o sistema depois de cada atualização" (ligada por padrão)."""
import json
import gurim_processo  # noqa: E402
import os
import subprocess
import threading

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from gurim_fontes_aba import botao, card, esc, rotulo  # noqa: E402

LIMPEZA_DESLIGADA = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")),
                                 "gurim", "update-limpeza-desligada")
ICONES = {"orfaos": "package-x-generic-symbolic", "residuos": "edit-clear-all-symbolic",
          "cache-apt": "folder-download-symbolic", "flatpak": "application-x-addon-symbolic",
          "registros": "text-x-generic-symbolic", "temporarios": "user-trash-symbolic",
          "falhas": "dialog-warning-symbolic"}


def limpar_depois_ligado():
    """Padrão: ligado. Fica desligado só se o usuário desligou (arquivo marcador)."""
    return not os.path.exists(LIMPEZA_DESLIGADA)


def definir_limpar_depois(ligar):
    if ligar:
        try:
            os.unlink(LIMPEZA_DESLIGADA)
        except FileNotFoundError:
            pass
    else:
        os.makedirs(os.path.dirname(LIMPEZA_DESLIGADA), exist_ok=True)
        open(LIMPEZA_DESLIGADA, "w").close()


def tamanho(n):
    for un in ("B", "KB", "MB", "GB"):
        if n < 1024 or un == "GB":
            return (f"{n:.0f} {un}" if un == "B" else f"{n:.1f} {un}").replace(".", ",")
        n /= 1024


def resumo_cat(c):
    n = len(c["itens"])
    if c["id"] == "registros":
        excesso = c["bytes"]
        return (f"Diário com {tamanho(c.get('journal', 0))}" + (f" · libera ~{tamanho(excesso)}" if excesso else
                                                                  " · dentro do limite"))
    if not n:
        return "Nada para limpar"
    if c["id"] in ("orfaos", "residuos", "flatpak"):
        txt = f"{n} pacote(s)" if c["id"] != "flatpak" else f"{n} runtime(s)"
    else:
        txt = f"{n} arquivo(s)"
    return txt + (f" · {tamanho(c['bytes'])}" if c["bytes"] else "")


class AbaLimpeza(Gtk.ScrolledWindow):
    def __init__(self, janela, ajudante, dados=None):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.janela, self.ajudante = janela, ajudante
        self.caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=28)
        self.add(self.caixa)
        self.dados = dados          # para testes: plano pronto em vez de ler o sistema
        self.lido = False
        self.rodando = False
        self.marcas = {}
        self.connect("map", lambda *_: self.lido or self.recarregar())

    def _limpar(self):
        for f in self.caixa.get_children():
            self.caixa.remove(f)

    def recarregar(self):
        self.lido = True
        self._limpar()
        self.caixa.pack_start(rotulo("LIMPEZA", "gu-rotulo"), False, False, 0)
        self.caixa.pack_start(rotulo("Procurando o que dá para limpar…", "gu-sub"), False, False, 0)
        self.caixa.show_all()
        if self.dados is not None:
            GLib.idle_add(self.montar, self.dados)
            return

        def tarefa():
            try:
                r = subprocess.run([self.ajudante, "plano"], capture_output=True, text=True, timeout=300)
                d = json.loads(r.stdout)
            except (OSError, ValueError, subprocess.TimeoutExpired) as e:
                d = {"erro": str(e)}
            GLib.idle_add(self.montar, d)
        threading.Thread(target=tarefa, daemon=True).start()

    # ------------------------------------------------------------ montagem
    def montar(self, d):
        self.d = d
        self._limpar()
        c = self.caixa
        c.pack_start(rotulo("LIMPEZA", "gu-rotulo"), False, False, 0)
        c.pack_start(rotulo("Limpeza do sistema", "gu-titulo"), False, False, 0)
        if "erro" in d:
            c.pack_start(rotulo("Não deu para ler o sistema: " + d["erro"], "gu-aviso"), False, False, 0)
            c.show_all()
            return False
        cats = d["categorias"]
        total = sum(x["bytes"] for x in cats)
        c.pack_start(rotulo(f"Dá para liberar cerca de <b>{tamanho(total)}</b>. Nada do que você usa sai: "
                            "o kernel em uso, o driver da placa e os pacotes do Gurim ficam protegidos, e a "
                            "remoção de pacotes é simulada antes.", "gu-sub", markup=True), False, False, 0)

        # opção: limpar depois de cada atualização
        auto = Gtk.Box(spacing=12)
        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        txt.pack_start(rotulo("<b>Limpar o sistema depois de cada atualização</b>", markup=True), False, False, 0)
        txt.pack_start(rotulo("Depois de atualizar, tira só os downloads e o lixo. Programas e configurações só saem "
                              "quando você marca na lista abaixo.", "gu-sub"),
                       False, False, 0)
        auto.pack_start(txt, True, True, 0)
        self.chave_auto = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.chave_auto.set_active(limpar_depois_ligado())
        self.chave_auto.connect("notify::active", lambda s, _p: definir_limpar_depois(s.get_active()))
        auto.pack_end(self.chave_auto, False, False, 0)
        c.pack_start(card(auto), False, False, 4)

        c.pack_start(rotulo("O QUE DÁ PARA LIMPAR", "gu-rotulo"), False, False, 6)
        self.marcas = {}
        for cat in cats:
            c.pack_start(self._card(cat), False, False, 0)

        acoes = Gtk.Box(spacing=8)
        acoes.pack_end(botao("Limpar selecionados", "gu-primario", self.limpar), False, False, 0)
        acoes.pack_end(botao("Procurar de novo", "gu-secundario", self.recarregar), False, False, 0)
        self.rot_sel = rotulo("", "gu-sub")
        acoes.pack_start(self.rot_sel, True, True, 0)
        c.pack_start(acoes, False, False, 8)
        self._contar()
        c.show_all()
        return False

    def _card(self, cat):
        vazio = not cat["itens"] and not cat["bytes"]
        topo = Gtk.Box(spacing=12)
        chk = Gtk.CheckButton(valign=Gtk.Align.CENTER)
        chk.set_active(cat.get("padrao", True) and not vazio)
        chk.set_sensitive(not vazio)
        chk.connect("toggled", lambda *_: self._contar())
        self.marcas[cat["id"]] = chk
        topo.pack_start(chk, False, False, 0)
        ic = Gtk.Image.new_from_icon_name(ICONES.get(cat["id"], "edit-clear-symbolic"), Gtk.IconSize.LARGE_TOOLBAR)
        topo.pack_start(ic, False, False, 0)
        meio = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        meio.pack_start(rotulo(f"<b>{esc(cat['titulo'])}</b>", markup=True), False, False, 0)
        meio.pack_start(rotulo(cat["descricao"], "gu-sub"), False, False, 0)
        topo.pack_start(meio, True, True, 0)
        val = rotulo(resumo_cat(cat), "gu-pacote", wrap=False, xalign=1.0)
        val.set_valign(Gtk.Align.CENTER)
        topo.pack_end(val, False, False, 0)
        filhos = [topo]
        if cat.get("presos"):
            filhos.append(rotulo("Protegidos (ficam): " + ", ".join(cat["presos"][:12]), "gu-aviso"))
        if cat["itens"]:
            ex = Gtk.Expander(label=f"Ver a lista ({len(cat['itens'])})")
            lista = rotulo("\n".join(cat["itens"][:200]) + ("\n…" if len(cat["itens"]) > 200 else ""),
                           "gu-pacote")
            lista.set_selectable(True)
            ex.add(lista)
            filhos.append(ex)
        return card(*filhos)

    def selecionados(self):
        return [k for k, b in self.marcas.items() if b.get_active() and b.get_sensitive()]

    def _contar(self):
        if not hasattr(self, "rot_sel"):
            return
        sel = self.selecionados()
        b = sum(x["bytes"] for x in self.d["categorias"] if x["id"] in sel)
        self.rot_sel.set_text(f"{len(sel)} selecionado(s) · cerca de {tamanho(b)}" if sel else "Nada selecionado")

    # ------------------------------------------------------------ limpeza
    def limpar(self):
        sel = self.selecionados()
        if self.rodando or not sel:
            return
        nomes = [x["titulo"] for x in self.d["categorias"] if x["id"] in sel]
        if not self.janela.confirmar("Limpar o sistema?", "Vai limpar:\n• " + "\n• ".join(nomes) +
                                     "\n\nPede a sua senha uma vez.", ok="Limpar"):
            return
        self.rodando = True
        self.janela.ocupado("Limpando o sistema…")
        self.janela.registrar("== Limpeza: " + " ".join(sel))

        def tarefa():
            p = subprocess.Popen(["pkexec", self.ajudante, "lote", *sel], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            res = {}
            for linha in gurim_processo.linhas(p):
                self.janela.registrar(linha)
                if linha.startswith("gurim-limpeza:"):
                    GLib.idle_add(self.janela.status.set_text, linha.split(":", 1)[1].strip()[:120])
                elif linha.startswith("{"):
                    try:
                        res = json.loads(linha)
                    except ValueError:
                        pass
            GLib.idle_add(self.terminou, p.wait(), res)
        threading.Thread(target=tarefa, daemon=True).start()

    def terminou(self, codigo, res):
        self.rodando = False
        self.janela.ocupado("", False)
        if codigo in (126, 127) and not res:
            self.janela.status.set_text("Limpeza cancelada.")
        elif codigo and not res:
            self.janela.erro("A limpeza não terminou. Veja a aba Registro.")
        else:
            txt = f"Limpeza concluída: {tamanho(res.get('liberado', 0))} liberados."
            if res.get("erro"):
                txt += " Uma parte foi pulada (veja a aba Registro)."
            self.janela.status.set_text(txt)
        self.recarregar()
        return False
