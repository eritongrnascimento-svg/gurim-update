"""Gurim OS: fontes de software do APT (repositórios, PPAs e chaves), lidas e montadas para o
Gurim Update. Substitui o mintsources: só leitura aqui; quem grava é o ajudante root
/usr/libexec/gurim-update-fontes (pelo pkexec), que valida tudo de novo.

Formatos:
  *.sources  deb822 (um ou mais blocos "Types/URIs/Suites/Components/Signed-By/Enabled")
  *.list     uma linha por repositório ("deb [opções] URI suíte componentes"); "# deb" = desligada
"""
import glob
import json
import os
import re
import urllib.parse
import urllib.request

PASTA = "/etc/apt/sources.list.d"
PRINCIPAL = "/etc/apt/sources.list"
OFICIAL = os.path.join(PASTA, "official-package-repositories.sources")
GURIM = os.path.join(PASTA, "gurim.sources")
NOME_VALIDO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")

# Espelhos conhecidos (o oficial e os do Brasil primeiro)
ESPELHOS_UBUNTU = ["http://archive.ubuntu.com/ubuntu", "http://br.archive.ubuntu.com/ubuntu",
                   "https://mirror.ufscar.br/ubuntu", "https://ubuntu.c3sl.ufpr.br/ubuntu",
                   "http://mirror.unesp.br/ubuntu"]
ESPELHOS_MINT = ["http://packages.linuxmint.com", "https://mint-packages.c3sl.ufpr.br",
                 "https://mirror.ufscar.br/mint-archive"]
COMPONENTES = {"main": "Livres, mantidos pelo Ubuntu", "restricted": "Drivers proprietários",
               "universe": "Livres, mantidos pela comunidade", "multiverse": "Não livres (codecs, jogos)",
               "upstream": "Pacotes do Mint", "import": "Importados pelo Mint", "backport": "Versões novas do Mint"}
# Servidores do Ubuntu e do Mint (pelo nome do servidor, nunca só pelo caminho: o Insync, por exemplo,
# publica em http://apt.insync.io/ubuntu e não é um espelho do Ubuntu).
HOSTS_OFICIAIS = re.compile(r"(^|\.)(archive|security|ports)\.ubuntu\.com$|^packages\.linuxmint\.com$")
# Codinomes do Ubuntu, para avisar quando um repositório de fora foi feito para outra versão
CODINOMES = {"trusty": "14.04", "xenial": "16.04", "bionic": "18.04", "focal": "20.04", "jammy": "22.04",
             "noble": "24.04", "oracular": "24.10", "plucky": "25.04", "questing": "25.10", "resolute": "26.04"}
# Onde uma chave de repositório pode morar (pastas só do root). Uma chave fora daqui, numa pasta que o
# usuário consegue mudar, deixaria qualquer programa trocar a assinatura que o apt aceita.
PASTAS_CHAVES = ("/etc/apt/keyrings/", "/usr/share/keyrings/", "/etc/apt/trusted.gpg.d/")


def _sem_barra(uri):
    return uri.rstrip("/").lower()


ESPELHOS = {_sem_barra(u) for u in ESPELHOS_UBUNTU + ESPELHOS_MINT}


class Repo:
    """Um repositório (um bloco deb822 ou uma linha de .list)."""

    def __init__(self, arquivo, indice, tipos, uris, suites, componentes, opcoes, ligado, formato):
        self.arquivo, self.indice, self.formato = arquivo, indice, formato
        self.tipos, self.uris, self.suites, self.componentes = tipos, uris, suites, componentes
        self.opcoes, self.ligado = opcoes, ligado   # opcoes: dict (Signed-By, Architectures...)

    @property
    def uri(self):
        return self.uris[0] if self.uris else ""

    @property
    def ppa(self):
        m = re.match(r"https?://ppa\.(?:launchpad|launchpadcontent)\.net/([^/]+)/([^/]+)", self.uri)
        return f"ppa:{m.group(1)}/{m.group(2)}" if m else ""

    @property
    def tipo(self):
        """oficial, gurim, ppa ou terceiro."""
        if self.arquivo == GURIM or "gurim-apt" in self.uri:
            return "gurim"
        if self.ppa:
            return "ppa"
        return "oficial" if self.oficial else "terceiro"

    @property
    def oficial(self):
        """Ubuntu ou Mint: servidor oficial, espelho conhecido ou, só no arquivo do Mint e no
        sources.list, um espelho escolhido à mão que serve apenas componentes do Ubuntu/Mint."""
        url = urllib.parse.urlparse(self.uri)
        if HOSTS_OFICIAIS.search((url.hostname or "").lower()) or _sem_barra(self.uri) in ESPELHOS:
            return True
        comps = set(self.componentes)
        return (self.arquivo in (OFICIAL, PRINCIPAL) and bool(comps) and comps <= set(COMPONENTES)
                and bool(re.search(r"/ubuntu/?$|mint", (url.netloc + url.path).lower())))

    @property
    def codinome(self):
        """Codinome do Ubuntu na suíte ("xenial" em "xenial-updates"), se for um."""
        base = (self.suites[0] if self.suites else "").split("-")[0].lower()
        return base if base in CODINOMES else ""

    def outra_versao(self, serie_sistema):
        """Codinome do Ubuntu para o qual o repositório foi feito, quando não é o do sistema."""
        c = self.codinome
        return c if c and serie_sistema and c != serie_sistema else ""

    @property
    def nome(self):
        if self.ppa:
            return self.ppa
        host = urllib.parse.urlparse(self.uri).netloc or self.uri
        return f"{host} · {' '.join(self.suites)}"

    @property
    def codigo_fonte(self):
        return "deb-src" in self.tipos

    @property
    def chave(self):
        return self.opcoes.get("Signed-By", "")

    def __repr__(self):
        return f"<Repo {self.nome} {'on' if self.ligado else 'off'} {os.path.basename(self.arquivo)}#{self.indice}>"


