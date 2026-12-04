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
Maintainer: Gurim OS <271584996+eritongrnascimento-svg@users.noreply.github.com>
Depends: python3, python3-gi, gir1.2-gtk-3.0, pkexec | policykit-1, rsync
Recommends: flatpak, kdialog, btrfs-progs, libnotify-bin, squashfs-tools
Section: admin
Priority: optional
Homepage: https://github.com/eritongrnascimento-svg/gurim-update
Description: Atualizações do Gurim OS com o risco de cada uma
 Junta as atualizações do sistema (APT), do Plasma, dos apps Flatpak e dos apps do Gurim
 (releases do GitHub). Nunca instala sozinho e nunca remove pacotes. Também instala uma
 versão nova do Gurim OS a partir da ISO, sem formatar (com cópia de segurança no Btrfs).
EOF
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
