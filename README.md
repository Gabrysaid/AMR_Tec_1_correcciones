# AMR Tec 1 — correcciones y modo autónomo (Gabrysaid)

Repositorio con **todas las correcciones** hechas al carro autónomo AMR Tec 1 (Tec Puebla) entre el
5 y el 8 de diciembre de 2026, para correr el programa autónomo `correr_autonomo67.py` en la Jetson
del carro. El repositorio del equipo/profesor (`dsosa114/AMR_Tec_1`) **no se tocó**: aquí están los
archivos, los parches, el firmware y la bitácora completa para revisarlos o aplicarlos.

> Bitácora detallada (cada cambio, por qué y cómo deshacerlo): [`BITACORA_CAMBIOS.md`](BITACORA_CAMBIOS.md)

---

## 1. Uso rápido (operador)

1. Encender en orden: **USB → 12 V → 24 V → 48 V** (apagar: 48 → 24 → 12).
2. Prender la Jetson `traxxas-desktop`. A los ~15 s el servicio `amr-autonomo` deja el programa
   **esperando el control** (no se mueve nada).
3. Con el control:

| CH4 (palanca de modo) | Modo | Pantalla de la Feather |
|---|---|---|
| **Arriba** (o abajo) | **Manual**: se maneja con el control | `SERIAL` (o `FRENO` sin CH5) |
| **En medio** | **Autónomo**: la Jetson maneja | `AUTO` |

4. **Arrancar autónomo:** CH4 **arriba → en medio** con el **hombre muerto (CH3) sostenido** y CH5
   en enable, 2 s. Ese gesto también rearma el watchdog (ya no hace falta nadie en la terminal).
5. **Detener:** CH4 arriba **o** soltar el hombre muerto (paro del firmware, siempre funciona).
6. **Corregir el rumbo a mitad de corrida:** CH4 arriba, apuntar el carro con el control, CH4 en
   medio → toma como "adelante" hacia donde quedó apuntando.

Ver en vivo desde la Jetson: `tmux attach -t autonomo` (salir sin cerrar: `Ctrl+b` y luego `d`).
En esa ventana: `p`+Enter = parada suave, `r`+Enter = rearmar, `q`+Enter = paro de emergencia.

---

## 2. Qué hace el modo autónomo

- Va derecho a **0.5 m/s**, por el **carril derecho**: 1.75 m a la derecha del centro (sin conos el
  "centro" es donde arrancó), nunca a menos de 1.5 m de la fila derecha de conos.
- **Conos = referencia** del carril (corredor suave): no lo frenan; el corredor solo orienta.
- **Personas / objetos = obstáculos**: frena o los esquiva. Solo cuenta lo que está **más adelante
  de la defensa delantera**; lo de los lados y atrás se ignora (no se puede chocar avanzando).
- **Cono vs. persona por altura (LiDAR):** un cluster con puntos a más de **0.8 m** sobre el piso
  (persona, auto, poste) **siempre** es obstáculo, aunque la cámara diga "cono".
- **Mapa siempre actualizado:** obstáculos no vistos en 1 s y conos no vistos en 3 s se borran.
- **Se reacomoda solo:** si queda muy girado y ninguna trayectoria le da por la curva (sin nada con
  qué chocar), toma su orientación actual como nuevo "adelante".
- Retoma solo ~2 s después de que se quita lo que lo detuvo.
- Manda "marcha alta" (0x330 = 1), igual que el control; en el nodo actual las marchas son fijas, así que solo afecta el tope de la Feather.
- Si se detiene ante un obstáculo y **puede rodearlo**, lo rodea después de 1 s (no espera a que se quite).
  Con un radio de giro de ~7 m necesita verlo a ~9 m o más; más cerca, espera.

### Variables de entorno (en `~/autonomo_servicio.sh` de la Jetson)