# ------------------------------------------------------------------ leitura
def _blocos_deb822(texto):
    """[(campos, linhas)] — campos com as chaves como estão no arquivo; linhas de continuação
    (Signed-By com a chave embutida) juntadas com \\n."""
    blocos, atual, chave = [], {}, None
    for linha in texto.splitlines() + [""]:
        if linha.startswith("#"):
            continue
        if not linha.strip():
            if atual:
                blocos.append(atual)
            atual, chave = {}, None
            continue
        if linha[0] in " \t" and chave:
            atual[chave] += "\n" + linha.strip()
            continue
        k, _, v = linha.partition(":")
        chave = k.strip()
        atual[chave] = v.strip()
    return blocos


def _sim(v):
    return v.strip().lower() not in ("no", "false", "0")


def ler_sources(caminho, texto=None):
    if texto is None:
        with open(caminho, encoding="utf-8", errors="replace") as f:
            texto = f.read()
    repos = []
    for i, b in enumerate(_blocos_deb822(texto)):
        if "URIs" not in b:
            continue
        opcoes = {k: v for k, v in b.items() if k not in ("Types", "URIs", "Suites", "Components", "Enabled")}
        repos.append(Repo(caminho, i, b.get("Types", "deb").split(), b["URIs"].split(), b.get("Suites", "").split(),
                          b.get("Components", "").split(), opcoes, _sim(b.get("Enabled", "yes")), "deb822"))
    return repos


LINHA = re.compile(r"^\s*(#\s*)?(deb|deb-src)\s+(\[[^\]]*\]\s+)?(\S+)\s+(\S+)\s*(.*?)\s*$")


def ler_list(caminho, texto=None):
    if texto is None:
        with open(caminho, encoding="utf-8", errors="replace") as f:
            texto = f.read()
    repos = []
    for i, linha in enumerate(texto.splitlines()):
        m = LINHA.match(linha)
        if not m:
            continue
        opcoes = {}
        for par in (m.group(3) or "").strip(" []").split():
            k, _, v = par.partition("=")
            opcoes[{"signed-by": "Signed-By", "arch": "Architectures"}.get(k, k)] = v
        repos.append(Repo(caminho, i, [m.group(2)], [m.group(4)], [m.group(5)], m.group(6).split(), opcoes,
                          not m.group(1), "list"))
    return repos


def listar(pasta=PASTA, principal=PRINCIPAL):
    repos = []
    arquivos = ([principal] if os.path.isfile(principal) else []) + \
        sorted(glob.glob(os.path.join(pasta, "*.list")) + glob.glob(os.path.join(pasta, "*.sources")))
    for a in arquivos:
        try:
            repos += ler_sources(a) if a.endswith(".sources") else ler_list(a)
        except OSError:
            continue
    return repos


# ------------------------------------------------------------------ montagem (texto novo de um arquivo)
def texto_com_ligado(caminho, indice, ligado):
    """Texto do arquivo com o repositório `indice` ligado/desligado (o resto intacto)."""
    with open(caminho, encoding="utf-8", errors="replace") as f:
        texto = f.read()
    if caminho.endswith(".sources"):
        partes = re.split(r"(\n\s*\n)", texto)   # blocos e os separadores
        n = -1
        for j, p in enumerate(partes):
            if j % 2 or not re.search(r"^URIs:", p, re.M):
                continue
            n += 1
            if n == indice:
                if re.search(r"^Enabled:.*$", p, re.M):
                    p = re.sub(r"^Enabled:.*$", f"Enabled: {'yes' if ligado else 'no'}", p, flags=re.M)
                else:
                    p = p.rstrip("\n") + f"\nEnabled: {'yes' if ligado else 'no'}"
                partes[j] = p
        return "".join(partes)
    linhas = texto.splitlines()
    m = LINHA.match(linhas[indice])
    if m:
        corpo = linhas[indice][m.start(2):]
        linhas[indice] = corpo if ligado else "# " + corpo
    return "\n".join(linhas) + "\n"


