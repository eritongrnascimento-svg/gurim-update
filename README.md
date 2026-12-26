# Gurim Update

Atualizações do [Gurim OS](https://github.com/eritongrnascimento-svg/gurim-os) com o risco de cada uma:
sistema (APT), Plasma, apps Flatpak e apps do Gurim (repositório APT assinado). Nunca remove pacotes.
Sozinho, só atualiza a si mesmo e completa o LibreOffice do APT com o módulo do Plasma, para os menus aparecerem no
menu global. Os dois se desligam na janela, no botão do sino. Também instala uma versão nova do Gurim OS a partir da
ISO, sem formatar (no Btrfs, o sistema anterior fica guardado e dá para voltar).

## Instalar

O Gurim Update já vem no Gurim OS e se atualiza pelo [repositório APT do Gurim](https://github.com/eritongrnascimento-svg/gurim-apt).
**Este repositório tem só o código-fonte:** não há pacotes para baixar em Releases.

## Código e pacote

`raiz/` é o conteúdo do pacote, igual ao distribuído no APT. A tag tem o número da versão do pacote.

```bash
./empacotar.sh    # gera o pacote em dist/
```

Achou uma falha? Veja [SECURITY.md](SECURITY.md).

## Licença

GPL-3.0, como o Gurim OS.
