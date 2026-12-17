"""Gurim OS: drivers, firmware e kernels, lidos para a aba "Drivers" do Gurim Update (no lugar do
mintdrivers). Só leitura aqui; quem instala/remove é o ajudante root /usr/libexec/gurim-update-drivers
(pelo pkexec), que monta o plano de novo, simula e só então aplica.

Fontes: `ubuntu-drivers devices` (o que serve para cada dispositivo), dpkg-query (o que está
instalado), apt-cache (versões e kernels disponíveis), /proc (driver carregado e processador).
"""
import json
import os
import re
import subprocess

HISTORICO = "/var/lib/gurim/drivers-historico.json"
ENV_C = {**os.environ, "LC_ALL": "C"}
RE_NVIDIA = re.compile(r"^nvidia-driver-(\d+)(-server)?(-open)?$")
RE_KERNEL = re.compile(r"^(\d+\.\d+\.\d+-\d+)-generic$")
MICROCODE = {"GenuineIntel": "intel-microcode", "AuthenticAMD": "amd64-microcode"}


def _rodar(args, timeout=60):
    try:
        r = subprocess.run(args, capture_output=True, text=True, env=ENV_C, timeout=timeout,
                           stdin=subprocess.DEVNULL)
        return r.stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


# ------------------------------------------------------------------ NVIDIA
def ramo(pacote):
    """nvidia-driver-595-server-open → {'numero': 595, 'server': True, 'aberto': True, 'nome': ...}."""
    m = RE_NVIDIA.match(pacote)
    if not m:
        return None
    numero, server, aberto = int(m.group(1)), bool(m.group(2)), bool(m.group(3))
    nome = f"NVIDIA {numero} " + ("aberto" if aberto else "proprietário") + (" (servidor)" if server else "")
    return {"numero": numero, "server": server, "aberto": aberto, "nome": nome}


def ler_devices(texto):
    """Saída do `ubuntu-drivers devices` → [{'caminho', 'fabricante', 'modelo', 'drivers': [{'pacote',
    'livre', 'recomendado', 'embutido'}]}]."""
    devs, atual = [], None
    for linha in texto.splitlines():
        m = re.match(r"^== (\S+) ==", linha)
        if m:
            atual = {"caminho": m.group(1), "fabricante": "", "modelo": "", "drivers": []}
            devs.append(atual)
            continue
        if atual is None or ":" not in linha:
            continue
        chave, _, valor = linha.partition(":")
        chave, valor = chave.strip(), valor.strip()
        if chave == "vendor":
            atual["fabricante"] = valor
        elif chave == "model":
            atual["modelo"] = valor
        elif chave == "driver":
            partes = valor.split()
            atual["drivers"].append({"pacote": partes[0], "livre": "free" in partes[1:] and "non-free" not in partes,
                                     "recomendado": "recommended" in partes, "embutido": "builtin" in partes})
    return devs


def dispositivos():
    return ler_devices(_rodar(["ubuntu-drivers", "devices"], 120))


def instalados(*padroes):
    """{pacote[:arq]: versão} dos pacotes instalados que casam com os padrões do dpkg-query."""
    saida = _rodar(["dpkg-query", "-W", "-f", "${Package}:${Architecture} ${db:Status-Status} ${Version}\n",
                    *padroes])
    res = {}
    for linha in saida.splitlines():
        p = linha.split()
        if len(p) == 3 and p[1] == "installed":
            nome, arq = p[0].rsplit(":", 1)
            res[nome if arq in ("amd64", "all") else p[0]] = p[2]
    return res


def nvidia_instalado():
    """Pacote nvidia-driver-* instalado (ou '')."""
    for nome in sorted(instalados("nvidia-driver-*")):
        if RE_NVIDIA.match(nome):
            return nome
    return ""


def nvidia_carregado():
    """Versão do módulo NVIDIA carregado agora ('' se não tiver), e se é o aberto."""
    try:
        with open("/proc/driver/nvidia/version", encoding="utf-8") as f:
            linha = f.readline()
    except OSError:
        return "", False
    m = re.search(r"\s(\d+\.\d+(?:\.\d+)?)\s", linha)
    return (m.group(1) if m else "?"), "Open Kernel Module" in linha