def _trocar_no_bloco(caminho, indices, f_bloco, f_linha, texto=None):
    """Texto do arquivo com os repositórios `indices` (um número ou vários) passados por f_bloco
    (deb822) ou f_linha (.list). `texto`: parte de um texto já mudado em vez do arquivo."""
    indices = {indices} if isinstance(indices, int) else set(indices)
    if texto is None:
        with open(caminho, encoding="utf-8", errors="replace") as f:
            texto = f.read()
    if caminho.endswith(".sources"):
        partes = re.split(r"(\n\s*\n)", texto)
        n = -1
        for j, p in enumerate(partes):
            if j % 2 or not re.search(r"^URIs:", p, re.M):
                continue
            n += 1
            if n in indices:
                partes[j] = f_bloco(p)
        return "".join(partes)
    linhas = texto.splitlines()
    for i in indices:
        m = LINHA.match(linhas[i])
        if m:
            linhas[i] = f_linha(linhas[i], m)
    return "\n".join(linhas) + "\n"


def texto_com_suite(caminho, indice, de, para):
    """Troca o codinome `de` por `para` nas suítes do repositório `indice` ("xenial-updates" também)."""
    troca = re.compile(rf"(?<![\w-]){re.escape(de)}(?=$|[\s-])")

    def bloco(p):
        return re.sub(r"^(Suites:)(.*)$", lambda m: m.group(1) + troca.sub(para, m.group(2)), p, flags=re.M)

    def linha(texto, m):
        return texto[:m.start(5)] + troca.sub(para, m.group(5)) + texto[m.end(5):]
    return _trocar_no_bloco(caminho, indice, bloco, linha)


def texto_com_chave(caminho, indices, chave, texto=None):
    """Liga os repositórios `indices` à chave `chave` (Signed-By), no lugar das chaves globais."""
    def bloco(p):
        p = re.sub(r"^Signed-By:.*(\n[ \t].*)*", "", p, flags=re.M).rstrip("\n")
        p = re.sub(r"\n{2,}", "\n", p)
        return p + f"\nSigned-By: {chave}"

    def linha(texto, m):
        opcoes = [o for o in (m.group(3) or "").strip(" []").split() if not o.startswith("signed-by=")]
        opcoes.append(f"signed-by={chave}")
        return texto[:m.start(2)] + f"{m.group(2)} [{' '.join(opcoes)}] " + texto[m.start(4):]
    return _trocar_no_bloco(caminho, indices, bloco, linha, texto)


def tem_suite(uri, suite, timeout=15):
    """O repositório publica a suíte? (procura dists/<suíte>/InRelease ou Release). Usa a rede."""
    if not re.match(r"^https?://", uri):
        return False
    for nome in ("InRelease", "Release"):
        url = f"{uri.rstrip('/')}/dists/{suite}/{nome}"
        try:
            pedido = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "gurim-update"})
            with urllib.request.urlopen(pedido, timeout=timeout) as r:
                if r.status == 200:
                    return True
        except Exception:
            continue
    return False


def chave_no_lugar_certo(caminho):
    """Signed-By aponta para uma pasta só do root (ou está vazio / embutido)."""
    if not caminho:
        return True
    return all(os.path.normpath(c).startswith(PASTAS_CHAVES) for c in caminho.replace(",", " ").split()
               if c.startswith("/"))


def texto_ajustar(caminho, uri_atual, espelho=None, componentes=None):
    """Texto do arquivo deb822 com o espelho e/ou os componentes trocados em todos os blocos que
    usam `uri_atual` (ex.: o arquivo do Ubuntu, base, updates e backports juntos; a segurança,
    que tem outro endereço, fica como está)."""
    with open(caminho, encoding="utf-8", errors="replace") as f:
        texto = f.read()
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


def texto_codigo_fonte(caminho, ligado):
    """Liga/desliga deb-src em todos os blocos de um arquivo deb822 (como o mintsources faz)."""
    with open(caminho, encoding="utf-8", errors="replace") as f:
        texto = f.read()
    tipos = "deb deb-src" if ligado else "deb"
    return re.sub(r"^Types:.*$", "Types: " + tipos, texto, flags=re.M)


