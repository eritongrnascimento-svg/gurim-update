"""Gurim Update: aba "Fontes" (repositórios oficiais, espelhos, PPAs, outros repositórios e chaves),
no lugar do mintsources. Lê pelo gurim_fontes; grava pelo ajudante root (pkexec), num lote só,
com uma senha. Usa as classes de estilo do Gurim Update (gu-card, gu-titulo...)."""
import json
import gurim_processo  # noqa: E402
import os
import re
import subprocess
import tempfile
import threading

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

import gurim_fontes as F  # noqa: E402

esc = GLib.markup_escape_text


def rotulo(texto, classe="", wrap=True, markup=False, xalign=0.0):
    l = Gtk.Label(xalign=xalign)
    (l.set_markup if markup else l.set_text)(texto)
    l.set_line_wrap(wrap)
    l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    for c in classe.split():
        l.get_style_context().add_class(c)
    return l


def botao(texto, classe, f):
    b = Gtk.Button(label=texto)
    b.get_style_context().add_class(classe)
    b.connect("clicked", lambda *_: f())
    return b


def card(*filhos, classe=""):
    c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    c.get_style_context().add_class("gu-card")
    if classe:
        c.get_style_context().add_class(classe)
    for f in filhos:
        c.pack_start(f, False, False, 0)
    return c


