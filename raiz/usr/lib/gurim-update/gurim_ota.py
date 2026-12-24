"""Gurim OTA — cliente do servidor de atualização (usado pelo Gurim Update e pelo gurim-ota-baixar).

Confiança: só a chave pública guardada no sistema (/usr/share/gurim/ota/chave-ota.gpg). O índice
canais.json é conferido pela assinatura (gpgv), pela validade e contra volta no tempo
(gurim_recovery_ota); o manifesto de cada versão é conferido pelo SHA-256 que está no índice assinado;
cada arquivo baixado é conferido pelo SHA-256 do manifesto. Nada é usado antes de conferido.

Dois servidores: o principal e a reserva. As duas listas são lidas juntas e vale a mais nova; no empate, a do
principal. No download, o arquivo que falhar em um servidor continua no outro, do ponto em que parou.

Formatos do canal:
  {"versao", "nome", "manifesto", "manifesto_sha256", ...}   árvore da ISO, arquivo por arquivo
  {"versao", "iso": {"url", "tamanho", "sha256"}}              só a ISO inteira
"""
import errno
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import Request, build_opener

import gurim_recovery_ota as V

CONF = "/etc/gurim/ota.conf"
CHAVE = "/usr/share/gurim/ota/chave-ota.gpg"
# Portátil (AppImage/executável do Gurim Update): a chave vai junto, em usr/share ao lado de usr/lib
_CHAVE_JUNTO = os.path.normpath(os.path.join(os.path.dirname(os.path.realpath(__file__)),
                                             "../../share/gurim/ota/chave-ota.gpg"))
if not os.path.isfile(CHAVE) and os.path.isfile(_CHAVE_JUNTO):
    CHAVE = _CHAVE_JUNTO
BASE_PADRAO = "https://dl.gurimos.cloud/gurim"
RESERVA_PADRAO = "https://dl1.gurimos.cloud/gurim"
# Da árvore da ISO, só o que o gurim-atualizar-sistema usa (o menu de boot da ISO não precisa vir)
PASTAS_DA_ATUALIZACAO = ("casper/", "pool/", "dists/", ".disk/")
# O driver NVIDIA da mídia (~580 MB) só serve para quem tem placa NVIDIA
PASTA_NVIDIA = "pool/non-free/n/nvidia-gurim/"
LIMITE_MANIFESTO = 64 * 1024 * 1024


class ErroOta(Exception):
    pass


def servidores():
    """Endereços na ordem de uso. Quem trocou o "base" no ota.conf só recebe a reserva que ele mesmo escrever."""
    conf = {}
    try:
        with open(CONF, encoding="utf-8") as f:
            for ln in f:
                k, _, v = ln.strip().partition("=")
                if k.strip() in ("base", "reserva"):
                    conf[k.strip()] = v.strip().rstrip("/")
    except OSError:
        pass
    principal = conf.get("base") or BASE_PADRAO
    reserva = conf.get("reserva", RESERVA_PADRAO if principal == BASE_PADRAO else "")
    lista = [principal] + ([reserva] if reserva and reserva != principal else [])
    if any(urlsplit(b).scheme != "https" for b in lista):
        raise ErroOta("O endereço do servidor de atualização precisa usar HTTPS.")
    return lista


class Fontes:
    """Os servidores de um download: usa um até ele falhar e então passa para o próximo."""

    def __init__(self, bases):
        self.bases = list(bases)

    @property
    def atual(self):
        return self.bases[0]

    def trocar(self):
        self.bases.append(self.bases.pop(0))


def _fontes(url_base=None):
    bases = [url_base] if url_base else servidores()
    return Fontes(sorted(bases, key=lambda b: b != _da_lista))     # começa pelo servidor que deu a lista em uso


_da_lista = None


def configurado():
    return os.path.isfile(CHAVE)


def chave_versao(v):
    """'0.5.2-beta1' → comparável. Igual ao sort -V para o formato das versões do Gurim."""
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.findall(r"\d+|[a-z]+", v.lower())]


def versao_instalada(os_release="/usr/lib/os-release"):
    try:
        with open(os_release, encoding="utf-8") as f:
            for ln in f:
                if ln.startswith("VERSION="):
                    return ln.split("=", 1)[1].strip().strip('"').split()[0]
    except OSError:
        pass
    return ""


