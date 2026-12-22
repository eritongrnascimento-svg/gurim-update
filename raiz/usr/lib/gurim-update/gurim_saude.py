#!/usr/bin/python3
"""Gurim Update: o computador está em condições de atualizar?

Olha os discos (somente leitura, com erros, cheios, sem permissão de gravação, desconectados) antes de mudar
qualquer coisa, e explica em português simples o que fazer. Não conserta nada sem a pessoa pedir.

  gurim_saude.py                      sem root: mostra o que achou, em JSON
  gurim_saude.py antes                root: também testa gravar nas pastas do sistema; saída 5 = não dá para atualizar
  gurim_saude.py liberar PONTO        root: volta a permitir gravação em PONTO (só pastas do sistema)

Cada achado: {"id", "nivel": "atencao" | "impede", "titulo", "texto", "ponto", "acao": "" | "liberar" | "banco"}.
Na saída de `antes` cada um vai numa linha "gurim-disco: {json}", que o app transforma em explicação com botão.

Regra do conserto: um disco que o Linux travou POR ERRO nunca é destravado à força (gravar nele pode perder dados).
Só é liberado o que está travado sem nenhum erro registrado; a partição de inicialização (FAT) é conferida antes.
"""
import errno
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

# pastas em que uma atualização grava
DO_SISTEMA = ("/", "/usr", "/etc", "/var", "/var/lib/dpkg", "/var/lib/apt", "/var/cache/apt", "/var/log",
              "/boot", "/boot/efi")
NOMES = {"/": "o disco do sistema", "/boot": "a partição de inicialização (/boot)",
         "/boot/efi": "a partição de inicialização (/boot/efi)"}
FISICOS = {"ext2", "ext3", "ext4", "btrfs", "xfs", "vfat", "exfat", "ntfs", "ntfs3", "fuseblk", "f2fs"}
MB = 2 ** 20


def _ler(caminho):
    try:
        with open(caminho, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _sem_escape(t):
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), t)


def montagens(texto):
    """[{ponto, origem, fs, ro, travado}] do /proc/self/mountinfo; a última montagem de cada ponto é a que vale.
    travado: o sistema de arquivos inteiro está somente leitura (e não só esta montagem dele)."""
    achadas = {}
    for linha in texto.splitlines():
        antes, separador, depois = linha.partition(" - ")
        a, d = antes.split(), depois.split()
        if not separador or len(a) < 6 or len(d) < 2:
            continue
        superior = d[2].split(",") if len(d) > 2 else []
        travado = "ro" in superior
        ponto = _sem_escape(a[4])
        achadas.pop(ponto, None)
        achadas[ponto] = {"ponto": ponto, "origem": _sem_escape(d[1]), "fs": d[0], "travado": travado,
                          "ro": travado or "ro" in a[5].split(",")}
    return list(achadas.values())


def montagem_de(caminho, lista):
    """A montagem onde o caminho fica."""
    cabem = [m for m in lista if m["ponto"] == "/" or caminho == m["ponto"] or caminho.startswith(m["ponto"] + "/")]
    return max(cabem, key=lambda m: len(m["ponto"]), default=None)


def fstab(texto):
    """[(origem, ponto, opções)] do /etc/fstab."""
    saida = []
    for linha in texto.splitlines():
        p = linha.split()
        if len(p) >= 4 and not p[0].startswith("#"):
            saida.append((p[0], _sem_escape(p[1]), p[3].split(",")))
    return saida


def erros_do_disco(m, sys_="/sys"):
    """Quantos erros o Linux já registrou neste sistema de arquivos (0 se nenhum ou se não dá para saber)."""
    nome = os.path.basename(os.path.realpath(m["origem"]))
    if m["fs"] == "ext4":
        t = _ler(f"{sys_}/fs/ext4/{nome}/errors_count").strip()
        return int(t) if t.isdigit() else 0
    if m["fs"] == "btrfs":
        for pasta in glob.glob(f"{sys_}/fs/btrfs/*/devices/{nome}"):
            raiz = os.path.dirname(os.path.dirname(pasta))
            return sum(int(n) for arq in glob.glob(raiz + "/devinfo/*/error_stats")
                       for n in re.findall(r"_errs\s+(\d+)", _ler(arq)))
    return 0