| Variable | Valor | Qué hace |
|---|---|---|
| `VEL` | 0.5 | velocidad de crucero [m/s] |
| `DIST` | 0 | parar tras N metros (0 = sin límite) |
| `DURACION` | 3600 | duración máxima de una corrida [s] |
| `FORZAR` | 1 | arranca aunque fallen chequeos *no de seguridad* (p. ej. sin conos) |
| `CONOS_SOLO_CAMARA` | 0 | 1 = solo es cono lo que confirma la cámara |
| `CARRIL_DERECHA` | 1.75 | metros a la derecha del centro (0 = centro) |
| `CARRIL_MIN_ORILLA` | 1.5 | distancia mínima a la fila derecha de conos |
| `IGNORAR_HASTA_FRENTE` | 1.8 | eje trasero → defensa delantera [m] |
| `OLVIDO_OBST` / `OLVIDO_CONO` | 1.0 / 3.0 | segundos para olvidar lo que ya no se ve |
| `CONOS_SON_OBSTACULO` | (no) | 1 = los conos vuelven a frenar |
| `CORREDOR_ESTRICTO` | (no) | 1 = prohibido salirse del corredor |
| `ABANICO_CORREDOR` | (no) | 1 = trayectorias solo dentro del corredor (antes) |
| `AUTO_REACOMODO` | 1 | 0 = no se reacomoda solo |
| `REALINEAR_EN_GESTO` | 1 | 0 = el gesto de CH4 no cambia el "adelante" |
| `MARCHA_ALTA` | 1 | 0x330 a la Feather (con el nodo actual no cambia la marcha física) |
| `PULSO_REVERSA_S` | 0.6 | pulso de reversa con acelerador 0 al rearmar (0 = apagado) |
| `ACEL_T0` | (vehicle.yaml) | umbral del acelerador para esta corrida [%] |
| `RELACION_ENGRANES` | 3.85 | vueltas del motor por vuelta de rueda (estimada con LiDAR; medir con `~/medir_relacion_engranes.py`) |
| `SUAVE` | 1 | MPC más suave (`MPC_R_DDELTA` 20, `MPC_Q_D` 1) y `T_CLEAR` 1 s; 0 = valores originales |
| `ESQUIVAR_PARADO_S` | 1.0 | si está detenido y hay trayectoria viable, rodea el obstáculo tras N s (0 = apagado) |

Después de editar: `sudo systemctl restart amr-autonomo`.

---

## 3. Hardware y red

| Equipo | Dato |
|---|---|
| Jetson Orin Nano `traxxas-desktop` | 192.168.1.100, usuario `traxxas`, L4T R36.4.7, ROS 2 Humble, `ROS_DOMAIN_ID=7` |
| Jetson `ds-j2` | 192.168.1.101, usuario `devel-ds` |
| Velodyne VLP-16 | 192.168.1.201, UDP 2368 |
| Laptop en el switch | 192.168.1.50 (perfil NetworkManager `AMR-switch`), servidor de hora chrony |
| Feather RP2040 CAN "intérprete" | `/dev/interprete`, firmware **v3.7** |
| Nodo tren motriz | Feather CAN, firmware "TREN MOTRIZ v2.5" |

IDs CAN: 0x100 dirección, 0x200 freno, 0x210 emergencia, 0x300 acelerador, 0x310 relé,
0x320 reversa, 0x330 marcha alta; ecos 0x101/0x201/0x301/0x311/0x321; sensores 0x400–0x404.

Canales del radio: CH1 acelerador, CH2 dirección, CH3 hombre muerto (sostenido ≤ 1500),
CH4 modo, CH5 enable, CH7 marcha/reversa.

---

## 4. Firmware del intérprete (Feather) — `firmware/`

| Versión | Cambio |
|---|---|
| v3.1 | diagnóstico, OLED en el core 1 |
| v3.3 (+pausa, +drenar) | watchdog serial de 250 ms que se engancha hasta `WD 0`; no perder respuestas CAN |
| v3.4 | CH4 manda siempre (override RC); reversa hasta 80 % PWM |
| v3.5 | la pantalla dice `AUTO` en modo Jetson |
| v3.6 | **CH4 en medio = AUTO, extremos = manual**; pantalla manual = `SERIAL` |
| v3.7 | **cuadros SBUS perdidos** (bit 0x04) 50 seguidos ≈ 0.5 s = señal perdida → frena. Antes, si el receptor perdía el control en modo "mantener", seguía con la última posición. Telemetría `radio.perd` / `radio.perdTot` |

Flashear (en la Jetson; **respaldar antes** con `picotool save -a`):
```bash
python3 -c "import serial; s=serial.Serial('/dev/interprete',1200); s.close()"   # BOOTSEL
sudo picotool load -v -x interprete.ino.uf2
# después de flashear, reiniciar normal (a veces arranca sin leer el radio):
python3 -c "import serial; s=serial.Serial('/dev/interprete',1200); s.close()"; sudo picotool reboot
```
`picotool`: `~/.arduino15/packages/rp2040/tools/pqt-picotool/5.0.0-9576866/picotool`.
Compilar: `arduino-cli compile --fqbn rp2040:rp2040:adafruit_feather_can --output-dir out interprete`.