def _ler_lista(b, trabalho):
    """Uma lista conferida pela assinatura e pela validade: (conteúdo, bytes)."""
    try:
        indice = V.baixar(b + "/canais.json", 256 * 1024)
        assinatura = V.baixar(b + "/canais.json.asc", 32 * 1024)
        conteudo = V.verificar(indice, assinatura, Path(CHAVE), trabalho)
        if V.datetime.fromisoformat(conteudo["expira"]) <= V.datetime.now(V.UTC):
            raise ErroOta("A lista de versões do servidor está vencida.")
        return conteudo, indice
    except V.subprocess.CalledProcessError:
        raise ErroOta("A assinatura da lista de versões não confere. Nada foi baixado.")
    except (OSError, ValueError, KeyError, TypeError, V.subprocess.TimeoutExpired) as e:
        raise ErroOta(f"Não deu para ler o servidor de atualização: {e}")


def ler_canais(estado=None, trabalho=None, url_base=None):
    """A lista conferida mais nova entre os servidores. Só falha se nenhum tiver uma lista válida.
    estado: pasta persistente (root) que recusa lista mais velha que a já aceita."""
    global _da_lista
    bases = [url_base] if url_base else servidores()
    trabalho = Path(trabalho or tempfile.gettempdir())
    trabalho.mkdir(parents=True, exist_ok=True)

    def ler(b):
        try:
            return _ler_lista(b, trabalho), None
        except ErroOta as e:
            return None, e
    with ThreadPoolExecutor(len(bases)) as ex:
        respostas = list(ex.map(ler, bases))
    boas = [(lista, b) for (lista, _), b in zip(respostas, bases) if lista]
    if not boas:
        raise respostas[0][1]
    # max() fica com a primeira no empate: o principal
    (conteudo, indice), b = max(boas, key=lambda x: V.datetime.fromisoformat(x[0][0]["gerado"]))
    if estado:
        try:
            V.proteger_indice(conteudo, indice, Path(estado))
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise ErroOta(f"Não deu para ler o servidor de atualização: {e}")
    _da_lista = b
    return conteudo


def situacao(canais, instalada=None):
    """O que oferecer: {"atualizar": canal|None, "voltar": canal|None, "instalada": v}."""
    instalada = instalada or versao_instalada()
    rec, est = canais["canais"]["recente"], canais["canais"]["estavel"]
    ki = chave_versao(instalada) if instalada else None
    return {
        "instalada": instalada,
        "atualizar": rec if ki is None or chave_versao(rec["versao"]) > ki else None,
        "voltar": est if ki is not None and chave_versao(est["versao"]) < ki else None,
    }


def tamanho_do_canal(entrada, manifesto=None):
    if "iso" in entrada:
        return int(entrada["iso"]["tamanho"])
    if manifesto:
        return sum(a["tamanho"] for a in arquivos_da_atualizacao(manifesto))
    return None


def caminho_seguro(rel):
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel or "\x00" in rel:
        return False
    partes = rel.split("/")
    return all(p not in ("", ".", "..") for p in partes)


def _abrir(url, inicio=0):
    if urlsplit(url).scheme != "https":
        raise ErroOta("O endereço precisa usar HTTPS.")
    req = Request(url, headers={"User-Agent": "gurim-update"})
    if inicio:
        req.add_header("Range", f"bytes={inicio}-")
    return build_opener(V.SomenteHttps()).open(req, timeout=30)