def _espaco(ponto):
    try:
        s = os.statvfs(ponto)
    except OSError:
        return None
    return {"livre": s.f_bavail * s.f_frsize, "arquivos": s.f_favail if s.f_files else None}


def _presente(origem):
    """O disco de uma linha do fstab está conectado?"""
    chave, _s, valor = origem.partition("=")
    pasta = {"UUID": "by-uuid", "LABEL": "by-label", "PARTUUID": "by-partuuid", "PARTLABEL": "by-partlabel"}.get(chave)
    if pasta:
        return os.path.exists(f"/dev/disk/{pasta}/" + valor.strip('"'))
    return not origem.startswith("/dev/") or os.path.exists(origem)


def achado(ident, nivel, titulo, texto, ponto="", acao=""):
    return {"id": ident, "nivel": nivel, "titulo": titulo, "texto": texto, "ponto": ponto, "acao": acao}


def _travado(m, linhas, erros):
    ponto, nome = m["ponto"], NOMES.get(m["ponto"], "a pasta " + m["ponto"])
    opcoes = next((o for _d, p, o in linhas if p == ponto), [])
    if erros:
        como = ("Salve seus arquivos em outro disco e reinicie: ao ligar, o Linux confere e conserta este disco sozinho. "
                if m["fs"].startswith("ext") else
                "Salve seus arquivos em outro disco antes de qualquer outra coisa e reinicie. ")
        return achado("disco-erro", "impede", "O disco travou para proteger seus arquivos",
                      f"O Linux encontrou {erros} erro(s) em {nome} ({m['origem']}) e parou de gravar nele. {como}"
                      "Se voltar a acontecer, o disco ou o cabo pode estar com defeito. O Gurim Update não força a "
                      "gravação, porque isso poderia perder dados.", ponto)
    if m["fs"] == "vfat":
        return achado("disco-leitura", "impede", "A partição de inicialização está travada",
                      f"Ela está em modo somente leitura ({m['origem']}), o que costuma acontecer depois de desligar o "
                      "computador no botão ou cair a energia. O Gurim Update pode conferir e liberar. Seus arquivos não "
                      "ficam nela.", ponto, "liberar")
    porque = ("O arquivo /etc/fstab manda abrir este disco sem gravação. Liberar vale até reiniciar."
              if "ro" in opcoes else
              "Nenhum erro de disco foi registrado. Pode ter sido um desligamento forçado ou um comando.")
    return achado("disco-leitura", "impede", "O sistema está em modo somente leitura",
                  f"Não dá para gravar em {nome} ({m['origem']}), então nada pode ser atualizado. {porque} "
                  "Você pode liberar a gravação agora. Se o problema voltar, reinicie o computador.", ponto, "liberar")


def _secundario(m):
    if m["fs"] in ("ntfs", "ntfs3", "fuseblk"):
        como = ("Se ele é usado no Windows, desligue a “Inicialização rápida” do Windows e desligue o computador por "
                "completo por lá; depois ele volta a aceitar gravação.")
    else:
        como = "Se não foi você que abriu assim, copie o que é importante e confira o disco."
    return achado("disco-secundario", "atencao", "Um disco seu está em modo somente leitura",
                  f"O disco em {m['ponto']} ({m['origem']}) só pode ser lido. Isso não atrapalha a atualização, e nada "
                  f"nele será mudado. {como}", m["ponto"])


