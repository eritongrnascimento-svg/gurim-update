## Gurim Update 1.0.1

- O aviso "programas que ainda não voltaram" reconhece o mesmo app reinstalado como Flatpak pela loja
  (ex.: Chrome, OBS, GIMP, Steam): ele não aparece mais como faltando.
- Botão **Não quero de volta** no aviso: some com os itens que você não quer reinstalar (nada é instalado
  nem removido).

## Gurim Update 1.0.0

Primeira versão publicada separada do Gurim OS, em três formatos:

- **`.deb`**: para o Gurim OS (e Ubuntu 26.04). Instala em `/usr` e passa a se atualizar sozinho pelo próprio Gurim Update.
- **AppImage** e **executável**: portáteis, sem instalar. Usam o Python e o GTK 3 do sistema (`python3-gi`, `gir1.2-gtk-3.0`).

Novidades:

- A atualização por ISO traz as chaves dos repositórios extras (Chrome, Claude…). Antes, sem elas, o `apt` recusava tudo e os seus programas não voltavam.
- Aviso na página inicial com os programas que não voltaram depois de uma atualização, e o botão **Reinstalar agora**.
- Página inicial com as etapas, a última linha do registro e o tempo durante "Versão do sistema".
- A reinstalação nunca remove pacotes (`--no-remove`).

Confira os arquivos com o `SHA256SUMS` desta release.
