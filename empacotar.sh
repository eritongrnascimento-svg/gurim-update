#!/usr/bin/env bash
# Gurim Update — gera os três formatos em dist/:
#   gurim-update_<versão>_all.deb          pacote para o Gurim OS / Ubuntu (instala em /usr)
#   gurim-update-<versão>-x86_64.AppImage  portátil (precisa do appimagetool: variável APPIMAGETOOL ou no PATH)
#   gurim-update-<versão>                  executável de um arquivo só (Python zipapp)
#   SHA256SUMS                             conferido pelo próprio Gurim Update antes de instalar
# O AppImage e o executável usam o Python e o GTK 3 do sistema (python3-gi, gir1.2-gtk-3.0).
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
V=$(cat VERSION)
grep -q "^VERSAO = \"$V\"" raiz/usr/bin/gurim-update || { echo "VERSION ($V) diferente do VERSAO do app" >&2; exit 1; }
rm -rf dist; mkdir -p dist
# Todas as datas vêm do changelog: a mesma fonte gera sempre os mesmos arquivos
export SOURCE_DATE_EPOCH TZ=UTC; SOURCE_DATE_EPOCH=$(date -d "$(sed -n 's/^ -- .*>  //p' empacotamento/changelog | head -n 1)" +%s)
datas() { find "$1" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +; }
# Montagem fora do disco do projeto: o NTFS/exFAT não guarda as permissões que o dpkg-deb exige
T=$(mktemp -d -p "${XDG_RUNTIME_DIR:-/tmp}" gurim-update.XXXX); trap 'rm -rf "$T"' EXIT
permissoes() {  # pastas 755, arquivos 644, programas 755
    find "$1" -type d -exec chmod 755 {} +
    find "$1" -type f -exec chmod 644 {} +
    find "$1" -type f \( -path '*/usr/bin/*' -o -path '*/usr/sbin/*' -o -path '*/usr/libexec/*' -o -name AppRun \) -exec chmod 755 {} +
}

# ------------------------------------------------------------ .deb
D=$T/deb
cp -a raiz "$D"
find "$D" -name __pycache__ -prune -exec rm -rf {} +
permissoes "$D"
mkdir -p "$D/DEBIAN"
cat > "$D/DEBIAN/control" <<EOF
Package: gurim-update
Version: $V
Architecture: all
Maintainer: Gurim OS <contato@gurimos.cloud>
Depends: gurim-archive-keyring, python3, python3-gi, gir1.2-gtk-3.0, python3-cairo, pkexec | policykit-1, rsync, gpgv, apt, debconf, ca-certificates, dpkg-repack
Recommends: gurim-comum, gir1.2-gtklayershell-0.1, flatpak, gir1.2-flatpak-1.0, kdialog, btrfs-progs, libnotify-bin, squashfs-tools
Section: admin
Priority: optional
Homepage: https://github.com/eritongrnascimento-svg/gurim-update
Description: Atualizações do Gurim OS com avaliação de risco
 Reúne atualizações do APT, Plasma, Flatpak e apps do Gurim.
 O usuário escolhe os itens que deseja instalar e pode ver o risco.
 Também oferece limpeza do sistema e instalação por ISO ou OTA,
 com verificação da assinatura e do SHA-256 antes de instalar.
EOF
# /etc/gurim/ota.conf é conffile (o usuário pode apontar para outro servidor sem perder na atualização)
( cd "$D" && find etc -type f 2>/dev/null | sed 's|^|/|' ) > "$D/DEBIAN/conffiles"
[[ -s $D/DEBIAN/conffiles ]] || rm -f "$D/DEBIAN/conffiles"
install -Dm644 empacotamento/copyright "$D/usr/share/doc/gurim-update/copyright"
install -Dm644 empacotamento/changelog "$D/usr/share/doc/gurim-update/changelog"
gzip -9n "$D/usr/share/doc/gurim-update/changelog"
cat > "$D/DEBIAN/postinst" <<'POST'
#!/bin/sh
set -e
led=/usr/lib/gurim/gurim-teclado-led
corrigido=no
if [ "$1" = configure ] && [ -f "$led" ] && [ ! -L "$led" ] &&
   [ "$(stat -c '%u:%g:%a:%h' "$led")" = 0:0:644:1 ] &&
   [ "$(sha256sum "$led" | cut -d ' ' -f1)" = 9ccda5d31ceecef12f7d2ab3c2b00dd3ba90cfbf9f3c5eb50e7f0924a461fe19 ]; then
    chmod 0755 "$led" && corrigido=yes
