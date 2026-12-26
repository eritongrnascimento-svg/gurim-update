#!/usr/bin/env bash
# Copia os arquivos do Gurim Update do projeto do Gurim OS (onde o código é mantido) para raiz/.
# Uso: ./trazer-do-gurim-os.sh [pasta do Gurim OS]
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
OS=${1:-"../../Gurim OS"}
S=$OS/sistema
[[ -f $S/usr/bin/gurim-update ]] || { echo "Gurim OS não encontrado em $OS" >&2; exit 1; }
rm -rf raiz
for f in usr/libexec/gurim-update-auto usr/libexec/gurim-update-complementos usr/lib/systemd/system/gurim-update-auto.timer usr/lib/systemd/system/gurim-update-auto.service usr/bin/gurim-update usr/sbin/gurim-atualizar-sistema usr/libexec/gurim-update-instalar \
         usr/libexec/gurim-update-fontes usr/libexec/gurim-update-drivers usr/libexec/gurim-update-limpeza \
         usr/share/gurim/update/apps.json usr/share/applications/gurim-update.desktop \
         usr/share/polkit-1/actions/io.github.gurim.update.policy usr/libexec/gurim-update-avisar \
         usr/lib/systemd/user/gurim-update-avisar.service usr/lib/systemd/user/gurim-update-avisar.timer \
         usr/libexec/gurim-update-novidades usr/lib/systemd/user/gurim-update-novidades.service \
         usr/lib/systemd/user/gurim-update-novidades.timer \
         usr/libexec/gurim-update-inicializacao usr/lib/systemd/system/gurim-kernels-limpeza.service \
         usr/lib/systemd/system/gurim-kernels-limpeza.timer usr/libexec/gurim-ota-baixar \
         usr/libexec/gurim-update-snapshots usr/lib/systemd/system/gurim-snapshots.service \
         usr/share/gurim/ota/chave-ota.gpg etc/gurim/ota.conf; do
    install -D -m "$( [[ $f == usr/*bin/* || $f == usr/libexec/* ]] && echo 755 || echo 644 )" "$S/$f" "raiz/$f"
done
# originais de /etc de cada versão publicada: dizem o que a pessoa mudou
for f in "$S"/usr/share/gurim/update/originais/*.gz; do install -D -m 644 "$f" "raiz/usr/share/gurim/update/originais/${f##*/}"; done
install -D -m 644 "$OS/sistema-live/usr/lib/gurim/calamares/efi" raiz/usr/lib/gurim-update/gurim-ota-efi
mkdir -p raiz/usr/lib/systemd/system/timers.target.wants
ln -sf ../gurim-update-auto.timer raiz/usr/lib/systemd/system/timers.target.wants/
# lista de snapshots ao ligar o computador
mkdir -p raiz/usr/lib/systemd/system/multi-user.target.wants
ln -sf ../gurim-snapshots.service raiz/usr/lib/systemd/system/multi-user.target.wants/
# avisos ligados para todos ao instalar (sem script de instalação: o link vai no próprio pacote)
mkdir -p raiz/usr/lib/systemd/user/timers.target.wants
ln -sf ../gurim-update-avisar.timer raiz/usr/lib/systemd/user/timers.target.wants/gurim-update-avisar.timer
ln -sf ../gurim-update-novidades.timer raiz/usr/lib/systemd/user/timers.target.wants/gurim-update-novidades.timer
install -D -m 644 "$S/usr/lib/gurim/gurim_aparencia.py" raiz/usr/lib/gurim-update/gurim_aparencia.py
install -D -m 644 "$S/usr/lib/gurim/gurim_motor.py" raiz/usr/lib/gurim-update/gurim_motor.py
for m in gurim_desfoque gurim_fontes gurim_fontes_aba gurim_drivers gurim_drivers_aba gurim_limpeza_aba gurim_snapshots_aba gurim_processo gurim_saude gurim_reparo gurim_simulacao gurim_ota gurim_recovery_ota gurim_preservar; do
    install -D -m 644 "$S/usr/lib/gurim/$m.py" "raiz/usr/lib/gurim-update/$m.py"
done
install -D -m 644 "$S/usr/share/icons/hicolor/scalable/apps/gurim-update.svg" raiz/usr/share/icons/hicolor/scalable/apps/gurim-update.svg
python3 -c "import gi,sys; gi.require_version('GdkPixbuf','2.0'); from gi.repository import GdkPixbuf; GdkPixbuf.Pixbuf.new_from_file_at_size(sys.argv[1],256,256).savev(sys.argv[2],'png',[],[])" \
    "$S/usr/share/icons/hicolor/scalable/apps/gurim-update.svg" empacotamento/gurim-update.png
v=$(grep -oP '^VERSAO = "\K[^"]+' raiz/usr/bin/gurim-update)
echo "$v" > VERSION
echo "Gurim Update $v trazido de $OS"
