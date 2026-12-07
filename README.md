# AMR Tec 1: correcciones del 6 de diciembre de 2026

Correcciones hechas en la Jetson del carro (**traxxas-desktop**, Orin Nano) y en la placa
**Feather intérprete** para que el programa autónomo (`correr_autonomo67.py`) pase su verificación
previa. Este repositorio **no reemplaza** al del equipo (`dsosa114/AMR_Tec_1`): guarda los cambios,
explica por qué se hicieron y cómo aplicarlos o deshacerlos.

> Base: repo `AMR_Tec_1`, rama `fase1-sin-can`, commit `c2cacac`.
> En la Jetson ya tienen commit (`77d3a38` y `5d6cfcb`, rama `fase1-sin-can`), pero **sin push** al repo del equipo.

---

## Resultado

| | Antes | Después |
|---|---|---|
| Firmware de la Feather intérprete | v2.9.2: sin telemetría JSON | **v3.3+drenar**: JSON, watchdog y sin pérdida de respuestas CAN |
| Telemetría de la Feather | "nada en /dev/interprete" (no arrancaba) | ✅ |
| LiDAR VLP-16 en el programa | ~1 Hz | ✅ **10 Hz** |
| Cámara ZED en la verificación | "0.0 Hz" | ✅ **9–11 Hz** |
| Nodo motor (respuesta 0x301) | se "callaba" por ratos | ✅ **40/s**, espera máxima 15 ms (3 min sin fallas) |
| Eco del relé (0x311) | nunca se veía | ✅ 40/s |
| Pruebas automáticas (`pytest tests`) | 11 de 84 fallaban | ✅ **84 pasan** |
| Calibración del acelerador | 50 en `vehicle.yaml` y 25 en `prueba_sombra.py` | ✅ **50 en ambos** |

---

## Los problemas y cómo se resolvieron

### 1. La Feather intérprete tenía firmware viejo (v2.9.2)
El programa autónomo espera que la Feather mande su estado en **JSON** unas 10 veces por segundo.
La v2.9.2 solo imprimía texto para humanos, así que el programa decía *"Feather: nada en
/dev/interprete"* y no arrancaba.
**Arreglo:** respaldo completo de su memoria (8 MB, en `respaldos_firmware/`) y flasheo de la v3.1
del equipo; después la v3.3, que agrega el watchdog. El método de compilación se validó
reproduciendo **bit a bit** el binario v3.1 que compiló el equipo.

### 2. El LiDAR se leía a 1 Hz en lugar de 10 Hz
`rebe/perception/velodyne.py`, clase `Vlp16Assembler`: una vuelta del LiDAR se cierra cuando el
ángulo pasa de 359° a 0°. Cada paquete cubre ~4.6°, así que ese cruce casi siempre cae **dentro**
de un paquete, y el código solo lo buscaba **entre** paquetes. Juntaba ~10 vueltas en una
(200 000–470 000 puntos en vez de ~24 000).
**Arreglo:** detectar el cruce también dentro del paquete y partir la nube ahí.

### 3. Con todo corriendo, el LiDAR bajaba a ~5 Hz (falta de CPU)
Con un perfilador se encontraron dos partes lentas; las dos se aceleraron sin cambiar sus resultados:
- `rebe/perception/object_map.py` (`_associate`): comparaba cada detección contra cada objeto, uno
  por uno, en Python. Tardaba **~150 ms por vuelta** con los cientos de objetos que se ven en el
  laboratorio. Ahora calcula todas las distancias de golpe con numpy: **266 → 11.5 ms**.
- `velodyne.py`: los paquetes se decodifican **por lotes** cerca del cruce de vuelta, en lugar de
  uno por uno al llegar: **21 → 7 ms** por vuelta.
- `rebe/perception/lidar.py` (`cluster_scan`): los centros de los clusters se calculan de una vez:
  **48 → 34 ms**.

