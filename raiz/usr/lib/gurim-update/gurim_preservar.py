#!/usr/bin/python3 -I
"""Gurim Update — numa troca de versão, traz do sistema antigo tudo que a pessoa criou ou mudou.

Regra: atualizar nunca perde configuração. Em vez de uma lista fixa do que trazer, cada arquivo de /etc é
comparado com o original da versão antiga (lista de SHA-256 da imagem e MD5 do dpkg):
  intacto             fica o da versão nova
  criado pela pessoa  vem
  mudado pela pessoa  vem, e o da versão nova fica em /var/lib/gurim/configuracoes-novas
  não dá para trazer  (boot, PAM...) fica guardado em /var/lib/gurim/configuracoes-antigas
Também vêm as pastas de /var e da raiz do disco que o sistema novo não tem (bancos de dados, sites, cron).

  gurim_preservar.py base RAIZ SAIDA.gz                         lista dos originais de uma imagem
  gurim_preservar.py trazer VELHO NOVO [opções]                 usado na troca de versão
  gurim_preservar.py trazer VELHO NOVO --resgatar [--simular]   depois da troca, no sistema já em uso
opções: --base-velha ARQ.gz  --base-nova ARQ.gz  --sem-raiz  --sem-var  --pular CAMINHO (repetível)
        --atravessar   VELHO é um subvolume Btrfs sem outros discos montados: entra nos subvolumes dentro dele
"""
import argparse, fnmatch, gzip, hashlib, os, stat, subprocess, sys

# Cuidados por outra parte do atualizador, ou recriados pelo sistema: nem trazer nem guardar
IGNORAR = """etc/passwd* etc/shadow* etc/group* etc/gshadow* etc/subuid* etc/subgid* etc/.pwd.lock etc/.updated
etc/mtab etc/ld.so.cache etc/alternatives etc/ssl/certs etc/os-release etc/lsb-release etc/issue* etc/debian_version
etc/linuxmint etc/resolv.conf etc/default/grub etc/default/grub.d etc/apparmor.d/cache etc/rc?.d etc/machine-id
etc/apt/apt.conf.d/*gurim* etc/dpkg/dpkg.cfg.d/zz-gurim-troca etc/.resolv.conf.systemd-resolved.bak
etc/X11/default-display-manager etc/initramfs-tools/hooks/gurim-mv
etc/initramfs-tools/scripts/local-bottom/gurim-ext4""".split()
# Trazer sozinho poderia impedir o boot ou o login: a versão da pessoa fica guardada, com aviso
GUARDAR = """etc/pam.d etc/pam.conf etc/nsswitch.conf etc/grub.d etc/initramfs-tools etc/kernel etc/apt
etc/dpkg etc/security/pam* etc/init.d""".split()
VAR_FORA = """var/cache var/tmp var/run var/lock var/crash var/backups var/lib/apt var/lib/dpkg var/lib/systemd
var/lib/initramfs-tools var/lib/casper var/lib/calamares var/lib/live* var/lib/update-notifier var/lib/ubuntu-*
var/lib/gurim* var/lib/PackageKit var/lib/apport var/lib/swcatalog var/lib/app-info var/lib/plocate
var/lib/command-not-found var/lib/dkms var/lib/ucf var/lib/grub var/lib/os-prober var/lib/shim-signed""".split()
VAR_COMPLETAR = """var/spool var/mail var/local var/opt var/games var/www var/lib/samba var/lib/colord var/lib/alsa
var/lib/openvpn var/lib/polkit-1""".split()
RAIZ_FORA = """bin boot dev etc home lib lib32 lib64 libx32 lost+found media mnt opt proc root run sbin srv sys tmp usr
var cdrom rofs swapfile swap.img vmlinuz* initrd.img* .gurim* .snapshots timeshift bin.usr-is-merged
lib.usr-is-merged sbin.usr-is-merged .disk .autorelabel""".split()


def casa(c, padroes):
    """c ou alguma pasta acima dele está na lista"""
    partes = c.split("/")
    acima = ["/".join(partes[:i]) for i in range(1, len(partes) + 1)]
    return any(fnmatch.fnmatchcase(a, p) for a in acima for p in padroes)