def baixar_manifesto(entrada, trabalho, url_base=None):
    fontes = url_base if isinstance(url_base, Fontes) else _fontes(url_base)
    rel = entrada.get("manifesto")
    if not caminho_seguro(rel or ""):
        raise ErroOta("Caminho do manifesto inválido.")
    erro = None
    for _ in list(fontes.bases):
        try:
            dados = V.baixar(f"{fontes.atual}/{rel}", LIMITE_MANIFESTO)
            if hashlib.sha256(dados).hexdigest() == entrada.get("manifesto_sha256"):
                break
            erro = erro or ErroOta("O manifesto da versão não confere com a lista assinada.")
        except (OSError, ValueError) as e:
            erro = erro or ErroOta(f"Não deu para baixar o manifesto da versão: {e}")
        fontes.trocar()
    else:
        raise erro
    m = json.loads(dados, object_pairs_hook=V.objeto_sem_repeticao)
    if m.get("versao") != entrada.get("versao"):
        raise ErroOta("O manifesto é de outra versão.")
    for a in m.get("arvore") or []:
        if not caminho_seguro(a.get("caminho")) or not re.fullmatch(r"[0-9a-f]{64}", a.get("sha256") or "") \
                or not isinstance(a.get("tamanho"), int) or a["tamanho"] < 0:
            raise ErroOta(f"Item inválido no manifesto: {a.get('caminho')!r}")
    return m


def tem_nvidia(pci="/sys/bus/pci/devices", dpkg="/var/lib/dpkg/info"):
    """Placa de vídeo NVIDIA presente, ou driver dela instalado (placa externa desligada). Na dúvida, sim."""
    def ler(d, nome):
        with open(os.path.join(pci, d, nome), encoding="ascii") as f:
            return int(f.read().strip(), 16)
    try:
        if any(ler(d, "vendor") == 0x10de and ler(d, "class") >> 16 == 0x03 for d in os.listdir(pci)):
            return True
        return any(re.match(r"nvidia-driver-\d", n) for n in os.listdir(dpkg))
    except (OSError, ValueError):
        return True


def arquivos_da_atualizacao(manifesto, nvidia=None):
    nvidia = tem_nvidia() if nvidia is None else nvidia
    return [a for a in manifesto["arvore"] if a["caminho"].startswith(PASTAS_DA_ATUALIZACAO)
            and (nvidia or not a["caminho"].startswith(PASTA_NVIDIA))]


