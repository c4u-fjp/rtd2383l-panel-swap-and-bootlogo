# Adaptación de Firmware Realtek RTD2383L-CG a Panel LG LM195WD1 (1600×900)

Ingeniería inversa y parcheo a nivel binario (arquitectura 8051 / Keil C51) del firmware de una tarjeta controladora de monitor Redmi (**RTD2383L-CG**, originalmente configurada para un panel Full HD `1920×1080 @ 75 Hz`) para operar de forma nativa con un panel LVDS **LG LM195WD1-TLC1** (`1600×900 @ 60 Hz`), incluyendo reajuste completo del OSD, EDID nativo e inyección de logo de arranque personalizado con compresión **Realtek Hardware VLC**.

## Hardware utilizado
* **Tarjeta controladora:** Redmi Monitor (`RTD2383L-CG`, SPI Flash 1 MB / 16 bancos de 64 KB).
* **Panel objetivo:** LG `LM195WD1-TLC1` (`1600×900 @ 60 Hz`, LVDS 2 canales, DCLK típico 108.0 MHz).
* **Programador:** CH341A.

## Contenido del repositorio
* `firmware/redmi_original.bin` — Respaldo original sin modificar (`SHA-256: 9dd6b3bf5d64fad0950e61d61c71a5b7d60a3ce3060ad794cf58b0242101232e`).
* `firmware/redmi_LM195WD1_1600x900_v2.bin` — Firmware parcheado a `1600×900` + OSD centrado + logo Redmi original (`SHA-256: 0123d3daf2f784963007a88b790dc7a35a0297cc5880ccb116c77d9da40a5f87`).
* `firmware/redmi_LM195WD1_FELES_opt2_v2.bin` — Firmware `1600×900` + OSD centrado + logo **FELES Opción 2** (`SHA-256: 4ca6aace824993687cd662ec3c3f7417df5ecbb5830196cfeb140993343a2b1e`).
* `firmware/redmi_LM195WD1_FELES_opt5_v2.bin` — Firmware `1600×900` + OSD centrado + logo **FELES Opción 5** (`SHA-256: 941b3097cec9d48ee48834b2ee09bbbb494fff39ad2d1bf2298543cd4061bcca`).
* `scripts/patch_rtd2383l.py` — Script en Python para reproducir todos los parches y codificar/decodificar logos en formato Realtek Hardware VLC.
* `assets/preview_FELES_opt2_opt5_168x54.png` — Vista previa exacta (3×) de ambos logos decodificados a `168×54` px.
* `docs/patch_log_v2.txt` — Registro completo de offsets modificados.
* `docs/LM195WD1.PDF` — Datasheet del panel LG LM195WD1.

## Uso del script
```bash
# Generar firmware base 1600x900 + OSD centrado
python3 scripts/patch_rtd2383l.py patch firmware/redmi_original.bin out.bin

# Generar firmware + inyectar un logo PNG personalizado (168x54)
python3 scripts/patch_rtd2383l.py patch firmware/redmi_original.bin out_logo.bin --logo mi_logo.png

# Extraer el logo actual de cualquier binario a PNG
python3 scripts/patch_rtd2383l.py extract-logo firmware/redmi_original.bin logo_actual.png
```

## Advertencia
Flashear un binario modificado conlleva riesgo de dejar inoperativa la placa si se corrompe la memoria SPI. Conserva siempre un respaldo íntegro de tu chip original antes de grabar y verifica la escritura (`-v`).