def resumo(caminho, algoritmo="sha256"):
    st = os.lstat(caminho)
    if stat.S_ISLNK(st.st_mode):
        return "link:" + os.readlink(caminho)
    if not stat.S_ISREG(st.st_mode):
        return "especial"
    h = hashlib.new(algoritmo)
    with open(caminho, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def arquivos(raiz, pasta, atravessar=False):
    """caminhos relativos de arquivos, links e pastas vazias; não atravessa links nem outros discos"""
    topo = os.path.join(raiz, pasta)
    if not os.path.isdir(topo) or os.path.islink(topo):
        return
    disco = os.lstat(topo).st_dev
    for d, subs, nomes in os.walk(topo, onerror=lambda e: avisar(f"não consegui ler {e.filename}")):
        for s in list(subs):
            p = os.path.join(d, s)
            if os.path.islink(p):
                subs.remove(s); nomes.append(s)
            elif not atravessar and os.lstat(p).st_dev != disco:
                subs.remove(s); avisar(f"outro disco ou subvolume, não copiado: /{os.path.relpath(p, raiz)}")
        if not subs and not nomes and d != topo:
            yield os.path.relpath(d, raiz)
        for n in nomes:
            yield os.path.relpath(os.path.join(d, n), raiz)


def avisar(t):
    print(" !  " + t, flush=True)


def ler_base(arq):
    if not arq or not os.path.exists(arq):
        return None
    with gzip.open(arq, "rt", encoding="utf-8", errors="surrogateescape") as f:
        return dict(reversed(l.rstrip("\n").split("\t", 1)) for l in f if "\t" in l)


def md5_do_dpkg(raiz):
    """{caminho: md5} dos arquivos de configuração que os pacotes entregaram"""
    r, dentro = {}, False
    try:
        with open(os.path.join(raiz, "var/lib/dpkg/status"), encoding="utf-8", errors="replace") as f:
            for l in f:
                if l.startswith("Conffiles:"):
                    dentro = True
                elif dentro and l.startswith(" /"):
                    p = l.split()
                    r.setdefault(p[0][1:], set()).add(p[1])
                else:
                    dentro = False
    except OSError:
        pass
    return r


class Troca:
    def __init__(self, o):
        self.o, self.v, self.n = o, o.velho.rstrip("/") or "/", o.novo.rstrip("/") or "/"
        self.base, self.base_nova = ler_base(o.base_velha), ler_base(o.base_nova)
        self.md5 = md5_do_dpkg(self.v)
        self.vieram, self.trocados, self.guardados, self.dados, self.falhas = [], [], [], [], []
        self.ids = self.mapa_de_ids()

    # ---- contas: a mesma conta pode ter outro número no sistema novo
    def mapa_de_ids(self):
        r = []
        for arq in ("etc/passwd", "etc/group"):
            def ler(raiz):
                try:
                    with open(os.path.join(raiz, arq), encoding="utf-8", errors="replace") as f:
                        return {c[0]: int(c[2]) for c in (l.split(":") for l in f) if len(c) > 2 and c[2].isdigit()}
                except OSError:
                    return {}
            a, b = ler(self.v), ler(self.n)
            r.append({i: b[nome] for nome, i in a.items() if nome in b and b[nome] != i})
        return r

    def donos(self, caminho):
        u, g = self.ids
        if not u and not g:
            return
        def um(p):
            st = os.lstat(p)
            nu, ng = u.get(st.st_uid, -1), g.get(st.st_gid, -1)
            if nu != -1 or ng != -1:
                modo = stat.S_IMODE(st.st_mode)
                os.lchown(p, nu, ng)
                if not stat.S_ISLNK(st.st_mode):
                    os.chmod(p, modo)       # o chown tira setuid/setgid
        um(caminho)
        if os.path.isdir(caminho) and not os.path.islink(caminho):
            for d, subs, nomes in os.walk(caminho):
                for x in subs + nomes:
                    um(os.path.join(d, x))

    # ---- cópia
    def pais(self, raiz, c):
        """cria as pastas acima com o dono e o modo de origem; falso se uma delas é link ou arquivo"""
        atual = raiz
        partes = c.split("/")[:-1]
        for i, p in enumerate(partes):
            atual = os.path.join(atual, p)
            if os.path.islink(atual) or (os.path.lexists(atual) and not os.path.isdir(atual)):
                return False
            if not os.path.lexists(atual):
                os.mkdir(atual, 0o755)
                origem = os.path.join(self.v, *partes[:i + 1])
                if os.path.isdir(origem):
                    st = os.lstat(origem)
                    os.lchown(atual, st.st_uid, st.st_gid)
                    os.chmod(atual, stat.S_IMODE(st.st_mode))
                    self.donos(atual)
        return True

    def copiar(self, de, para):
        r = subprocess.run(["cp", "-a", *([] if self.o.atravessar else ["-x"]), "-T", "--reflink=auto", "--", de, para], capture_output=True, text=True)
        if r.returncode:
            self.falhas.append(de)
            avisar(f"não consegui copiar {de}: {(r.stderr.strip().splitlines() or ['erro'])[-1]}")
            return False
        self.donos(para)
        return True

    def guardar(self, raiz_de, c, pasta):
        """cópia à parte em /var/lib/gurim (só o root lê)"""
        base = os.path.join(self.n, "var/lib/gurim", pasta)
        os.makedirs(base, exist_ok=True)
        os.chmod(base, 0o700)
        destino = os.path.join(base, c)
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        if os.path.lexists(destino):
            return True
        return self.copiar(os.path.join(raiz_de, c), destino)

    # ---- /etc
    def intacto(self, c, h):
        """o arquivo antigo é o que o Gurim ou um pacote entregou (ninguém mexeu)"""
        if self.base and self.base.get(c) == h:
            return True
        if c in self.md5 and not h.startswith(("link:", "especial")):
            return resumo(os.path.join(self.v, c), "md5") in self.md5[c]
        return False

    def etc(self):
        for c in sorted(set(arquivos(self.v, "etc", self.o.atravessar))):
            if casa(c, IGNORAR) or casa(c, self.o.pular):
                continue
            de, para = os.path.join(self.v, c), os.path.join(self.n, c)
            try:
                if os.path.isdir(de) and not os.path.islink(de):      # pasta vazia
                    if not os.path.lexists(para) and not self.o.simular and self.pais(self.n, c):
                        self.copiar(de, para)
                    continue
                h = resumo(de)
                if h == "especial" or self.intacto(c, h):
                    continue
                existe = os.path.lexists(para)
                if existe and not os.path.isdir(para) and resumo(para) == h:
                    continue
                self.decidir(c, de, para, existe)
            except OSError as e:
                self.falhas.append(c); avisar(f"/{c}: {e.strerror}")

    def decidir(self, c, de, para, existe):
        livre = True        # pode trocar o que está no sistema novo?
        if casa(c, GUARDAR):
            livre = False
        elif existe and os.path.isdir(para) and not os.path.islink(para):
            livre = False
        elif existe and self.o.resgatar:      # no sistema em uso, só troca o que ninguém mexeu
            livre = bool(self.base_nova) and self.base_nova.get(c) == resumo(para)
        elif existe and not self.base and c not in self.md5:
            livre = False                     # sem o original não dá para saber quem mudou
        elif not existe and not self.base and "gurim" in c.lower():
            livre = False                     # arquivo de uma versão antiga do próprio Gurim
        if self.o.simular:
            (self.guardados if not livre else self.trocados if existe else self.vieram).append(c)
            return
        if livre and self.pais(self.n, c):
            if existe:
                if not self.guardar(self.n, c, "configuracoes-novas"):
                    return
                tmp = para + ".gurim-troca"
                if self.copiar(de, tmp):
                    os.replace(tmp, para)
                    self.trocados.append(c)
                elif os.path.lexists(tmp):
                    os.unlink(tmp)
            elif self.copiar(de, para):
                self.vieram.append(c)
        elif self.guardar(self.v, c, "configuracoes-antigas"):
            self.guardados.append(c)

    def servicos_desligados(self):
        """serviço que vinha ligado e a pessoa desligou: continua desligado"""
        if not self.base or self.o.resgatar:
            return
        for c, h in self.base.items():
            # não só os .wants: o apelido (Alias=, como dbus-org.bluez.service) também deixa o serviço ligado
            if c.startswith(("etc/systemd/system/", "etc/systemd/user/")) and h.startswith("link:"):
                if os.path.basename(c) in ("display-manager.service", "default.target"):
                    continue        # sem eles não há tela de login
                v, n = os.path.join(self.v, c), os.path.join(self.n, c)
                if not os.path.lexists(v) and os.path.islink(n):
                    alvo = h[5:]    # getty@tty1.service aponta para getty@.service
                    unidade = os.path.basename(c if alvo == "/dev/null" else alvo)
                    # só se a unidade ainda existia lá: senão foi o pacote que saiu, e não uma escolha
                    if any(os.path.lexists(os.path.join(self.v, p, unidade)) for p in
                           ("usr/lib/systemd/system", "usr/lib/systemd/user", "etc/systemd/system", "etc/systemd/user")):
                        if not self.o.simular:
                            os.unlink(n)
                        self.trocados.append(c + " (desligado)")

    # ---- /var e raiz do disco
    def pastas(self, acima, fora):
        try:
            nomes = sorted(os.listdir(os.path.join(self.v, acima)))
        except OSError:
            return
        for nome in nomes:
            c = os.path.join(acima, nome) if acima else nome
            de = os.path.join(self.v, c)
            if casa(c, fora) or casa(c, self.o.pular) or os.path.lexists(os.path.join(self.n, c)):
                continue
            if not self.o.atravessar and os.lstat(de).st_dev != os.lstat(self.v).st_dev:
                avisar(f"outro disco ou subvolume, não copiado: /{c}"); continue
            if self.o.simular or (self.pais(self.n, c) and self.copiar(de, os.path.join(self.n, c))):
                self.dados.append(c)

    def completar(self, c):
        """só o que falta, arquivo por arquivo"""
        veio = False
        for a in arquivos(self.v, c, self.o.atravessar):
            de, para = os.path.join(self.v, a), os.path.join(self.n, a)
            if casa(a, self.o.pular) or os.path.lexists(para) or stat.S_ISSOCK(os.lstat(de).st_mode):
                continue
            if self.o.simular or (self.pais(self.n, a) and self.copiar(de, para)):
                veio = veio or not os.path.isdir(de)
        if veio:
            self.dados.append(c)

    def registros(self):
        """dpkg.log e history.log: o histórico antigo continua, com o novo depois"""
        for c in ("var/log/dpkg.log", "var/log/alternatives.log", "var/log/apt/history.log", "var/log/apt/term.log"):
            de, para = os.path.join(self.v, c), os.path.join(self.n, c)
            if self.o.simular or not os.path.isfile(de) or not self.pais(self.n, c):
                continue
            # na troca, o registro da versão nova é só o da fabricação da imagem
            novo = open(para, "rb").read() if self.o.resgatar and os.path.isfile(para) else b""
            antigo = open(de, "rb").read()
            if novo.startswith(antigo[:4096]) and antigo:
                continue
            if self.copiar(de, para + ".gurim-troca"):
                with open(para + ".gurim-troca", "ab") as f:
                    f.write(novo)
                os.replace(para + ".gurim-troca", para)

    def fazer(self):
        self.etc()
        self.servicos_desligados()
        if not self.o.sem_var:
            for c in VAR_COMPLETAR:
                if os.path.isdir(os.path.join(self.n, c)):
                    self.completar(c)
            for acima in ("var", "var/lib"):
                self.pastas(acima, VAR_FORA)
        if not self.o.sem_raiz:
            self.pastas("", RAIZ_FORA)
            for c in ("mnt", "media"):
                self.completar(c)
                for d in sorted(os.listdir(os.path.join(self.v, c))) if os.path.isdir(os.path.join(self.v, c)) else []:
                    p = os.path.join(self.n, c, d)       # pontos de montagem do fstab
                    if os.path.isdir(os.path.join(self.v, c, d)) and not os.path.lexists(p) and not self.o.simular:
                        os.makedirs(p, exist_ok=True)
        self.registros()
        self.contar()
        return 1 if self.falhas else 0

    def contar(self):
        def linha(titulo, l):
            if l:
                print(f"    {titulo}: {len(l)}")
                for c in l[:400]:
                    print(f"      /{c}")
        linha("configurações suas", self.vieram)
        linha("configurações que você mudou", self.trocados)
        linha("pastas e dados seus", self.dados)
        linha("guardadas em /var/lib/gurim/configuracoes-antigas (confira à mão)", self.guardados)
        linha("NÃO copiadas", self.falhas)
        print(f"@@TOTAL {len(self.vieram) + len(self.trocados) + len(self.dados) + len(self.guardados)}")


def main():
    if sys.argv[1:2] == ["base"]:
        raiz, saida = sys.argv[2:4]
        os.makedirs(os.path.dirname(os.path.abspath(saida)), exist_ok=True)
        with open(saida, "wb") as cru, gzip.GzipFile(fileobj=cru, mode="wb", mtime=0) as z:
            for c in sorted(set(arquivos(raiz, "etc"))):
                p = os.path.join(raiz, c)
                if "\n" in c or (os.path.isdir(p) and not os.path.islink(p)) or casa(c, ["etc/shadow*", "etc/gshadow*"]):
                    continue
                z.write(f"{resumo(p)}\t{c}\n".encode("utf-8", "surrogateescape"))
        return 0
    a = argparse.ArgumentParser()
    a.add_argument("acao", choices=["trazer"]); a.add_argument("velho"); a.add_argument("novo")
    a.add_argument("--base-velha"); a.add_argument("--base-nova")
    a.add_argument("--pular", action="append", default=[])
    for x in ("--resgatar", "--simular", "--sem-raiz", "--sem-var", "--atravessar"):
        a.add_argument(x, action="store_true")
    return Troca(a.parse_args()).fazer()


if __name__ == "__main__":
    sys.exit(main())
