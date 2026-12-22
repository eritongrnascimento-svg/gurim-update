"""Gurim Update: aba "Snapshots" — cria, lista, restaura e apaga cópias do sistema, uma a uma.

A lista vem de /run/gurim-snapshots.json, que o ajudante root refaz a cada mudança e ao ligar o computador: ver não
pede senha. Criar, apagar e mudar opções passam pelo ajudante (pkexec); restaurar passa pelo gurim-atualizar-sistema,
que pergunta de novo e cuida do GRUB. Nada é apagado sem a pessoa pedir ou escolher um limite."""
import json
import subprocess
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from gurim_fontes_aba import botao, card, esc, rotulo  # noqa: E402

INDICE = "/run/gurim-snapshots.json"
TIPOS = {"manual": "Criado por você", "automatico": "Automático", "copia": "Cópia do sistema"}
LIMITES = (0, 3, 5, 10, 20)


def ler_indice(caminho=INDICE):
    try:
        with open(caminho, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and isinstance(d.get("lista"), list) else None
    except (OSError, ValueError):
        return None


def data(epoch):
    return time.strftime("%d/%m/%Y às %H:%M", time.localtime(epoch)) if epoch else "data desconhecida"


def gigas(n):
    return f"{n / 2**30:.1f} GB".replace(".", ",")


class AbaSnapshots(Gtk.Box):
    def __init__(self, janela, ajudante, indice=INDICE):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=28)
        self.janela, self.ajudante, self.indice = janela, ajudante, indice
        self.rodando = False
        self.connect("map", lambda *_: self.rodando or self.recarregar())

    # ------------------------------------------------------------ montagem
    def recarregar(self):
        for f in self.get_children():
            self.remove(f)
        self.pack_start(rotulo("SNAPSHOTS", "gu-rotulo"), False, False, 0)
        self.pack_start(rotulo("Voltar o sistema no tempo", "gu-titulo"), False, False, 0)
        self.pack_start(rotulo("Um snapshot guarda programas e configurações do sistema como estão agora. Sua pasta "
                               "pessoal não entra e não muda. Ele fica neste mesmo disco: não substitui um backup.",
                               "gu-sub"), False, False, 0)
        d = ler_indice(self.indice)
        if d is None:
            self.pack_start(rotulo("A lista ainda não foi lida neste computador.", "gu-aviso"), False, False, 4)
            b = botao("Ler os snapshots", "gu-primario", lambda: self.rodar(["indice"], "Lendo os snapshots…"))
            b.set_halign(Gtk.Align.START)
            self.pack_start(b, False, False, 0)
            self.show_all()
            return
        pode = not d.get("motivo")
        if not pode:
            self.pack_start(rotulo("Agora não dá para criar nem restaurar: " + str(d["motivo"]) + ".", "gu-aviso"),
                            False, False, 0)
        self.pack_start(self._criar(d, pode), False, False, 4)
        self.pack_start(self._opcoes(d, pode), False, False, 0)
        self.pack_start(rotulo(f"GUARDADOS ({len(d['lista'])})", "gu-rotulo"), False, False, 6)
        if not d["lista"]:
            self.pack_start(rotulo("Nenhum snapshot ainda.", "gu-sub"), False, False, 0)
        for item in d["lista"]:
            self.pack_start(self._item(item, pode), False, False, 0)
        self.show_all()

    def _criar(self, d, pode):
        linha = Gtk.Box(spacing=10)
        self.nome = Gtk.Entry(placeholder_text="Para que serve? Ex.: antes de trocar o driver", max_length=120)
        self.nome.connect("activate", lambda *_: self.criar())
        linha.pack_start(self.nome, True, True, 0)
        b = botao("Criar snapshot", "gu-primario", self.criar)
        linha.pack_end(b, False, False, 0)
        self.nome.set_sensitive(pode)
        b.set_sensitive(pode)
        texto = f"Livre no disco: {gigas(d.get('livre', 0))} de {gigas(d.get('total', 0))}."
        if d.get("fs") == "ext4":
            texto += " Em EXT4, o primeiro snapshot copia o sistema inteiro e leva alguns minutos; os seguintes " \
                     "guardam só o que mudou."
        return card(rotulo("<b>Guardar o sistema como está agora</b>", markup=True), linha, rotulo(texto, "gu-sub"))

    def _opcoes(self, d, pode):
        def linha(titulo, texto, controle):
            cx, t = Gtk.Box(spacing=12), Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            t.pack_start(rotulo(f"<b>{titulo}</b>", markup=True), False, False, 0)
            t.pack_start(rotulo(texto, "gu-sub"), False, False, 0)
            cx.pack_start(t, True, True, 0)
            controle.set_valign(Gtk.Align.CENTER)
            controle.set_sensitive(pode)
            cx.pack_end(controle, False, False, 0)
            return cx
        chave = Gtk.Switch(active=bool(d.get("automatico")))
        chave.connect("notify::active", lambda s, _p: self.rodar(
            ["config", "automatico", "sim" if s.get_active() else "nao"], "Guardando a opção…"))
        combo = Gtk.ComboBoxText()
        atual = d.get("limite", 0)
        for n in sorted({*LIMITES, atual}):
            combo.append(str(n), "Guardar todos" if not n else f"Só os {n} mais novos")
        combo.set_active_id(str(atual))
        combo.connect("changed", lambda c: self.limite(int(c.get_active_id()), atual))
        return card(linha("Criar um antes de cada atualização",
                          "Vale para as atualizações de programas e a troca de drivers feitas pelo Gurim Update.", chave),
                    linha("Quantos automáticos manter",
                          "Só os automáticos entram na conta. Os que você criou nunca saem sozinhos.", combo))

    def _item(self, i, pode):
        linha, texto = Gtk.Box(spacing=12), Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        texto.pack_start(rotulo(f"<b>{esc(i['descricao'] or 'Sem descrição')}</b>", markup=True), False, False, 0)
        texto.pack_start(rotulo(f"{data(i['criado'])}  ·  Gurim OS {i['versao']}  ·  {TIPOS.get(i['tipo'], '')}",
                                "gu-sub"), False, False, 0)
        linha.pack_start(texto, True, True, 0)
        apagar = botao("Apagar…", "gu-secundario", lambda: self.apagar(i))
        voltar = botao("Restaurar…", "gu-secundario", lambda: self.restaurar(i))
        for b, vale in ((apagar, pode), (voltar, pode and i.get("restaura"))):
            b.set_valign(Gtk.Align.CENTER)
            b.set_sensitive(bool(vale))
            linha.pack_end(b, False, False, 0)
        return card(linha)

    # ------------------------------------------------------------ ações
    def criar(self):
        self.rodar(["criar", self.nome.get_text().strip()], "Criando o snapshot…", "Snapshot criado.")

    def limite(self, novo, atual):
        if novo and not self.janela.confirmar(
                "Apagar automáticos antigos?", f"A cada snapshot automático novo, o Gurim Update vai apagar os "
                f"automáticos que passarem dos {novo} mais novos. Snapshots apagados não voltam.", "Aceitar"):
            novo = None
        if novo is None or novo == atual:
            GLib.idle_add(self.recarregar)
            return
        self.rodar(["config", "limite", str(novo)], "Guardando a opção…")

    def apagar(self, i):
        if self.janela.confirmar("Apagar este snapshot?", f"{i['descricao']}\n{data(i['criado'])}  ·  Gurim OS "
                                 f"{i['versao']}\n\nNão dá para desfazer. O sistema em uso e os outros snapshots "
                                 "continuam como estão.", "Apagar"):
            self.rodar(["apagar", i["id"]], "Apagando…", "Apagado.")

    def restaurar(self, i):
        self.janela.rodar_sistema(["--restaurar", i["id"]])

    def rodar(self, args, texto, pronto=""):
        if self.rodando:
            return
        self.rodando = True
        self.set_sensitive(False)
        self.janela.ocupado(texto)
        self.janela.registrar("== Snapshots: " + " ".join(args))

        def tarefa():
            erro, codigo = "", 1
            try:
                p = subprocess.Popen(["pkexec", self.ajudante, *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace")
                for linha in p.stdout:
                    self.janela.registrar(linha)
                    fala = linha.split(":", 1)[1].strip() if linha.startswith("gurim-snapshot:") else ""
                    if fala.startswith("erro:"):
                        erro = fala[5:].strip()
                    elif fala:
                        GLib.idle_add(self.janela.status.set_text, fala[:140])
                codigo = p.wait()
            except OSError as e:
                erro = str(e)
            GLib.idle_add(self.terminou, codigo, erro, pronto)
        threading.Thread(target=tarefa, daemon=True).start()

    def terminou(self, codigo, erro, pronto):
        self.rodando = False
        self.set_sensitive(True)
        self.janela.ocupado("", False)
        self.janela.contar()
        if codigo in (126, 127) and not erro:
            self.janela.status.set_text("Cancelado (senha não informada).")
        elif codigo:
            self.janela.status.set_text("Não concluído.")
            self.janela.erro(erro or "Veja a aba Registro para os detalhes.")
        else:
            self.janela.status.set_text(pronto)
        self.recarregar()
        return False
