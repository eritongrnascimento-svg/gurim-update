"""Gurim Update: abas "Drivers" (placa de vídeo NVIDIA com ramos e volta ao anterior, outros
dispositivos, processador/firmware) e "Kernels" (instalar/remover, mantendo o atual e um
anterior), no lugar do mintdrivers. Lê pelo gurim_drivers; toda
mudança passa antes pela simulação (o ajudante em modo "plano", sem senha) e só depois vai ao
ajudante root (pkexec), com uma senha. Usa as classes de estilo do Gurim Update (gu-card...)."""
import json
import gurim_processo  # noqa: E402
import os
import subprocess
import tempfile
import threading

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import gurim_drivers as D  # noqa: E402
from gurim_fontes_aba import botao, card, esc, rotulo  # noqa: E402


def selo(texto, classe):
    l = rotulo(texto, "gu-selo " + classe, wrap=False)
    l.set_valign(Gtk.Align.CENTER)
    return l


class AbaDrivers(Gtk.ScrolledWindow):
    def __init__(self, janela, ajudante, dados=None):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.janela, self.ajudante = janela, ajudante
        self.caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=28)
        self.add(self.caixa)
        self.dados = dados          # para testes: dados prontos em vez de ler o sistema
        self.lido = False
        self.rodando = False
        self.mostrar_servidor = False
        self.connect("map", lambda *_: self.lido or self.recarregar())

    # ------------------------------------------------------------ leitura (fora da janela)
    @staticmethod
    def ler():
        devs = D.dispositivos()
        nvidia = [d for d in devs if any(D.ramo(x["pacote"]) for x in d["drivers"])]
        pacotes = sorted({x["pacote"] for d in nvidia for x in d["drivers"] if D.ramo(x["pacote"])})
        return {"devs": devs, "nvidia": nvidia, "versoes": D.versoes(pacotes), "atual": D.nvidia_instalado(),
                "carregado": D.nvidia_carregado(), "anterior": D.anterior(), "cpu": D.cpu(),
                "microcode": D.instalados(*(["intel-microcode", "amd64-microcode"])),
                "revisao": D.microcode_carregado(), "firmware": D.instalados("linux-firmware"),
                "sb": D.secure_boot()}

    def recarregar(self):
        self.lido = True
        self._limpar()
        self.caixa.pack_start(rotulo("DRIVERS", "gu-rotulo"), False, False, 0)
        self.caixa.pack_start(rotulo("Procurando drivers para este computador…", "gu-sub"), False, False, 0)
        self.caixa.show_all()
        if self.dados is not None:
            GLib.idle_add(self.montar, self.dados)
            return

        def tarefa():
            d = self.ler()
            GLib.idle_add(self.montar, d)
        threading.Thread(target=tarefa, daemon=True).start()

    def _limpar(self):
        for f in self.caixa.get_children():
            self.caixa.remove(f)

    # ------------------------------------------------------------ montagem
    def montar(self, d):
        self.d = d
        self._limpar()
        c = self.caixa
        c.pack_start(rotulo("DRIVERS", "gu-rotulo"), False, False, 0)
        c.pack_start(rotulo("Drivers e firmware", "gu-titulo"), False, False, 0)
        c.pack_start(rotulo("Toda troca é simulada antes (você vê o que entra e o que sai) e pede a senha uma "
                            "vez. Os kernels ficam na aba Kernels.", "gu-sub"), False, False, 0)
        for dev in d["nvidia"]:
            c.pack_start(self._card_nvidia(dev), False, False, 4)
        c.pack_start(self._card_outros(), False, False, 4)
        c.pack_start(self._card_cpu(), False, False, 4)
        c.show_all()
        return False

    def _card_nvidia(self, dev):
        d = self.d
        atual = d["atual"]
        corpo = [rotulo(f"<b>Placa de vídeo</b>  <small>{esc(dev['modelo'] or dev['fabricante'])}</small>",
                        markup=True)]
        versao_carregada, aberto = d["carregado"]
        if atual:
            r = D.ramo(atual)
            inst = d["versoes"].get(atual, ("", ""))[0]
            texto = f"Em uso: {r['nome']}" + (f" · {inst}" if inst else "")
            if versao_carregada and inst and not inst.startswith(versao_carregada):
                texto += f"  ·  carregado agora: {versao_carregada} (reinicie para trocar)"
            corpo.append(rotulo(texto, "gu-sub"))
        else:
            corpo.append(rotulo("Em uso: nouveau (driver livre, sem aceleração completa)", "gu-sub"))
        opcoes = [x for x in dev["drivers"] if D.ramo(x["pacote"])]
        opcoes.sort(key=lambda x: (-D.ramo(x["pacote"])["numero"], not D.ramo(x["pacote"])["aberto"],
                                   D.ramo(x["pacote"])["server"]))
        grupo, self.escolha = None, atual or "nenhum"
        lista = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for x in opcoes + [{"pacote": "nenhum", "recomendado": False}]:
            p = x["pacote"]
            r = D.ramo(p)
            if r and r["server"] and not self.mostrar_servidor and p != atual:
                continue
            linha = Gtk.Box(spacing=8)
            rb = Gtk.RadioButton.new_from_widget(grupo)
            grupo = grupo or rb
            rb.set_active(p == (atual or "nenhum"))
            rb.connect("toggled", lambda b, p=p: b.get_active() and setattr(self, "escolha", p))
            nome = r["nome"] if r else "Nenhum (nouveau, livre)"
            rb.add(rotulo(f"<b>{esc(nome)}</b>", markup=True, wrap=False))
            linha.pack_start(rb, False, False, 0)
            if r:
                cand = d["versoes"].get(p, ("", ""))[1]
                if cand:
                    linha.pack_start(rotulo(cand.split("-")[0], "gu-pacote", wrap=False), False, False, 0)
            if x.get("recomendado"):
                linha.pack_start(selo("RECOMENDADO", "baixo"), False, False, 0)
            if p == atual:
                linha.pack_start(selo("EM USO", "medio"), False, False, 0)
            if p == d["anterior"]:
                linha.pack_start(selo("ANTERIOR", "medio"), False, False, 0)
            lista.pack_start(linha, False, False, 0)
        corpo.append(lista)
        corpo.append(rotulo("Aberto: módulo de código aberto da NVIDIA, o indicado para RTX 20 em diante. "
                            "Proprietário: o módulo fechado, para placas antigas ou se o aberto der problema. "
                            "Servidor: ramo de suporte longo, sem as novidades para jogos.", "gu-sub"))
        acoes = Gtk.Box(spacing=8)
        chk = Gtk.CheckButton(label="Mostrar ramos de servidor")
        chk.set_active(self.mostrar_servidor)
        chk.connect("toggled", lambda b: (setattr(self, "mostrar_servidor", b.get_active()), self.montar(self.d)))
        acoes.pack_start(chk, False, False, 0)
        acoes.pack_end(botao("Trocar driver", "gu-primario",
                             lambda: self.pedir([{"op": "nvidia", "para": self.escolha}],
                                                "Trocar o driver da placa de vídeo")), False, False, 0)
        if d["anterior"]:
            b = botao(f"Voltar para o anterior ({D.ramo(d['anterior'])['nome'] if D.ramo(d['anterior']) else 'nouveau'})",
                      "gu-secundario", lambda: self.pedir([{"op": "nvidia", "para": d["anterior"]}],
                                                          "Voltar para o driver anterior"))
            acoes.pack_end(b, False, False, 0)
        corpo.append(acoes)
        return card(*corpo)

    def _card_outros(self):
        outros = [(dev, x) for dev in self.d["devs"] for x in dev["drivers"]
                  if not D.ramo(x["pacote"]) and not x["embutido"] and not x["pacote"].startswith("xserver-xorg-video")
                  and not x["pacote"].endswith("-microcode")]
        corpo = [rotulo("<b>Outros dispositivos</b>", markup=True)]
        if not outros:
            corpo.append(rotulo("Nenhum outro dispositivo precisa de driver extra: o kernel já cuida de tudo.",
                                "gu-sub"))
        inst = D.instalados(*[x["pacote"] for _d, x in outros]) if outros else {}
        for dev, x in outros:
            linha = Gtk.Box(spacing=10)
            sw = Gtk.Switch(active=x["pacote"] in inst, valign=Gtk.Align.CENTER)
            sw.connect("state-set", lambda _s, est, p=x["pacote"]: self.pedir(
                [{"op": "driver", "pacote": p, "ligar": est}], ("Instalar " if est else "Remover ") + p) or True)
            linha.pack_start(sw, False, False, 0)
            t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            t.pack_start(rotulo(f"<b>{esc(dev['modelo'] or dev['fabricante'])}</b>", markup=True), False, False, 0)
            t.pack_start(rotulo(x["pacote"] + ("  ·  livre" if x["livre"] else "  ·  proprietário"), "gu-pacote"),
                         False, False, 0)
            linha.pack_start(t, True, True, 0)
            if x["recomendado"]:
                linha.pack_end(selo("RECOMENDADO", "baixo"), False, False, 0)
            corpo.append(linha)
        return card(*corpo)

    def _card_cpu(self):
        d = self.d
        cpu = d["cpu"]
        corpo = [rotulo(f"<b>Processador e firmware</b>  <small>{esc(cpu['modelo'])}</small>", markup=True)]
        grade = Gtk.Grid(column_spacing=14, row_spacing=6)

        def linha(n, titulo, valor, extra=None):
            grade.attach(rotulo(titulo, "gu-sub", wrap=False), 0, n, 1, 1)
            v = rotulo(valor, "gu-pacote")
            v.set_hexpand(True)
            grade.attach(v, 1, n, 1, 1)
            if extra:
                grade.attach(extra, 2, n, 1, 1)
        mc = cpu["microcode"]
        if mc and mc in d["microcode"]:
            linha(0, "Microcode", f"{mc} {d['microcode'][mc]}" + (f"  ·  em uso: {d['revisao']}" if d["revisao"] else ""))
        elif mc:
            linha(0, "Microcode", f"{mc} não instalado: correções de segurança e de estabilidade do processador "
                                  "ficam de fora", botao("Instalar", "gu-secundario",
                                                         lambda: self.pedir([{"op": "microcode", "ligar": True}],
                                                                            "Instalar o microcode")))
        fw = d["firmware"].get("linux-firmware", "")
        linha(1, "Firmware do kernel", f"linux-firmware {fw}" if fw else "linux-firmware não instalado")
        linha(2, "Secure Boot", {"ligado": "ligado (os drivers prontos do Ubuntu já vêm assinados)",
                                 "desligado": "desligado"}.get(d["sb"], "sem informação"))
        self.fw_rotulo = rotulo("", "gu-pacote")
        linha(3, "Firmware dos dispositivos", "BIOS/UEFI, SSD, dock, teclado… pelo fwupd (LVFS)",
              botao("Procurar", "gu-secundario", self.procurar_fwupd))
        corpo += [grade, self.fw_rotulo]
        return card(*corpo)

    def _card_kernels(self):
        k = self.d["kernels"]
        corpo = [rotulo(f"<b>Kernels</b>  <small>em uso: {esc(k['rodando'])}</small>", markup=True)]
        for v in k["instalados"]:
            linha = Gtk.Box(spacing=8)
            linha.pack_start(rotulo(v, "gu-pacote", wrap=False), False, False, 0)
            if v == k["rodando"]:
                linha.pack_start(selo("EM USO", "baixo"), False, False, 0)
            elif v in k["protegidos"]:
                linha.pack_start(selo("RESERVA", "medio"), False, False, 0)
            if v == k["mais_novo"]:
                linha.pack_start(selo("MAIS NOVO", "baixo"), False, False, 0)
            if v not in k["protegidos"]:
                b = Gtk.Button.new_from_icon_name("user-trash-symbolic", Gtk.IconSize.BUTTON)
                b.set_tooltip_text(f"Remover o kernel {v}")
                b.connect("clicked", lambda *_, v=v: self.pedir([{"op": "kernel", "versao": v, "ligar": False}],
                                                                f"Remover o kernel {v}"))
                linha.pack_end(b, False, False, 0)
            corpo.append(linha)
        antigos = [v for v in k["instalados"] if v not in k["protegidos"]]
        corpo.append(rotulo("Ficam sempre o kernel em uso e o mais novo dos outros (reserva, no menu do GRUB em "
                            "Opções avançadas).", "gu-sub"))
        if k["disponiveis"]:
            corpo.append(rotulo("<b>Disponíveis nos repositórios</b>", markup=True))
            fluxo = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3,
                                column_spacing=8, row_spacing=6)
            for v in k["disponiveis"]:
                linha = Gtk.Box(spacing=6)
                linha.pack_start(rotulo(v, "gu-pacote", wrap=False), False, False, 0)
                linha.pack_start(botao("Instalar", "gu-secundario",
                                       lambda v=v: self.pedir([{"op": "kernel", "versao": v, "ligar": True}],
                                                              f"Instalar o kernel {v}")), False, False, 0)
                fluxo.add(linha)
            corpo.append(fluxo)
        acoes = Gtk.Box(spacing=8)
        b = botao(f"Remover os antigos ({len(antigos)})", "gu-secundario",
                  lambda: self.pedir([{"op": "kernel", "versao": v, "ligar": False} for v in antigos],
                                     "Remover os kernels antigos"))
        b.set_sensitive(bool(antigos))
        acoes.pack_end(b, False, False, 0)
        corpo.append(acoes)
        return card(*corpo)

    # ------------------------------------------------------------ fwupd
    def procurar_fwupd(self):
        self.fw_rotulo.set_text("Procurando no LVFS…")

        def tarefa():
            r = D.fwupd_atualizacoes()
            if r is None:
                t = "O fwupd não está instalado."
            elif not r:
                t = "Nenhuma atualização de firmware para os seus dispositivos."
            else:
                t = "\n".join(f"{n}: {a} → {b}" for n, a, b in r) + \
                    "\nPara gravar: feche os programas, ligue o carregador e rode “fwupdmgr update”."
            GLib.idle_add(self.fw_rotulo.set_text, t)
        threading.Thread(target=tarefa, daemon=True).start()

    # ------------------------------------------------------------ plano → simulação → aplicação
    def pedir(self, lote, titulo):
        if self.rodando:
            return
        self.rodando = True
        self.janela.status.set_text(f"Simulando: {titulo.lower()} (nada é instalado)…")
        fd, caminho = tempfile.mkstemp(prefix="gurim-drivers-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(lote, f)

        def tarefa():
            r = subprocess.run([self.ajudante, "plano", caminho], capture_output=True, text=True)
            try:
                plano = json.loads(r.stdout)
            except ValueError:
                plano = {"recusa": (r.stderr.strip().splitlines() or ["o ajudante não respondeu"])[-1]}
            GLib.idle_add(self.mostrar_plano, plano, caminho, titulo)
        threading.Thread(target=tarefa, daemon=True).start()

    def texto_plano(self, plano):
        sim = plano["simulacao"]
        partes = []
        if plano["instalar"]:
            partes.append("Instala:\n  " + "\n  ".join(plano["instalar"]))
        extra = [p for p in sim["inst"] if p.split(":")[0] not in plano["instalar"]]
        if extra:
            partes.append(f"Junto, por dependência ({len(extra)}):\n  " + "\n  ".join(extra))
        if sim["remv"]:
            partes.append(f"Remove ({len(sim['remv'])}):\n  " + "\n  ".join(sim["remv"]))
        return "\n\n".join(partes)

    def mostrar_plano(self, plano, caminho, titulo):
        if "recusa" in plano:
            os.unlink(caminho)
            self.rodando = False
            self.janela.status.set_text("")
            self.janela.erro(f"{titulo}: {plano['recusa']}")
            self.montar(self.d)
            return False
        d = Gtk.Dialog(title="Simulação", transient_for=self.janela, modal=True)
        d.set_default_size(620, 480)
        for cls in ("gu", "opaco"):
            d.get_style_context().add_class(cls)
        d.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        ok = d.add_button("Aplicar", Gtk.ResponseType.OK)
        ok.get_style_context().add_class("gu-primario")
        area = d.get_content_area()
        area.set_spacing(10)
        for m in ("start", "end", "top"):
            getattr(area, f"set_margin_{m}")(18)
        area.pack_start(rotulo("SIMULAÇÃO", "gu-rotulo"), False, False, 0)
        area.pack_start(rotulo(titulo, "gu-titulo"), False, False, 0)
        for a in plano["avisos"]:
            area.pack_start(rotulo("⚠ " + a, "gu-aviso"), False, False, 0)
        s = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        s.add(rotulo(self.texto_plano(plano), "gu-pacote"))
        area.pack_start(s, True, True, 0)
        d.show_all()
        resp = d.run()
        d.destroy()
        if resp != Gtk.ResponseType.OK:
            os.unlink(caminho)
            self.rodando = False
            self.janela.status.set_text("Nada foi mudado.")
            self.montar(self.d)
            return False
        self.aplicar(caminho, titulo)
        return False

    def aplicar(self, caminho, titulo):
        self.janela.status.set_text(titulo + "…")

        def tarefa():
            self.janela.registrar("== Drivers: " + titulo)
            p = subprocess.Popen(["pkexec", self.ajudante, "lote", caminho], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            saida = []
            for linha in gurim_processo.linhas(p):
                saida.append(linha)
                self.janela.registrar(linha)
            codigo = p.wait()
            os.unlink(caminho)
            GLib.idle_add(self.terminou, codigo, "".join(saida))
        threading.Thread(target=tarefa, daemon=True).start()

    def terminou(self, codigo, saida):
        self.rodando = False
        if codigo in (126, 127):
            self.janela.status.set_text("Cancelado.")
        elif codigo:
            erro = [l for l in saida.splitlines() if l.startswith("erro:")]
            self.janela.erro((erro[-1] if erro else "O ajudante terminou com erro") + "\n\nDetalhes na aba Registro.")
        else:
            avisos = [l[7:] for l in saida.splitlines() if l.startswith("aviso: ")]
            self.janela.status.set_text("Pronto. " + " ".join(avisos))
        self.recarregar()
        return False


class AbaKernels(AbaDrivers):
    """Aba "Kernels": os instalados (o em uso e o de reserva protegidos), os disponíveis, a limpeza (manual e
    automática), o menu do GRUB e a suspensão (o que a Administração do sistema do Mint fazia)."""

    @property
    def ajudante_inicio(self):
        """gurim-update-inicializacao, na mesma pasta do gurim-update-drivers (também no modo portátil)."""
        return os.path.join(os.path.dirname(self.ajudante), "gurim-update-inicializacao")

    def ler(self):
        d = {"kernels": D.resumo_kernels(), "inicio": None}
        try:
            r = subprocess.run([self.ajudante_inicio, "ler"], capture_output=True, text=True, timeout=30)
            d["inicio"] = json.loads(r.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        return d

    def montar(self, d):
        self.d = d
        self._limpar()
        c = self.caixa
        c.pack_start(rotulo("KERNELS", "gu-rotulo"), False, False, 0)
        c.pack_start(rotulo("Kernel Linux", "gu-titulo"), False, False, 0)
        c.pack_start(rotulo("O núcleo do sistema. Instalar um kernel novo não troca o atual até reiniciar; se der "
                            "problema, escolha o anterior no GRUB (Opções avançadas). O kernel em uso e um de "
                            "reserva nunca são removidos, e o módulo NVIDIA entra junto quando existe.", "gu-sub"),
                     False, False, 0)
        c.pack_start(self._card_kernels(), False, False, 4)
        ini = d.get("inicio")
        if ini:
            c.pack_start(self._card_limpeza(ini["limpeza"]), False, False, 4)
            c.pack_start(rotulo("INICIALIZAÇÃO E SUSPENSÃO", "gu-rotulo"), False, False, 8)
            c.pack_start(self._card_grub(ini["grub"]), False, False, 4)
            if ini["suspensao"]["modos"]:
                c.pack_start(self._card_suspensao(ini["suspensao"]), False, False, 4)
        c.show_all()
        return False

    # ------------------------------------------------------------ inicialização, suspensão, limpeza
    @staticmethod
    def _linha(titulo, sub, controle):
        b = Gtk.Box(spacing=12)
        t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        t.pack_start(rotulo(titulo), False, False, 0)
        if sub:
            t.pack_start(rotulo(sub, "gu-sub"), False, False, 0)
        b.pack_start(t, True, True, 0)
        controle.set_valign(Gtk.Align.CENTER)
        b.pack_end(controle, False, False, 0)
        return b

    @staticmethod
    def _acao(texto, f):
        """Botão "Aplicar" do card, apagado até algo mudar; devolve (caixa, botão)."""
        caixa = Gtk.Box(spacing=8)
        b = botao(texto, "gu-primario", f)
        b.set_sensitive(False)
        caixa.pack_end(b, False, False, 0)
        return caixa, b

    def _card_limpeza(self, l):
        sw = Gtk.Switch(active=l["ligada"])
        spin = Gtk.SpinButton.new_with_range(1, 4, 1)
        spin.set_value(l["manter"])
        acoes, ok = self._acao("Aplicar", lambda: self.aplicar_inicio(
            {"limpeza": {"ligada": sw.get_active(), "manter": spin.get_value_as_int()}},
            "Limpeza automática de kernels"))

        def mudou(*_):
            ok.set_sensitive((sw.get_active(), spin.get_value_as_int()) != (l["ligada"], l["manter"]))
            spin.set_sensitive(sw.get_active())
        sw.connect("notify::active", mudou)
        spin.connect("value-changed", mudou)
        spin.set_sensitive(l["ligada"])
        return card(rotulo("<b>Limpeza automática</b>", markup=True),
                    self._linha("Tirar os kernels antigos toda semana",
                                "Desligada de fábrica. Usa a mesma simulação da remoção acima: se o sistema "
                                "fosse perder qualquer outra coisa, nada é feito.", sw),
                    self._linha("Kernels guardados além do em uso",
                                "O primeiro deles é a reserva do menu do GRUB.", spin),
                    acoes)

    def _card_grub(self, g):
        menu = Gtk.Switch(active=g["menu"])
        tempo = Gtk.SpinButton.new_with_range(0, 60, 1)
        tempo.set_value(g["tempo"])
        lembrar = Gtk.Switch(active=g["lembrar"])
        args = Gtk.Entry(text=" ".join(g["argumentos"]), hexpand=True,
                         placeholder_text="ex.: nvidia-drm.fbdev=1 mem_sleep_default=deep")
        args.get_style_context().add_class("gu-pacote")

        def pedido():
            return {"menu": menu.get_active(), "tempo": tempo.get_value_as_int(),
                    "lembrar": lembrar.get_active(), "argumentos": args.get_text().split()}
        antes = {"menu": g["menu"], "tempo": g["tempo"], "lembrar": g["lembrar"], "argumentos": g["argumentos"]}
        acoes, ok = self._acao("Aplicar e refazer o GRUB",
                               lambda: self.aplicar_inicio({"grub": pedido()}, "Inicialização (GRUB)"))
        for w, sinal in ((menu, "notify::active"), (lembrar, "notify::active"), (tempo, "value-changed"),
                         (args, "changed")):
            w.connect(sinal, lambda *_: ok.set_sensitive(pedido() != antes))
        sub_lembrar = "Abre direto no último sistema que você escolheu no menu (útil com Windows ao lado)."
        if not g.get("lembrar_possivel", True):
            lembrar.set_sensitive(False)
            sub_lembrar = "Indisponível: o /boot está no Btrfs, onde o GRUB não consegue gravar a escolha."
        corpo = [rotulo("<b>Menu de inicialização (GRUB)</b>", markup=True),
                 self._linha("Mostrar o menu ao ligar",
                             "Desligado, o menu só aparece segurando Shift ou apertando Esc na partida.", menu),
                 self._linha("Tempo do menu (segundos)", "0 entra direto no sistema.", tempo),
                 self._linha("Lembrar o último sistema", sub_lembrar, lembrar),
                 rotulo("Argumentos a mais do kernel", ""),
                 args,
                 rotulo("Já vêm do Gurim: " + " ".join(g["do_sistema"]), "gu-sub"),
                 acoes]
        return card(*corpo)

    def _card_suspensao(self, s):
        corpo = [rotulo(f"<b>Suspensão</b>  <small>agora: {esc(s['agora'])}</small>", markup=True),
                 rotulo("Como o computador dorme ao fechar a tampa ou escolher Suspender. Se ele não acordar "
                        "direito, volte para o padrão.", "gu-sub")]
        grupo, escolha = None, [s["escolhida"]]
        acoes, ok = self._acao("Aplicar", lambda: self.aplicar_inicio({"suspensao": escolha[0]}, "Suspensão"))
        opcoes = [("padrao", "Padrão da placa")] + [(m["id"], m["nome"]) for m in s["modos"]]
        for ident, nome in opcoes:
            r = Gtk.RadioButton.new_with_label_from_widget(grupo, nome)
            grupo = grupo or r
            r.set_active(ident == s["escolhida"])

            def trocar(r, ident=ident):
                if r.get_active():
                    escolha[0] = ident
                    ok.set_sensitive(ident != s["escolhida"])
            r.connect("toggled", trocar)
            corpo.append(r)
        if len(s["modos"]) == 1:
            corpo.append(rotulo("Esta placa só oferece um modo de suspensão.", "gu-sub"))
        corpo.append(acoes)
        return card(*corpo)

    def aplicar_inicio(self, pedido, titulo):
        if self.rodando:
            return
        self.rodando = True
        self.janela.status.set_text(titulo + "…")
        fd, caminho = tempfile.mkstemp(prefix="gurim-inicio-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(pedido, f)

        def tarefa():
            self.janela.registrar("== Kernels: " + titulo)
            p = subprocess.Popen(["pkexec", self.ajudante_inicio, "aplicar", caminho], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            saida = []
            for linha in gurim_processo.linhas(p):
                saida.append(linha)
                self.janela.registrar(linha)
            codigo = p.wait()
            os.unlink(caminho)
            GLib.idle_add(self.terminou, codigo, "".join(saida))
        threading.Thread(target=tarefa, daemon=True).start()