def bloco_deb822(uri, suite, componentes, chave="", tipos="deb", arquitetura=""):
    linhas = [f"Types: {tipos}", f"URIs: {uri}", f"Suites: {suite}"]
    if componentes:
        linhas.append("Components: " + " ".join(componentes))
    if arquitetura:
        linhas.append(f"Architectures: {arquitetura}")
    if chave:
        linhas.append(f"Signed-By: {chave}")
    return "\n".join(linhas) + "\n"


def interpretar_linha(texto):
    """'deb [signed-by=...] URI suíte comp...' → dict, ou None se não for uma linha de repositório."""
    m = LINHA.match(texto.strip())
    if not m or m.group(1):
        return None
    opcoes = dict(p.partition("=")[::2] for p in (m.group(3) or "").strip(" []").split())
    return {"tipos": m.group(2), "uri": m.group(4), "suite": m.group(5), "componentes": m.group(6).split(),
            "chave": opcoes.get("signed-by", ""), "arquitetura": opcoes.get("arch", "")}


def nome_de_arquivo(uri, suite=""):
    host = urllib.parse.urlparse(uri).netloc or "repositorio"
    base = re.sub(r"[^A-Za-z0-9.-]+", "-", (host + "-" + suite).strip("-")).strip("-.").lower()
    return base[:60] or "repositorio"


# ------------------------------------------------------------------ PPA
def serie():
    """Codinome do Ubuntu por baixo do Mint/Gurim (para PPAs): UBUNTU_CODENAME do os-release."""
    for c in ("/etc/upstream-release/lsb-release", "/usr/lib/os-release", "/etc/os-release"):
        try:
            with open(c, encoding="utf-8") as f:
                t = f.read()
        except OSError:
            continue
        m = re.search(r"^(?:UBUNTU_CODENAME|DISTRIB_CODENAME)=\"?([a-z]+)", t, re.M)
        if m:
            return m.group(1)
    return ""


def dados_ppa(ppa, timeout=20):
    """ppa:dono/nome → (uri, suíte, impressão digital da chave, descrição). Usa a rede."""
    m = re.fullmatch(r"ppa:([a-z0-9][a-z0-9+.-]*)/([a-z0-9][a-z0-9+.-]*)", ppa.strip().lower())
    if not m:
        raise ValueError("Escreva no formato ppa:dono/nome")
    dono, nome = m.groups()
    url = f"https://api.launchpad.net/1.0/~{dono}/+archive/ubuntu/{nome}"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "gurim-update"}),
                                timeout=timeout) as r:
        info = json.load(r)
    fpr = info.get("signing_key_fingerprint") or ""
    if not re.fullmatch(r"[0-9A-F]{40}", fpr):
        raise ValueError("Esse PPA não tem chave de assinatura publicada")
    return (f"https://ppa.launchpadcontent.net/{dono}/{nome}/ubuntu", serie(), fpr,
            info.get("description") or info.get("displayname") or "")


def baixar_chave_ppa(fpr, timeout=20):
    url = f"https://keyserver.ubuntu.com/pks/lookup?op=get&options=mr&search=0x{fpr}"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "gurim-update"}),
                                timeout=timeout) as r:
        dados = r.read(256 * 1024)
    if b"BEGIN PGP PUBLIC KEY BLOCK" not in dados:
        raise ValueError("O servidor de chaves não devolveu a chave do PPA")
    return dados


def baixar_chave(url, timeout=20):
    if not url.startswith("https://"):
        raise ValueError("A chave precisa vir de um endereço https://")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "gurim-update"}),
                                timeout=timeout) as r:
        return r.read(256 * 1024)


# ------------------------------------------------------------------ chaves faltando
def chaves_faltando(saida_apt):
    """Impressões/IDs de chave de 'NO_PUBKEY XXXX' na saída do apt update."""
    return sorted(set(re.findall(r"NO_PUBKEY ([0-9A-F]{8,40})", saida_apt)))


ENDERECO_APT = re.compile(r"((?:https?|ftp|file)://\S+)\s+(\S+)\s+(?:InRelease|Release)")


def chaves_por_repositorio(saida_apt):
    """{chave: {(endereço, suíte), ...}}: de qual repositório veio cada 'NO_PUBKEY'. O apt escreve o
    endereço na mesma linha ("W: GPG error: <uri> <suíte> InRelease: ... NO_PUBKEY X") ou na linha
    "Err:N <uri> <suíte> InRelease" logo antes."""
    achadas, ultimo = {}, None
    for linha in saida_apt.splitlines():
        m = ENDERECO_APT.search(linha)
        if m:
            ultimo = (_sem_barra(m.group(1)), m.group(2))
        for k in re.findall(r"NO_PUBKEY ([0-9A-F]{8,40})", linha):
            if ultimo:
                achadas.setdefault(k, set()).add(ultimo)
    return achadas