class AbaFontes(Gtk.ScrolledWindow):
    def __init__(self, janela, ajudante, pasta=F.PASTA, principal=F.PRINCIPAL):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.janela, self.ajudante, self.pasta, self.principal = janela, ajudante, pasta, principal
        self.caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=28)
        self.add(self.caixa)
        self.lido = False
        self.rodando = False
        self.connect("map", lambda *_: self.lido or self.recarregar())

    # ------------------------------------------------------------ montagem
    def recarregar(self):
        self.lido = True
        for f in self.caixa.get_children():
            self.caixa.remove(f)
        repos = F.listar(self.pasta, self.principal)
        c = self.caixa
        c.pack_start(rotulo("FONTES DE SOFTWARE", "gu-rotulo"), False, False, 0)
        c.pack_start(rotulo("De onde vêm os programas", "gu-titulo"), False, False, 0)
        c.pack_start(rotulo("Repositórios do Ubuntu, do Mint e do Gurim, PPAs e repositórios de terceiros. "
                            "Toda mudança pede a senha uma vez, guarda uma cópia do arquivo anterior e "
                            "atualiza a lista de pacotes no fim.", "gu-sub"), False, False, 0)
        c.pack_start(self._oficiais(repos), False, False, 4)
        c.pack_start(self._lista("PPAs", "ppa", repos, self._adicionar_ppa_linha()), False, False, 4)
        c.pack_start(self._lista("Outros repositórios", "terceiro", repos, self._adicionar_outro_linha()),
                     False, False, 4)
        manut = Gtk.Box(spacing=8)
        manut.pack_start(botao("Atualizar a lista de pacotes", "gu-secundario",
                               lambda: self.aplicar([], "Atualizando a lista de pacotes…")), False, False, 0)
        b = botao("Buscar chaves que faltam", "gu-secundario", self.chaves_faltando)
        b.set_tooltip_text("Procura no servidor de chaves do Ubuntu as chaves dos repositórios que o apt "
                           "recusa por falta de assinatura (NO_PUBKEY)")
        manut.pack_start(b, False, False, 0)
        c.pack_start(card(rotulo("<b>Manutenção</b>", markup=True), manut), False, False, 4)
        c.show_all()

    def _oficiais(self, repos):
        oficiais = [r for r in repos if r.tipo == "oficial"]
        gurim = [r for r in repos if r.tipo == "gurim"]
        corpo = [rotulo("<b>Repositórios oficiais</b>", markup=True)]
        ubuntu = [r for r in oficiais if re.search(r"ubuntu", r.uri) and "security" not in r.uri]
        mint = [r for r in oficiais if "mint" in r.uri]
        grade = Gtk.Grid(column_spacing=14, row_spacing=8)
        self.espelhos = {}
        for n, (titulo, lista, opcoes) in enumerate((("Espelho do Ubuntu", ubuntu, F.ESPELHOS_UBUNTU),
                                                     ("Espelho do Mint", mint, F.ESPELHOS_MINT))):
            if not lista:
                continue
            atual = lista[0].uri
            combo = Gtk.ComboBoxText.new_with_entry()
            for o in dict.fromkeys([atual] + opcoes):
                combo.append(o, o)
            combo.set_active_id(atual)
            combo.set_hexpand(True)
            grade.attach(rotulo(titulo, "gu-sub", wrap=False), 0, n, 1, 1)
            grade.attach(combo, 1, n, 1, 1)
            self.espelhos[titulo] = (lista[0].arquivo, atual, combo)
        corpo.append(grade)
        self.componentes = {}
        if ubuntu:
            linha = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4, column_spacing=12)
            ativos = set(ubuntu[0].componentes)
            for comp in ("main", "restricted", "universe", "multiverse"):
                chk = Gtk.CheckButton(label=comp)
                chk.set_tooltip_text(F.COMPONENTES.get(comp, ""))
                chk.set_active(comp in ativos)
                chk.set_sensitive(comp != "main")
                linha.add(chk)
                self.componentes[comp] = chk
            corpo += [rotulo("Componentes do Ubuntu", "gu-sub"), linha]
        self.fonte_codigo = Gtk.CheckButton(label="Código-fonte (deb-src), para quem compila pacotes")
        self.fonte_codigo.set_active(any(r.codigo_fonte for r in oficiais))
        corpo.append(self.fonte_codigo)
        acoes = Gtk.Box(spacing=8)
        acoes.pack_end(botao("Aplicar", "gu-primario", lambda: self.aplicar_oficiais(ubuntu, oficiais)),
                       False, False, 0)
        corpo.append(acoes)
        for r in gurim:
            corpo.append(self._linha(r, removivel=False, rotulo_extra="Repositório do Gurim (apps e correções)"))
        return card(*corpo)

    def _linha(self, r, removivel=True, rotulo_extra=""):
        linha = Gtk.Box(spacing=10)
        sw = Gtk.Switch(active=r.ligado, valign=Gtk.Align.CENTER)
        sw.set_tooltip_text("Ligado: o apt usa este repositório")
        sw.connect("state-set", lambda _s, estado, r=r: self.ligar(r, estado) or True)
        linha.pack_start(sw, False, False, 0)
        textos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        textos.pack_start(rotulo(f"<b>{esc(rotulo_extra or r.nome)}</b>", markup=True), False, False, 0)
        detalhe = f"{r.uri}  {' '.join(r.suites)}  {' '.join(r.componentes)}"
        textos.pack_start(rotulo(detalhe, "gu-pacote"), False, False, 0)
        nota = os.path.basename(r.arquivo) + ("" if r.chave else "  ·  sem chave própria (usa as globais)")
        if not F.chave_no_lugar_certo(r.chave):
            nota += "  ·  ⚠ chave fora das pastas do sistema"
        textos.pack_start(rotulo(nota, "gu-sub"), False, False, 0)
        serie = F.serie()
        outra = r.outra_versao(serie) if r.tipo in ("ppa", "terceiro") else ""
        if outra:
            textos.pack_start(rotulo(
                f"⚠ Feito para o Ubuntu {F.CODINOMES[outra]} ({outra}); o Gurim OS é baseado no Ubuntu "
                f"{F.CODINOMES.get(serie, '')} ({serie}). Os programas daqui podem não abrir, e o apt pode "
                f"trocar a versão certa por esta.", "gu-sub"), False, False, 0)
            b = botao(f"Usar {serie}", "gu-secundario", lambda r=r, de=outra, para=serie: self.trocar_versao(r, de, para))
            b.set_tooltip_text(f"Confere se o repositório tem a versão {serie} e troca {outra} por {serie}")
            b.set_valign(Gtk.Align.CENTER)
            linha.pack_end(b, False, False, 0)
        linha.pack_start(textos, True, True, 0)
        if removivel:
            b = Gtk.Button.new_from_icon_name("user-trash-symbolic", Gtk.IconSize.BUTTON)
            b.set_tooltip_text("Remover este repositório (fica uma cópia em /var/backups/gurim-fontes)")
            b.set_valign(Gtk.Align.CENTER)
            b.connect("clicked", lambda *_: self.remover(r))
            linha.pack_end(b, False, False, 0)
        return linha

    def _lista(self, titulo, tipo, repos, rodape):
        itens = [r for r in repos if r.tipo == tipo and r.tipos != ["deb-src"]]
        corpo = [rotulo(f"<b>{titulo}</b>  <small>{len(itens)}</small>", markup=True)]
        if not itens:
            corpo.append(rotulo("Nenhum.", "gu-sub"))
        for r in itens:
            corpo.append(self._linha(r))
        corpo.append(rodape)
        return card(*corpo)

    def _adicionar_ppa_linha(self):
        linha = Gtk.Box(spacing=8)
        entrada = Gtk.Entry(placeholder_text="ppa:dono/nome", hexpand=True)
        linha.pack_start(entrada, True, True, 0)
        linha.pack_start(botao("Adicionar PPA", "gu-secundario", lambda: self.adicionar_ppa(entrada.get_text())),
                         False, False, 0)
        entrada.connect("activate", lambda *_: self.adicionar_ppa(entrada.get_text()))
        return linha

    def _adicionar_outro_linha(self):
        caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        linha = Gtk.Entry(placeholder_text="deb [signed-by=…] https://exemplo.com/apt stable main", hexpand=True)
        chave = Gtk.Entry(placeholder_text="Endereço da chave (https://…), se o site indicar", hexpand=True)
        caixa.pack_start(linha, False, False, 0)
        baixo = Gtk.Box(spacing=8)
        baixo.pack_start(chave, True, True, 0)
        baixo.pack_start(botao("Adicionar repositório", "gu-secundario",
                               lambda: self.adicionar_outro(linha.get_text(), chave.get_text())), False, False, 0)
        caixa.pack_start(baixo, False, False, 0)
        return caixa

    # ------------------------------------------------------------ ações
    def ligar(self, r, estado):
        acao = "Ligando" if estado else "Desligando"
        self.aplicar([{"op": "gravar", "destino": r.arquivo,
                       "conteudo": F.texto_com_ligado(r.arquivo, r.indice, estado)}], f"{acao} {r.nome}…")

    def trocar_versao(self, r, de, para):
        self.janela.status.set_text(f"Conferindo se {r.nome} tem a versão {para}…")

        def tarefa():
            if not F.tem_suite(r.uri, r.suites[0].replace(de, para, 1)):
                GLib.idle_add(self.janela.erro, f"{r.uri} não publica a versão {para}. Nada foi mudado.")
                GLib.idle_add(self.janela.status.set_text, "")
                return
            op = {"op": "gravar", "destino": r.arquivo, "conteudo": F.texto_com_suite(r.arquivo, r.indice, de, para)}
            GLib.idle_add(self.aplicar, [op], f"Trocando {de} por {para} em {r.nome}…")
        threading.Thread(target=tarefa, daemon=True).start()

    def remover(self, r):
        if not self.janela.confirmar(f"Remover {r.nome}?",
                                     "Os programas já instalados por ele continuam, mas deixam de receber "
                                     "atualizações. Fica uma cópia do arquivo em /var/backups/gurim-fontes.",
                                     "Remover"):
            return
        with open(r.arquivo, encoding="utf-8", errors="replace") as f:
            texto = f.read()
        outros = [x for x in F.listar(self.pasta, self.principal) if x.arquivo == r.arquivo and x.indice != r.indice]
        if outros:   # o arquivo tem mais repositórios: só desliga este
            op = {"op": "gravar", "destino": r.arquivo, "conteudo": F.texto_com_ligado(r.arquivo, r.indice, False)}
        else:
            op = {"op": "remover", "destino": r.arquivo}
        del texto
        self.aplicar([op], f"Removendo {r.nome}…")

    def aplicar_oficiais(self, ubuntu, oficiais):
        ops, textos = [], {}

        def texto(arq):
            if arq not in textos:
                with open(arq, encoding="utf-8", errors="replace") as f:
                    textos[arq] = f.read()
            return textos[arq]
        comps = [c for c, chk in self.componentes.items() if chk.get_active()]
        for titulo, (arq, atual, combo) in self.espelhos.items():
            novo = (combo.get_active_text() or "").strip().rstrip("/")
            if novo and not re.match(r"^https?://[A-Za-z0-9.-]+(/\S*)?$", novo):
                self.janela.erro(f"Endereço de espelho inválido: {novo}")
                return
            mudar_comp = comps if titulo == "Espelho do Ubuntu" and comps else None
            if (novo and novo != atual.rstrip("/")) or mudar_comp:
                textos[arq] = self._ajustar(texto(arq), atual, novo if novo != atual.rstrip("/") else None,
                                            mudar_comp)
        codigo = self.fonte_codigo.get_active()
        for arq in {r.arquivo for r in oficiais if r.formato == "deb822"}:
            textos[arq] = re.sub(r"^Types:.*$", "Types: " + ("deb deb-src" if codigo else "deb"), texto(arq),
                                 flags=re.M)
        for arq, t in textos.items():
            with open(arq, encoding="utf-8", errors="replace") as f:
                if f.read() != t:
                    ops.append({"op": "gravar", "destino": arq, "conteudo": t})
        if not ops:
            self.janela.status.set_text("Nada mudou nos repositórios oficiais.")
            return
        self.aplicar(ops, "Aplicando os repositórios oficiais…")

    @staticmethod
    def _ajustar(texto, uri_atual, espelho, componentes):
        partes = re.split(r"(\n\s*\n)", texto)
        for j, p in enumerate(partes):
            m = re.search(r"^URIs:\s*(\S+)", p, re.M)
            if j % 2 or not m or m.group(1).rstrip("/") != uri_atual.rstrip("/"):
                continue
            if componentes is not None:
                p = re.sub(r"^Components:.*$", "Components: " + " ".join(componentes), p, flags=re.M)
            if espelho:
                p = re.sub(r"^URIs:.*$", "URIs: " + espelho, p, flags=re.M)
            partes[j] = p
        return "".join(partes)

    def adicionar_ppa(self, texto):
        texto = texto.strip()
        if not texto:
            return
        self.janela.status.set_text(f"Consultando {texto} no Launchpad…")

        def tarefa():
            try:
                uri, suite, fpr, desc = F.dados_ppa(texto)
                if not suite:
                    raise ValueError("Não achei a versão do Ubuntu por baixo do sistema")
                dados = F.baixar_chave_ppa(fpr).decode("ascii", "replace")
            except Exception as e:
                GLib.idle_add(self.janela.erro, f"Não deu para adicionar {texto}: {e}")
                GLib.idle_add(self.janela.status.set_text, "")
                return
            dono, nome = texto.split(":", 1)[1].split("/")
            base = f"ppa-{dono}-{nome}".replace("_", "-")
            chave = f"/etc/apt/keyrings/{base}.asc"
            ops = [{"op": "chave", "nome": base, "dados": dados},
                   {"op": "gravar", "destino": os.path.join(F.PASTA, base + ".sources"),
                    "conteudo": F.bloco_deb822(uri, suite, ["main"], chave)}]
            self.janela.registrar(f"== PPA {texto}: {desc}\n   chave {fpr}")
            GLib.idle_add(self.aplicar, ops, f"Adicionando {texto}…")
        threading.Thread(target=tarefa, daemon=True).start()

    def adicionar_outro(self, linha, url_chave):
        d = F.interpretar_linha(linha)
        if not d:
            self.janela.erro("Cole a linha do repositório como o site mostra, começando por “deb ”.")
            return
        base = F.nome_de_arquivo(d["uri"], d["suite"])

        def tarefa():
            ops, chave = [], d["chave"]
            try:
                if url_chave.strip():
                    dados = F.baixar_chave(url_chave.strip())
                    if b"BEGIN PGP PUBLIC KEY BLOCK" not in dados:
                        raise ValueError("a chave precisa estar em texto (arquivo .asc ou .key); "
                                         "chave binária .gpg ainda não é aceita aqui")
                    ops.append({"op": "chave", "nome": base, "dados": dados.decode("ascii", "replace")})
                    chave = f"/etc/apt/keyrings/{base}.asc"
            except Exception as e:
                GLib.idle_add(self.janela.erro, f"Não deu para baixar a chave: {e}")
                return
            ops.append({"op": "gravar", "destino": os.path.join(F.PASTA, base + ".sources"),
                        "conteudo": F.bloco_deb822(d["uri"], d["suite"], d["componentes"], chave, d["tipos"],
                                                   d["arquitetura"])})
            GLib.idle_add(self.aplicar, ops, f"Adicionando {d['uri']}…")
        threading.Thread(target=tarefa, daemon=True).start()

    def chaves_faltando(self):
        self.janela.status.set_text("Procurando chaves que faltam…")

        def tarefa():
            r = subprocess.run(["apt-get", "update", "-q", "-o", "Debug::NoLocking=1",
                                "-o", "Dir::State::Lists=" + tempfile.mkdtemp(prefix="gurim-fontes-")],
                               capture_output=True, text=True, stdin=subprocess.DEVNULL,
                               env={**os.environ, "LC_ALL": "C"})
            saida = r.stdout + r.stderr
            faltam = F.chaves_faltando(saida)
            if not faltam:
                GLib.idle_add(self.janela.status.set_text, "Nenhuma chave faltando.")
                return
            # Cada chave vai para /etc/apt/keyrings e vale só para o repositório que pediu por ela
            # (Signed-By). Nunca para as chaves globais: lá ela poderia assinar pacotes de qualquer
            # repositório, inclusive se passando pelos do Ubuntu.
            por_repo, repos, ops, textos = F.chaves_por_repositorio(saida), F.listar(self.pasta, self.principal), [], {}
            for k in faltam:
                alvos = [x for x in repos if x.ligado and (F._sem_barra(x.uri), x.suites[0] if x.suites else "")
                         in por_repo.get(k, set())]
                if not alvos:
                    self.janela.registrar(f"chave {k}: não achei o repositório que pede por ela; nada feito")
                    continue
                try:
                    dados = F.baixar_chave_ppa(k).decode("ascii", "replace")
                except Exception as e:
                    self.janela.registrar(f"chave {k}: {e}")
                    continue
                nome = f"gurim-{k[-16:].lower()}"
                caminho = f"/etc/apt/keyrings/{nome}.asc"
                ops.append({"op": "chave", "nome": nome, "dados": dados, "impressao": k})
                for arq in dict.fromkeys(x.arquivo for x in alvos):
                    textos[arq] = F.texto_com_chave(arq, [x.indice for x in alvos if x.arquivo == arq], caminho,
                                                    textos.get(arq))
                self.janela.registrar(f"chave {k} → {caminho}, só para: " + ", ".join(x.nome for x in alvos))
            ops += [{"op": "gravar", "destino": arq, "conteudo": t} for arq, t in textos.items()]
            if ops:
                GLib.idle_add(self.aplicar, ops, f"Instalando {sum(o['op'] == 'chave' for o in ops)} chave(s)…")
            else:
                GLib.idle_add(self.janela.status.set_text, "As chaves não foram achadas no servidor do Ubuntu.")
        threading.Thread(target=tarefa, daemon=True).start()

    def aplicar(self, ops, texto):
        """Manda o lote ao ajudante root (uma senha), sempre terminando com apt-get update."""
        if self.rodando:
            return
        self.rodando = True
        self.janela.status.set_text(texto)
        lote = list(ops) + [{"op": "atualizar"}]
        fd, caminho = tempfile.mkstemp(prefix="gurim-fontes-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(lote, f)

        def tarefa():
            self.janela.registrar("== Fontes: " + texto)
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
            faltam = F.chaves_faltando(saida)
            self.janela.status.set_text("Fontes atualizadas." + (f" Faltam {len(faltam)} chave(s): use "
                                                                 "“Buscar chaves que faltam”." if faltam else ""))
        self.recarregar()
        return False
