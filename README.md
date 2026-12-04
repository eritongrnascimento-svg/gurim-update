# Gurim Update

Atualizações do [Gurim OS](https://github.com/eritongrnascimento-svg/gurim-os) com o risco de cada uma:
sistema (APT), Plasma, apps Flatpak e apps do Gurim (releases do GitHub). Nunca instala sozinho e nunca
remove pacotes. Também instala uma versão nova do Gurim OS a partir da ISO, sem formatar (no Btrfs, o
sistema anterior fica guardado e dá para voltar).

## Baixar

Na página de [releases](https://github.com/eritongrnascimento-svg/gurim-update/releases/latest):

| Arquivo | Para quê |
|---|---|
| `gurim-update_<versão>_all.deb` | Instalar no Gurim OS. Depois disso ele se atualiza pelo próprio Gurim Update. |
| `gurim-update-<versão>-x86_64.AppImage` | Usar sem instalar. |
| `gurim-update-<versão>` | Executável de um arquivo só, sem instalar. |
| `SHA256SUMS` | Conferir os arquivos baixados. |

```bash
sudo apt install ./gurim-update_*_all.deb
```

```bash
chmod +x gurim-update-*-x86_64.AppImage && ./gurim-update-*-x86_64.AppImage
```

```bash
sha256sum -c SHA256SUMS --ignore-missing
```

O AppImage e o executável usam o Python e o GTK 3 do sistema: no Ubuntu e derivados, `python3-gi` e
`gir1.2-gtk-3.0`. As partes que precisam de administrador pedem a senha pelo `pkexec`.

## Para quem mantém

O código é mantido no projeto do Gurim OS (`sistema/`). Para publicar uma versão:

1. `./trazer-do-gurim-os.sh` copia os arquivos para `raiz/` e lê a versão (`VERSAO` no `gurim-update`).
2. `./empacotar.sh` gera o `.deb`, o executável e, com o `appimagetool`, o AppImage em `dist/` (para testar).
3. Atualize o `NOVIDADES.md`, faça o commit e envie a tag `v<versão>`: o GitHub Actions gera os três formatos
   e publica a release com o `SHA256SUMS`.

## Licença

GPL-3.0, como o Gurim OS.