def analisar(mountinfo, texto_fstab, erros=erros_do_disco, espaco=_espaco, presente=_presente):
    """Lista de achados, o que impede primeiro. Não muda nada."""
    lista, linhas, saida = montagens(mountinfo), fstab(texto_fstab), []
    do_sistema = {}
    for pasta in DO_SISTEMA:
        m = montagem_de(pasta, lista)
        if m:
            do_sistema[m["ponto"]] = m
    if not do_sistema:
        return []
    origens = {m["origem"] for m in do_sistema.values()}
    for ponto, m in do_sistema.items():
        quantos = erros(m)
        nome = NOMES.get(ponto, "a pasta " + ponto)
        if m["ro"]:
            saida.append(_travado(m, linhas, quantos))
            continue   # travado: espaço e avisos não importam agora
        if quantos:
            saida.append(achado("disco-avisos", "atencao", "O disco já registrou erros",
                                f"O Linux registrou {quantos} erro(s) em {nome} ({m['origem']}). Dá para atualizar, mas "
                                "copie seus arquivos importantes para outro disco antes.", ponto))
        e = espaco(ponto)
        if not e:
            continue
        minimo, folga = {"/boot": (60 * MB, 200 * MB), "/boot/efi": (2 * MB, 8 * MB)}.get(ponto, (500 * MB, 2048 * MB))
        if e["livre"] < folga:
            grave = e["livre"] < minimo
            dica = ("Remova kernels antigos na aba Kernels." if ponto == "/boot" else
                    "Apague arquivos que não usa nessa partição." if ponto == "/boot/efi" else
                    "Use a aba Limpeza, esvazie a lixeira ou apague snapshots antigos.")
            saida.append(achado("espaco", "impede" if grave else "atencao",
                                "Falta espaço no disco" if grave else "Pouco espaço no disco",
                                f"Sobram {e['livre'] / MB:.0f} MB em {nome}. {dica}", ponto))
        if e["arquivos"] is not None and e["arquivos"] < 5000 and m["fs"].startswith("ext"):
            saida.append(achado("arquivos", "impede", "O disco chegou ao limite de arquivos",
                                f"Ainda pode haver espaço em {nome}, mas ele não aceita mais arquivos novos. Use a aba "
                                "Limpeza ou apague pastas com muitos arquivos pequenos.", ponto))
    for m in lista:
        if m["ro"] and m["fs"] in FISICOS and m["ponto"] not in do_sistema and m["origem"] not in origens and \
                m["origem"].startswith("/dev/") and not m["origem"].startswith("/dev/loop"):
            saida.append(_secundario(m))
    montados = {m["ponto"] for m in lista}
    for origem, ponto, opcoes in linhas:
        if ponto.startswith("/") and ponto not in montados and not {"noauto", "nofail"} & set(opcoes) and \
                not any("automount" in o for o in opcoes) and not presente(origem):
            saida.append(achado("disco-ausente", "atencao", "Um disco configurado não está conectado",
                                f"O sistema espera um disco em {ponto} ({origem}) e não o encontrou. Conecte-o antes de "
                                "reiniciar: sem ele o computador pode parar na tela preta ao ligar.", ponto))
    return sorted(saida, key=lambda a: a["nivel"] != "impede")


def registro_dos_programas(admin="/var/lib/dpkg"):
    """O dpkg lê a lista de programas instalados? Vazia ou ilegível (queda de energia), o APT acha que não há nada
    instalado, responde "0 a atualizar" e sai com sucesso: atualizar assim estragaria a última cópia boa."""
    if not os.path.isdir(admin) or not os.path.exists("/usr/bin/dpkg-query"):
        return []
    codigo, estado = _roda("/usr/bin/dpkg-query", f"--admindir={admin}", "-W", "-f=${db:Status-Status}", "dpkg")
    if codigo == 0 and estado == "installed" and _roda("/usr/bin/dpkg-query", f"--admindir={admin}", "-W")[0] == 0:
        return []
    return [achado("dpkg-banco", "impede", "O registro dos programas instalados está danificado",
                   "Costuma acontecer depois de uma queda de energia. Seus programas e arquivos continuam no lugar. O "
                   "sistema guarda cópias diárias desse registro: o Gurim confere e usa a mais nova que estiver boa. O "
                   "arquivo atual fica guardado ao lado.", "", "banco")]


def verificar():
    return analisar(_ler("/proc/self/mountinfo"), _ler("/etc/fstab")) + registro_dos_programas()