fi
# Gurim OS 0.5.4: programas do Gurim saíram sem permissão de execução. Sem o gurim-polkit-agente não existe
# janela de senha ("Error creating textual authentication agent") e nada que peça administrador funciona.
if [ "$1" = configure ]; then
    for f in gurim-polkit-agente gurim-tema-vigia gurim-botoes-gtk gurim-teclado-led; do
        f=/usr/lib/gurim/$f
        if [ -f "$f" ] && [ ! -L "$f" ] && [ ! -x "$f" ] && [ "$(stat -c %u:%g "$f")" = 0:0 ]; then
            chmod 0755 "$f"
            [ "$f" != "$led" ] || corrigido=yes
        fi
    done
    # quem já está com a sessão aberta recebe a janela de senha na hora, sem reiniciar
    if [ -x /usr/lib/gurim/gurim-polkit-agente ] && [ -d /run/systemd/system ] &&
       ! systemd-detect-virt --chroot --quiet; then
        for d in /run/user/[1-9]*; do
            u=$(id -nu "${d##*/}" 2>/dev/null) || continue
            senha() { timeout 10 runuser -u "$u" -- env XDG_RUNTIME_DIR="$d" systemctl --user "$@" >/dev/null 2>&1; }
            if senha is-active plasma-workspace.target && ! senha is-active plasma-polkit-agent.service; then
                senha daemon-reload || true
                senha reset-failed plasma-polkit-agent.service || true
                senha start plasma-polkit-agent.service || true
            fi
        done
    fi
fi
if [ "$1" = configure ] && [ -d /run/systemd/system ] && ! systemd-detect-virt --chroot --quiet; then
    systemctl daemon-reload || true
    if [ "$corrigido" = yes ] && systemctl is-enabled --quiet gurim-teclado.service &&
       systemctl is-failed --quiet gurim-teclado.service; then
        systemctl reset-failed gurim-teclado.service || true
        systemctl start --no-block gurim-teclado.service || true
    fi
    systemctl start gurim-update-auto.timer || true
    systemctl restart --no-block gurim-snapshots.service || true
fi
POST
chmod 755 "$D/DEBIAN/postinst"
datas "$D"
dpkg-deb --root-owner-group -Zxz --build "$D" "dist/gurim-update_${V}_all.deb" >/dev/null

# ------------------------------------------------------------ executável (zipapp)
E=$T/exec
mkdir -p "$E"
cp -a raiz/usr "$E/usr"
find "$E" -name __pycache__ -prune -exec rm -rf {} +
permissoes "$E"
cat > "$E/__main__.py" <<EOF
# Gurim Update $V (executável): extrai o app para ~/.cache/gurim-update/executavel/$V e o abre.
import os, sys, zipfile
VERSAO = "$V"
base = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")),
                    "gurim-update", "executavel", VERSAO)
pronto = os.path.join(base, ".pronto")
if not os.path.exists(pronto):
    with zipfile.ZipFile(os.path.dirname(os.path.abspath(__file__))) as z:
        for nome in z.namelist():
            if nome.startswith("usr/") and not nome.endswith("/"):
                destino = os.path.join(base, nome)
                os.makedirs(os.path.dirname(destino), exist_ok=True)
                with z.open(nome) as de, open(destino, "wb") as para:
                    para.write(de.read())
                if nome.startswith(("usr/bin/", "usr/sbin/", "usr/libexec/")):
                    os.chmod(destino, 0o755)
    open(pronto, "w").close()
app = os.path.join(base, "usr/bin/gurim-update")
os.execv(sys.executable, [sys.executable, app, *sys.argv[1:]])
EOF
datas "$E"
python3 -m zipapp "$E" -p "/usr/bin/env python3" -o "dist/gurim-update-$V"
chmod 755 "dist/gurim-update-$V"

# ------------------------------------------------------------ AppImage
A=$T/Gurim_Update.AppDir
mkdir -p "$A"
cp -a raiz/usr "$A/usr"
find "$A" -name __pycache__ -prune -exec rm -rf {} +
cat > "$A/AppRun" <<'EOF'
#!/bin/sh
# Gurim Update (AppImage): usa o Python e o GTK 3 do sistema
HERE=$(dirname "$(readlink -f "$0")")
command -v python3 >/dev/null || { echo "Gurim Update precisa do python3 e do python3-gi" >&2; exit 1; }
exec python3 "$HERE/usr/bin/gurim-update" "$@"
EOF
chmod 755 "$A/AppRun"
permissoes "$A"
sed 's/^Icon=.*/Icon=gurim-update/' raiz/usr/share/applications/gurim-update.desktop > "$A/gurim-update.desktop"
cp empacotamento/gurim-update.png "$A/gurim-update.png"
FERRAMENTA=${APPIMAGETOOL:-$(command -v appimagetool || true)}
if [[ -n $FERRAMENTA ]]; then
    ARCH=x86_64 "$FERRAMENTA" --no-appstream "$A" "dist/gurim-update-$V-x86_64.AppImage" >/dev/null 2>&1 \
        || { echo "appimagetool falhou" >&2; exit 1; }
else
    echo "aviso: sem appimagetool, AppImage não gerado (a AppDir fica em dist/Gurim_Update.AppDir)"
    cp -a "$A" dist/
fi

( cd dist && sha256sum gurim-update* > SHA256SUMS )
ls -la dist
