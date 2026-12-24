"""Acompanha programas demorados sem prender o Gurim Update.

linhas(p)            lê a saída de um programa até ele terminar. Um serviço que o programa deixou ligado pode herdar
                     a saída e nunca fechá-la: quem manda é o fim do programa, não o fim da saída.
atualizar_flatpaks() atualiza os apps Flatpak um a um, com andamento, e desiste de um que parou de responder.
"""
import fcntl
import os
import pty
import re
import select
import signal
import struct
import subprocess
import termios
import time

SOBRA = 2.0          # segundos lendo o que ainda resta depois que o programa terminou
PARADO = 600         # segundos sem nenhuma notícia do Flatpak: a internet ou o servidor dele travou
LIMPA = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-_78]")
COR = re.compile(r"\x1b\[[0-9;:]*m")          # cor e negrito ficam no meio da frase: somem sem quebrar a linha
PORCENTO = re.compile(r"(\d{1,3})\s?%")


def pedacos(fd, vivo, parado=None):
    """Blocos de bytes de fd até o programa acabar. Com parado, TimeoutError se passar esse tempo sem nada."""
    ultimo, fim = time.monotonic(), None
    while True:
        pronto = select.select([fd], [], [], 0.25)[0]
        agora = time.monotonic()
        if pronto:
            try:
                bloco = os.read(fd, 65536)
            except OSError:          # terminal fechado do outro lado
                bloco = b""
            if not bloco:
                return
            ultimo = agora
            yield bloco
        if fim is None and not vivo():
            fim = agora + SOBRA
        if fim is not None and (agora >= fim or not pronto):
            return
        if fim is None and parado and agora - ultimo > parado:
            raise TimeoutError


def linhas(p):
    """As linhas da saída de um Popen (stdout em bytes), sem esperar por quem herdou a saída."""
    resto = b""
    for bloco in pedacos(p.stdout.fileno(), lambda: p.poll() is None):
        *prontas, resto = (resto + bloco).split(b"\n")
        for l in prontas:
            yield l.decode("utf-8", "replace") + "\n"
    if resto:
        yield resto.decode("utf-8", "replace")


def _encerrar(p):
    for sinal, espera in ((signal.SIGINT, 10), (signal.SIGTERM, 5), (signal.SIGKILL, 5)):
        if p.poll() is not None:
            return
        try:
            os.killpg(p.pid, sinal)
        except ProcessLookupError:
            pass
        try:
            p.wait(espera)
        except subprocess.TimeoutExpired:
            pass


def rodar_flatpak(args, andamento, parado=PARADO):
    """Roda o flatpak num terminal próprio (só assim ele mostra a porcentagem). Devolve (código, texto)."""
    mestre, escravo = pty.openpty()
    fcntl.ioctl(escravo, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 160, 0, 0))
    try:
        p = subprocess.Popen(["flatpak", *args], stdin=subprocess.DEVNULL, stdout=escravo, stderr=escravo,
                             start_new_session=True, env={**os.environ, "TERM": "xterm"})
    finally:
        os.close(escravo)
    texto, ultima = [], ""
    try:
        for bloco in pedacos(mestre, lambda: p.poll() is None, parado):
            limpo = LIMPA.sub("\n", COR.sub("", bloco.decode("utf-8", "replace"))).replace("\r", "\n")
            for l in limpo.split("\n"):
                l = l.strip()
                if not l or l == ultima:
                    continue
                ultima = l
                m = PORCENTO.findall(l)
                if m:
                    andamento(min(100, int(m[-1])) / 100)
                else:
                    texto.append(l)
        codigo = p.wait(30)
    except (TimeoutError, subprocess.TimeoutExpired):
        _encerrar(p)
        return 124, "\n".join(texto)
    finally:
        os.close(mestre)
    return codigo, "\n".join(texto)


def atualizar_flatpaks(apps, falar, progresso, registrar=lambda t: None, parado=PARADO):
    """apps: [(id, nome)]. falar(texto) e progresso(0..1) vão para a janela. Um app com problema não impede os
    outros. Devolve a lista de erros, em português."""
    erros = []
    for i, (ident, nome) in enumerate(apps):
        falar(f"Flatpak {i + 1} de {len(apps)}: {nome}")
        progresso(i / len(apps))
        visto = [0.0]

        def andamento(f, i=i, nome=nome, visto=visto):
            # cada parte do app recomeça do zero: a barra só anda para a frente
            falar(f"Flatpak {i + 1} de {len(apps)}: {nome} ({int(f * 100)}%)")
            if f > visto[0]:
                visto[0] = f
                progresso((i + f * 0.95) / len(apps))
        try:
            codigo, texto = rodar_flatpak(["update", "-y", ident], andamento, parado)
        except OSError as e:
            return erros + [f"não deu para abrir o Flatpak: {e}"]
        registrar(texto + "\n")
        if codigo == 124:
            erros.append(f"{nome} parou de responder e foi deixado para depois. Confira a internet e tente de novo")
        elif codigo:
            fim = [l for l in texto.splitlines() if re.match(r"(?i)(error|erro)\b", l)] or texto.splitlines()[-1:]
            # o primeiro erro diz a causa; o último costuma ser só "Houve um ou mais erros"
            erros.append(f"{nome}: " + (re.sub(r"(?i)^(error|erro):\s*", "", fim[0]) if fim else "não foi atualizado"))
    progresso(1.0)
    return erros