---

## 5. Archivos de este repositorio

- `codigo_AMR_Tec_1/archivos_corregidos/` — archivos del repo del equipo **ya corregidos**, con la
  misma ruta que en `AMR_Tec_1` (versión final del 8 de diciembre).
- `codigo_AMR_Tec_1/archivos_originales/` — los mismos archivos antes de los cambios.
- `codigo_AMR_Tec_1/cambios.patch` — cambios del 6 de diciembre (base `c2cacac`, rama `fase1-sin-can`).
- `codigo_AMR_Tec_1/cambios_7-8dic.patch` — cambios del 7 y 8 de diciembre, encima del commit `f14ec9c`
  de la Jetson (`git apply cambios_7-8dic.patch`).
- `firmware_interprete/v3.3_drenar … v3.7/` — fuente (`main.cpp`), diff contra la versión anterior y `.uf2`.
- `respaldos_firmware/` — copias completas de la flash de las Feather antes de cada cambio del equipo.
- `jetson_config/` — `autonomo_con_control.sh` y `autonomo_servicio.sh` (van en `~` de `traxxas`),
  `amr-autonomo.service` (va en `/etc/systemd/system/`) y el diff del `.bashrc`.
- `BITACORA_CAMBIOS.md` — todo lo que se cambió en las Jetson, con cómo deshacerlo.

### Instalar el servicio en una Jetson nueva
```bash
cp jetson_config/autonomo_con_control.sh jetson_config/autonomo_servicio.sh ~/
chmod +x ~/autonomo_servicio.sh
sudo cp jetson_config/amr-autonomo.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now amr-autonomo
```

---

## 6. Problemas conocidos y diagnóstico

- **El motor recibe acelerador pero el carro no avanza** (`physical_stop`) — **causa encontrada el 8 dic:**
  falla de **cableado entre el nodo del tren motriz y el Controlador AMR1**, no de software.
  - Alex encontró que el **cable naranja de reversa** (nodo pin 11 → "Reverse") no hacía contacto.
  - El **PWM del acelerador** (blanco del lado del controlador, amarillo del nodo, pin A1) se quedó fijo en
    **2.1 V** al acelerar (debe ir de ~0 a ~3 V): revisar también ese cable.
  - Conectores (ver `diagnostico/conectores_controlador_AMR1.png`): **PWM / 5V / GND**, **L1 / L2 / GND**
    (L1 = pin 12 siempre activo), **Reverse / GND** (pin 11; adelante = LOW), relé **Input 48V / GND / Enable** (pin 4).
  - La telemetría NO puede ver esto: el "eco" del nodo (0x301) solo confirma la orden recibida, no lo que sale del pin.
  - Prueba: carro en soportes, CH7 en alta, adelante/reversa/adelante varias veces moviendo los cables;
    medir PWM (blanco) contra GND (negro): debe subir al acelerar; rojo contra negro ≈ 5 V (controlador encendido).
  - Nota: en el nodo las marchas son fijas (L1 HIGH, L2 LOW); CH7 / `MARCHA_ALTA` solo cambian el tope de
    acelerador de la Feather (60 % o 100 %), no la marcha del controlador.
- **"radio=NO"**: la Feather no recibe el control (control apagado/lejos/sin enlace). Con v3.7 eso
  frena el carro (correcto).
- **Dirección con volantazos** (de 1 % a 99 %): falta afinar el control (pendiente).
- **Algo bajo y delgado** (< 0.8 m, ancho de cono: mochila, perro chico) se toma como cono y no frena.
- Logs de cada corrida en la Jetson: `~/Workspaces/AMR_Tec_1/amr_firmware/rebe/autonomo_logs/<fecha>_real/`
  (`enlace.jsonl` = telemetría completa de la Feather, `pasos.csv` = estado del control).
- Diagnóstico en vivo: líneas `DIAG` (por qué está detenido; `CHOCA` = con qué choca cada trayectoria).

---

## 7. Servicio `amr-autonomo` (Jetson)

```bash
systemctl status amr-autonomo          # estado
sudo systemctl restart amr-autonomo    # reiniciar (tras cambiar variables)
sudo systemctl disable --now amr-autonomo   # desactivar
tmux attach -t autonomo                # ver en vivo
```

---

# Historial: correcciones del 6 de diciembre de 2026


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
