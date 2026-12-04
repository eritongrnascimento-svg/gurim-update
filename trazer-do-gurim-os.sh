#!/usr/bin/env bash
# Copia os arquivos do Gurim Update do projeto do Gurim OS (onde o código é mantido) para raiz/.
# Uso: ./trazer-do-gurim-os.sh [pasta do Gurim OS]
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
OS=${1:-"../../Gurim OS"}
S=$OS/sistema
[[ -f $S/usr/bin/gurim-update ]] || { echo "Gurim OS não encontrado em $OS" >&2; exit 1; }
rm -rf raiz
for f in usr/bin/gurim-update usr/sbin/gurim-atualizar-sistema usr/libexec/gurim-update-instalar \
         usr/share/gurim/update/apps.json usr/share/applications/gurim-update.desktop \
         usr/share/polkit-1/actions/io.github.gurim.update.policy etc/xdg/autostart/gurim-update.desktop; do
    install -D -m "$( [[ $f == usr/*bin/* || $f == usr/libexec/* ]] && echo 755 || echo 644 )" "$S/$f" "raiz/$f"
done
install -D -m 644 "$S/usr/lib/gurim/gurim_aparencia.py" raiz/usr/lib/gurim-update/gurim_aparencia.py
install -D -m 644 "$S/usr/share/icons/hicolor/256x256/apps/gurim-logo.png" empacotamento/gurim-update.png
v=$(grep -oP '^VERSAO = "\K[^"]+' raiz/usr/bin/gurim-update)
echo "$v" > VERSION
echo "Gurim Update $v trazido de $OS"