def _soma(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(bloco)
    return h


def _sha256_arquivo(caminho):
    return _soma(caminho).hexdigest()


def _baixar_arquivo(fontes, rel, destino, tamanho, sha, progresso, feito_antes, total):
    """Baixa com retomada (.parte) e confere o SHA-256 enquanto grava: não relê o arquivo no fim.
    O que já estava no disco é lido uma vez, para entrar na soma. progresso(bytes_feitos_no_total).
    Falhou em um servidor: a tentativa seguinte é no outro, e ele segue sendo usado para os próximos arquivos."""
    destino = Path(destino)
    parte = destino.with_name(destino.name + ".parte")
    marca = destino.with_name(destino.name + ".conferido")
    # A marca é informativa. Nunca confiar nela para reaproveitar bytes.
    if any(p.is_symlink() for p in (destino, parte, marca)):
        raise ErroOta(f"Link inesperado no cache: {destino.name}")
    if destino.is_file() and destino.stat().st_size == tamanho and _sha256_arquivo(destino) == sha:
        return
    destino.parent.mkdir(parents=True, exist_ok=True)
    repetiu_hash = False
    ruins = set()                   # servidores que mandaram conteúdo errado
    for tentativa in range(5):
        inicio = parte.stat().st_size if parte.exists() else 0
        if inicio > tamanho:
            parte.unlink()
            inicio = 0
        try:
            soma = _soma(parte) if inicio else hashlib.sha256()
            if inicio < tamanho:
                with _abrir(f"{fontes.atual}/{rel}", inicio) as r:
                    if inicio and r.status != 206:      # servidor ignorou o Range: começa de novo
                        inicio = 0
                        soma = hashlib.sha256()
                    with open(parte, "ab" if inicio else "wb") as f:
                        feito = inicio
                        ultimo = 0.0
                        for bloco in iter(lambda: r.read(1024 * 1024), b""):
                            f.write(bloco)
                            soma.update(bloco)
                            feito += len(bloco)
                            if feito > tamanho:
                                raise ErroOta(f"{destino.name}: maior que o esperado.")
                            if time.monotonic() - ultimo > 0.5:
                                progresso(feito_antes + feito)
                                ultimo = time.monotonic()
            if tamanho == 0 and not parte.exists():     # arquivo vazio: nada a baixar
                parte.write_bytes(b"")
            if parte.stat().st_size != tamanho:
                raise ErroOta(f"{destino.name}: download incompleto.")
            if soma.hexdigest() != sha:
                parte.unlink()
                # Uma retomada pode ter herdado bytes ruins. Recomeçar só uma vez.
                if not repetiu_hash and tentativa < 4:
                    repetiu_hash = True
                    continue
                raise ErroOta(f"{destino.name}: o arquivo baixado não confere (SHA-256).")
            os.replace(parte, destino)
            marca.write_text(sha + "\n")
            return
        except (OSError, ErroOta) as e:
            if "não confere" in str(e) or "maior que" in str(e):
                ruins.add(fontes.atual)
                parte.unlink(missing_ok=True)
            if tentativa == 4 or ruins >= set(fontes.bases) or getattr(e, "errno", None) == errno.ENOSPC:
                raise ErroOta(str(e)) from e
            fontes.trocar()
            time.sleep(1 if len(fontes.bases) > 1 else 2 * (tentativa + 1))


def baixar_versao(entrada, destino, trabalho, progresso=lambda feito, total, texto: None, url_base=None):
    """Baixa e confere a versão do canal. Devolve ("midia", pasta) ou ("iso", arquivo)."""
    fontes = _fontes(url_base)
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    if "iso" in entrada:
        iso = entrada["iso"]
        if not caminho_seguro(iso.get("url") or "") or not re.fullmatch(r"[0-9a-f]{64}", iso.get("sha256") or ""):
            raise ErroOta("Dados da ISO inválidos na lista.")
        total = int(iso["tamanho"])
        _espaco(destino, total)
        arq = destino / Path(iso["url"]).name
        _baixar_arquivo(fontes, iso["url"], arq, total, iso["sha256"],
                        lambda f: progresso(f, total, "Baixando a ISO"), 0, total)
        progresso(total, total, "ISO conferida")
        return "iso", str(arq)
    m = baixar_manifesto(entrada, trabalho, fontes)
    arqs = arquivos_da_atualizacao(m)
    if not any(a["caminho"] == "casper/filesystem.squashfs" for a in arqs):
        raise ErroOta("A versão do servidor não tem o sistema (casper/filesystem.squashfs).")
    total = sum(a["tamanho"] for a in arqs)
    arvore = destino / "arvore"
    nomes = {a["caminho"] for a in arqs}
    if len(nomes) != len(arqs) or any(n.endswith((".parte", ".conferido")) for n in nomes):
        raise ErroOta("Caminhos repetidos ou reservados no manifesto.")
    # inclui o driver NVIDIA que uma versão anterior do Gurim Update possa ter começado a baixar
    permitidos = {a["caminho"] + suf for a in arquivos_da_atualizacao(m, nvidia=True) for suf in ("", ".parte", ".conferido")}
    if arvore.is_symlink():
        raise ErroOta("A árvore OTA não pode ser um link.")
    for item in arvore.rglob("*"):
        rel = item.relative_to(arvore).as_posix()
        if item.is_symlink() or not (item.is_dir() or (item.is_file() and rel in permitidos)):
            raise ErroOta(f"Arquivo fora do manifesto no cache: {rel}")
    _espaco(arvore, total)
    raiz_v = f"{os.path.dirname(entrada['manifesto'])}/arvore"
    feito = 0
    for a in arqs:
        nome = os.path.basename(a["caminho"])
        # O manifesto contém nomes literais, inclusive o % de versões Debian.
        caminho_url = quote(a["caminho"], safe="/+")
        _baixar_arquivo(fontes, f"{raiz_v}/{caminho_url}", arvore / a["caminho"], a["tamanho"], a["sha256"],
                        lambda f, n=nome: progresso(f, total, f"Baixando {n}"), feito, total)
        feito += a["tamanho"]
        progresso(feito, total, f"Conferido {nome}")
    return "midia", str(arvore)


def _espaco(pasta, precisa):
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    livre = shutil.disk_usage(pasta).free
    if livre < precisa * 1.05 + 512 * 1024 * 1024:
        raise ErroOta(f"Falta espaço: precisa de {precisa / 1024 ** 3:.1f} GB livres e há "
                      f"{livre / 1024 ** 3:.1f} GB.")