Cada optimización se comparó contra el código original con **datos reales del LiDAR** y dio
resultados **idénticos bit a bit**. Una optimización extra (en `np.unique`) cambiaba ligeramente
los resultados y **se descartó**.

### 4. La cámara salía "0.0 Hz" en la verificación
`examples/correr_autonomo67.py`, `FuenteLocal.listo()`: devolvía `True` siempre, así que la
verificación terminaba a los 3 s. La ZED tarda 3.4–5 s en mandar su primera imagen porque primero
carga el modelo de profundidad NEURAL.
**Arreglo:** si el programa arrancó su propio emisor de cámara, esperar su primer mensaje. El tope
de 11 s que ya existía no cambia.

### 5. El "nodo motor mudo" era culpa de la Feather intérprete
Parecía que el nodo de tracción (**TREN MOTRIZ v2.5**) dejaba de contestar, aunque el motor sí
obedecía al control remoto. Con el código del nodo
([Sourcer-Amir/AMR_Tec_Pue](https://github.com/Sourcer-Amir/AMR_Tec_Pue),
`AMR---Codigos/src/tren_motriz/can/main.cpp`) se vio que el nodo **sí contesta siempre**.
El problema estaba en la Feather intérprete:
- su chip CAN (MCP2515) solo puede guardar **2 mensajes recibidos**;
- cada 20 ms manda sus 8 mensajes seguidos **sin leer lo que le llega**;
- los nodos contestan justo en ese momento, así que se llenaban los 2 lugares y el resto **se perdía**.

**Arreglo:** en `canTx()`, después de mandar cada mensaje, se lee lo recibido (`leerCANEntrante()`).
Versión **v3.3+drenar**, en `firmware_interprete/v3.3_drenar/`.

| Configuración (medida en el carro) | Motor 0x301 | Relé 0x311 | Peor espera del motor |
|---|---|---|---|
| Como venía (sin leer entre envíos) | 0/s | 0/s | **7 s** |
| **v3.3+drenar** | **40/s** | **40/s** | **36 ms** |

También tiene dos comandos USB para diagnóstico: `DRENAR ON/OFF` y `PAUSA <µs>`.

### 6. Pruebas automáticas (11 fallaban)
Ninguna fallaba por un error del carro: las pruebas no se habían actualizado después del commit del
2026-12-04.
- **7 pruebas** se escribieron para el planeador de **un carril** y ese commit activó el modo de
  **dos carriles** (`two_lanes: true`). **Arreglo:** archivo nuevo `tests/conftest.py`. **Solo
  dentro de pytest** pone `two_lanes=False`; el carro y `tuning.yaml` no cambian. Incluye la
  función `dos_carriles(P)` para escribir pruebas del modo de dos carriles.
- **4 pruebas de sombra** usan un carro simulado que **ya no arrancaba**: ese commit cambió
  `throttle_t0` de 25 a 50 en `vehicle.yaml`, y el conductor simulado acelera fijo al 50 %.
  **Arreglo:** en `examples/generar_log_sintetico.py`, el carro simulado usa la misma calibración
  que `prueba_sombra.py` y el conductor acelera en relación con el umbral.

### 7. Calibración del acelerador duplicada
`vehicle.yaml` decía `throttle_t0: 50` (lo usa el modo **real**) y `examples/prueba_sombra.py`
decía `ACEL_T0_PCT = 25` (lo usa el modo **sombra**). Por indicación del equipo,
**el correcto es el de `vehicle.yaml`**: `prueba_sombra.py` ahora también usa **50**.

---

## Archivos de este repositorio

```
README.md                       este archivo
BITACORA_CAMBIOS.md             registro de CADA cambio en la Jetson, la ds-j2 y las placas,
                                con hora, respaldo y cómo deshacerlo
codigo_AMR_Tec_1/
  cambios.patch                 todos los cambios al repo AMR_Tec_1 en un solo parche
  archivos_corregidos/          los 7 archivos ya corregidos (6 modificados + conftest.py nuevo)
  archivos_originales/          los mismos archivos tal como estaban en el commit c2cacac
firmware_interprete/v3.3_drenar/
  main.cpp                      fuente de la Feather intérprete v3.3+drenar
  cambios_v3.3_a_v3.3+drenar.diff   lo que cambia contra la v3.3 del repo del equipo
  interprete_v3.3_drenar.uf2    binario listo para flashear
respaldos_firmware/             copias COMPLETAS (8 MB, comprimidas con gzip) de las placas
                                antes de tocarlas:
  DF643CF0138D4A37_..._v2.9.2_antes_v3.1.bin.gz   Feather intérprete, firmware original
  DF643CF0138D4A37_..._v3.1_antes_v3.3.bin.gz     Feather intérprete con la v3.1
  nodo_motor_DF643CF0135E3837_..._original.bin.gz nodo TREN MOTRIZ v2.5 (no se le cambió nada)
jetson_config/bashrc_traxxas.diff   limpieza del .bashrc de la Jetson (líneas duplicadas)
```

---

## Cómo aplicar los cambios en otra copia del repo AMR_Tec_1

```bash
cd AMR_Tec_1                      # en la rama fase1-sin-can (commit c2cacac o compatible)
git apply --check /ruta/a/codigo_AMR_Tec_1/cambios.patch   # primero revisa que aplique
git apply /ruta/a/codigo_AMR_Tec_1/cambios.patch
cd amr_firmware/rebe && python3 -m pytest -q tests         # deben pasar las 84
```

## Cómo flashear la Feather intérprete

```bash
# 1) poner la Feather en modo BOOTSEL sin tocar botones (el "toque de 1200 baudios"):
python3 -c "import serial,time; s=serial.Serial('/dev/interprete',1200); time.sleep(0.3); s.close()"
# 2) SIEMPRE respaldar primero:
sudo picotool save -a respaldo_$(date +%F).bin
# 3) flashear y verificar:
sudo picotool load -v -x firmware_interprete/v3.3_drenar/interprete_v3.3_drenar.uf2
```
`picotool` viene con el core RP2040 de Arduino: `~/.arduino15/packages/rp2040/tools/pqt-picotool/*/picotool`.
Con esta placa, `picotool info -a` se cae (segmentation fault); `save` y `load` funcionan bien.

**Regresar a un respaldo** (archivo `.bin` completo):
```bash
gunzip -k respaldos_firmware/<archivo>.bin.gz
sudo picotool load -v -x respaldos_firmware/<archivo>.bin -t bin -o 0x10000000
```

---

## Otros cambios en las Jetson (detalles en `BITACORA_CAMBIOS.md`)
- **traxxas-desktop:** se quitaron 3 líneas duplicadas del `.bashrc` (respaldo en
  `~/.bashrc.respaldo_claude_20261206`). Se probó el modo de 25 W y **resultó más lento para el
  CPU** (1344 contra 1498 MHz), así que se regresó a **15 W**.
- **ds-j2:** se desactivó **ZeroTier**, una VPN que sin internet mandaba solicitudes cada segundo
  por el cable del LiDAR. Su configuración se conserva: `sudo systemctl enable --now zerotier-one`
  la reactiva.

## Pendientes
1. **Hacer push** de los commits `77d3a38` y `5d6cfcb` (rama `fase1-sin-can`) al repo del equipo,
   cuando el equipo los revise.
2. El "25 % de errores CAN" que reporta la Feather **no es una falla**: la librería cuenta como
   error los mensajes que pierden la arbitración y luego se reenvían bien.
3. La traxxas pierde la hora al apagarse (probablemente le falta la pila del reloj RTC). Sin
   internet, los logs quedan con fecha de 1969.
4. Escribir pruebas nuevas para el modo de **dos carriles** usando `dos_carriles(P)` de `tests/conftest.py`.