def testar_gravacao(pastas=DO_SISTEMA):
    """root: grava e apaga um arquivo pequeno em cada pasta. Pega o que as opções de montagem não mostram."""
    saida = []
    for pasta in pastas:
        if not os.path.isdir(pasta):
            continue
        try:
            fd, nome = tempfile.mkstemp(prefix=".gurim-teste-", dir=pasta)
            try:
                os.write(fd, b"gurim" * 800)
                os.fsync(fd)
            finally:
                os.close(fd)
                os.unlink(nome)
        except OSError as e:
            if e.errno == errno.EROFS:
                a = achado("disco-leitura", "impede", "O sistema está em modo somente leitura",
                           f"Não dá para gravar em {pasta}. Reinicie o computador e tente de novo.", pasta)
            elif e.errno in (errno.ENOSPC, errno.EDQUOT):
                a = achado("espaco", "impede", "Falta espaço no disco",
                           f"O disco recusou gravar em {pasta} por falta de espaço. Use a aba Limpeza, esvazie a "
                           "lixeira ou apague snapshots antigos.", pasta)
            elif e.errno == errno.EIO:
                a = achado("disco-erro", "impede", "O disco não conseguiu gravar",
                           f"Houve um erro de leitura ou gravação em {pasta}. Copie seus arquivos importantes para outro "
                           "disco: este pode estar com defeito.", pasta)
            elif e.errno in (errno.EACCES, errno.EPERM):
                a = achado("permissao", "impede", "Uma pasta do sistema está protegida",
                           f"Nem o administrador consegue gravar em {pasta}. Algum programa ou comando (chattr +i) "
                           f"bloqueou essa pasta. Para ver: lsattr -d {pasta}", pasta)
            else:
                a = achado("disco-erro", "impede", "Não foi possível gravar no sistema",
                           f"{pasta}: {e.strerror}. Reinicie o computador e tente de novo.", pasta)
            saida.append(a)
    return saida


def _roda(*cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                       env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"})
    return r.returncode, (r.stdout + r.stderr).strip()


def liberar(ponto):
    """root: volta a permitir gravação. Devolve (ok, mensagem)."""
    lista = montagens(_ler("/proc/self/mountinfo"))
    m = next((x for x in lista if x["ponto"] == ponto), None)
    if ponto not in {montagem_de(p, lista)["ponto"] for p in DO_SISTEMA if montagem_de(p, lista)} or not m:
        return False, "esse disco não é do sistema; o Gurim Update não mexe nele"
    if not m["ro"]:
        return True, "a gravação já estava liberada"
    if erros_do_disco(m):
        return False, "o disco tem erros registrados e não foi destravado. Salve seus arquivos e reinicie o computador"
    if m["fs"] == "vfat":
        codigo, texto = _roda("umount", ponto)
        if codigo:
            return False, f"a partição está em uso ({texto}). Reinicie o computador e tente de novo"
        conferida, texto = _roda("fsck.vfat", "-a", m["origem"])   # 0 = certo, 1 = consertado
        print(texto)
        montada, texto = _roda("mount", ponto)
        if montada:
            return False, f"não consegui abrir {ponto} de novo ({texto}). Não reinicie antes de pedir ajuda"
        if conferida > 1:
            return False, "a conferência da partição de inicialização não conseguiu consertar os erros"
    else:
        codigo, texto = _roda("mount", "-o", "remount,rw", ponto)
        if codigo:
            return False, f"o Linux recusou liberar a gravação ({texto}). Salve seus arquivos e reinicie o computador"
    ruins = testar_gravacao((ponto,))
    if ruins:
        return False, ruins[0]["texto"]
    return True, "gravação liberada"


def main(args):
    if not args:
        print(json.dumps(verificar(), ensure_ascii=False, indent=1))
        return 0
    if os.geteuid() != 0:
        print("precisa de root", file=sys.stderr)
        return 2
    if args == ["antes"]:
        achados = verificar()
        if not any(a["nivel"] == "impede" for a in achados):
            achados += testar_gravacao()
        for a in achados:
            print("gurim-disco: " + json.dumps(a, ensure_ascii=False), flush=True)
        return 5 if any(a["nivel"] == "impede" for a in achados) else 0
    if len(args) == 2 and args[0] == "liberar":
        ok, texto = liberar(args[1])
        print(("gurim-reparo: " if ok else "gurim-erro: ") + texto, flush=True)
        return 0 if ok else 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