def versoes(pacotes):
    """{pacote: (instalada, candidata)} pelo apt-cache policy (uma chamada só)."""
    if not pacotes:
        return {}
    res, atual = {}, None
    for linha in _rodar(["apt-cache", "policy", *pacotes]).splitlines():
        if linha and not linha[0].isspace() and linha.endswith(":"):
            atual = linha[:-1]
            res[atual] = ["", ""]
        elif atual and linha.strip().startswith(("Installed:", "Candidate:")):
            v = linha.split(":", 1)[1].strip()
            res[atual][0 if "Installed:" in linha else 1] = "" if v == "(none)" else v
    return {k: tuple(v) for k, v in res.items()}


def historico(caminho=HISTORICO):
    try:
        with open(caminho, encoding="utf-8") as f:
            h = json.load(f)
        return h if isinstance(h, list) else []
    except (OSError, ValueError):
        return []


def anterior(caminho=HISTORICO):
    """Driver NVIDIA de antes da última troca (para "Voltar para o anterior"), ou ''."""
    atual = nvidia_instalado()
    for e in reversed(historico(caminho)):
        if e.get("para") == (atual or "nenhum") and e.get("de") and e["de"] != (atual or "nenhum"):
            return e["de"]
    return ""


# ------------------------------------------------------------------ processador e firmware
def cpu():
    fab, modelo = "", ""
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            for linha in f:
                if linha.startswith("vendor_id") and not fab:
                    fab = linha.split(":", 1)[1].strip()
                elif linha.startswith("model name") and not modelo:
                    modelo = linha.split(":", 1)[1].strip()
                if fab and modelo:
                    break
    except OSError:
        pass
    return {"fabricante": fab, "modelo": modelo, "microcode": MICROCODE.get(fab, "")}


def microcode_carregado():
    """Revisão do microcode em uso (do /proc/cpuinfo), ex.: 0x12f."""
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            m = re.search(r"^microcode\s*:\s*(\S+)", f.read(), re.M)
        return m.group(1) if m else ""
    except OSError:
        return ""


def secure_boot():
    """'ligado', 'desligado' ou '' (sem mokutil / sem UEFI)."""
    s = _rodar(["mokutil", "--sb-state"], 10).lower()
    return "ligado" if "enabled" in s else "desligado" if "disabled" in s else ""


def fwupd_atualizacoes():
    """[(dispositivo, versão atual, versão nova)] pelo fwupdmgr (sem root). None se não tiver fwupd."""
    if not os.path.exists("/usr/bin/fwupdmgr"):
        return None
    try:
        dados = json.loads(_rodar(["fwupdmgr", "get-updates", "--json", "--no-unreported-check",
                                   "--no-metadata-check"], 60) or "{}")
    except ValueError:
        return []
    res = []
    for d in dados.get("Devices", []):
        rels = d.get("Releases") or []
        if rels:
            res.append((d.get("Name", "?"), d.get("Version", ""), rels[0].get("Version", "")))
    return res


# ------------------------------------------------------------------ kernels
def kernel_rodando():
    return os.uname().release


def kernels_instalados():
    """['7.0.0-48-generic', ...] (do mais novo para o mais velho)."""
    vs = [n[len("linux-image-"):] for n in instalados("linux-image-[0-9]*")]
    return sorted((v for v in vs if RE_KERNEL.match(v)), key=_chave_kernel, reverse=True)


def kernels_disponiveis():
    vs = [n[len("linux-image-"):] for n in _rodar(["apt-cache", "pkgnames", "linux-image-"]).split()]
    return sorted({v for v in vs if RE_KERNEL.match(v)}, key=_chave_kernel, reverse=True)


def _chave_kernel(v):
    return tuple(int(x) for x in re.findall(r"\d+", v))


def protegidos(instalados_, rodando):
    """O kernel em uso e o mais novo dos outros (o "anterior" de reserva) não podem ser removidos."""
    outros = [v for v in instalados_ if v != rodando]
    return {rodando} | set(outros[:1])


def resumo_kernels():
    inst = kernels_instalados()
    rod = kernel_rodando()
    disp = kernels_disponiveis()
    return {"instalados": inst, "rodando": rod, "protegidos": protegidos(inst, rod),
            "disponiveis": [v for v in disp if v not in inst][:6],
            "mais_novo": disp[0] if disp else ""}
