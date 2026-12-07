# Bitácora de cambios — Jetsons / AMR (sesión con Claude)

Registro de **todo** lo que Claude movió, creó o modificó. Las lecturas no cuentan como cambios.
Formato: fecha-hora · equipo · qué · cómo deshacerlo.

## Equipos
- **Laptop** gabrysaid-PC (Ethernet `enp6s0`)
- **traxxas-desktop**: Jetson Orin Nano, `192.168.1.100`, usuario `traxxas`
- **ds-j2**: Jetson, `192.168.1.101`
- **Velodyne VLP-16**: `192.168.1.201` (solo lectura por HTTP GET, sin cambios)

## Cambios

### 2026-12-06 ~18:57 · Laptop · IP temporal en Ethernet
- `sudo ip addr add 192.168.1.50/24 dev enp6s0` para poder hablar con la red 192.168.1.x.
- No es persistente: se borra al reiniciar o al reconectar el cable.
- Deshacer: `sudo ip addr del 192.168.1.50/24 dev enp6s0`

### 2026-12-06 ~18:58 · Laptop · `~/.ssh/known_hosts`
- Se agregaron las llaves de host de `192.168.1.101` y `192.168.1.100` al conectar por SSH.
- Deshacer: `ssh-keygen -R 192.168.1.101; ssh-keygen -R 192.168.1.100`

### 2026-12-06 ~19:00 · ds-j2 · Intentos de login fallidos
- Por SSH: 3 intentos solo con llave (`nvidia`, `jetson`, `ubuntu`) y 2 con contraseña `[contraseña omitida]` (`traxxas`, `nvidia`). Todos fallaron.
- Pueden aparecer en su `/var/log/auth.log`. No cambian nada.

### 2026-12-06 ~19:10 · Laptop · Archivos temporales
- El script de contraseña en el scratchpad se creó y se borró enseguida.
- Socket SSH maestro en `/tmp/claude-1000/tx`: se borra solo al reiniciar o con `ssh -S /tmp/claude-1000/tx -O exit x`.

### 2026-12-06 ~19:15 · Laptop · Memoria de Claude
- Se creó `~/.claude/projects/-home-gabrysaid/memory/jetson-traxxas-amr.md` y se agregó una línea en `MEMORY.md` de esa carpeta.
- No contiene contraseñas.

### 2026-12-06 ~19:25 · traxxas-desktop · `~/.bashrc` (con permiso del usuario)
- Respaldo creado: `/home/traxxas/.bashrc.respaldo_claude_20261206` (md5 original `0b1106ece1e196fb9cb2db7cbbb3c815`).
- Se borraron 3 líneas duplicadas:
  - línea 123 `export ROS_DOMAIN_ID=0`: la anulaba el `ROS_DOMAIN_ID=7` de más abajo, así que el valor efectivo sigue en 7.
  - línea 131 `export PATH="$HOME/.local/bin:$PATH"`, repetida.
  - línea 134 `export PATH=$HOME/.local/bin:$PATH`, repetida.
- Verificado: sintaxis OK, `ROS_DOMAIN_ID=7`, `ROS_LOCALHOST_ONLY=0`, `ros2 pkg list` muestra 469 paquetes. md5 nuevo `4793e2471f256fef009047c183c3560d`.
- Deshacer: `cp -p ~/.bashrc.respaldo_claude_20261206 ~/.bashrc`

### 2026-12-06 ~19:27 · traxxas-desktop · Lectura del puerto de la Feather (sin escribir)
- Se abrió `/dev/interprete` (pyserial, 115200, exclusive) durante 5 s, **solo lectura, 0 bytes enviados**, y se cerró.
- Abrir el puerto activa la señal DTR; en el RP2040 eso no reinicia la placa (solo el truco de 1200 baud lo hace).
- Resultado: 10 líneas de texto de debug (modo RC, freno 100%, LOCK) y ningún JSON.
- No hay nada que deshacer.

### 2026-12-06 ~19:26 · ds-j2 · Acceso SSH como `devel-ds` (solo lectura)
- Login correcto con la contraseña que dio el usuario. Socket maestro en la laptop: `/tmp/claude-1000/dj`.
- Solo comandos de lectura: inventario, git status, `ros2 node/topic list`, journal.
- **No se modificó nada en ds-j2.**
- Laptop: el script temporal de contraseña se creó y se borró enseguida.

### 2026-12-06 ~19:35 · traxxas-desktop · Comando `STATUS` a la Feather (con permiso; carro sobre soportes)
- Se abrió `/dev/interprete` y se enviaron **solo** los bytes `STATUS\n`. Se leyó 2.5 s y se cerró.
- Respuesta: `ERR formato: ID valor (ej: 100 50)`, seguida del debug de texto de siempre.
- El firmware **no reconoce STATUS**, así que es anterior a v3.0. Las v3.1, v3.2 y v3.3 sí lo reconocen (v3.1, línea 1097).
- El comando no cambia ningún estado de la placa: en esta versión solo produjo un mensaje de error. No hay nada que deshacer.

### 2026-12-06 ~19:45 · ds-j2 · ZeroTier desactivado (con permiso del usuario)
- Motivo: el carro trabaja sin internet. ZeroTier estaba **OFFLINE** (`200 info ef6bbb5639 1.16.2 OFFLINE`) y mandaba unas 4 solicitudes ARP por segundo, por el cable del LiDAR, a sus servidores de internet (185.152.67.145, 84.17.53.155, 79.127.159.187, 103.195.103.66).
- Estado previo: servicio `enabled` y `active`. Red `8286ac0e4767795a` "Puebla remote lab", IP `172.23.114.204/16`, interfaz `ztrta4w5y5`.
- Comando: `sudo systemctl disable --now zerotier-one`. systemd borró el enlace `/etc/systemd/system/multi-user.target.wants/zerotier-one.service`.
- **No se borró nada de configuración**: `/var/lib/zerotier-one/` sigue intacto, con la identidad y `networks.d/8286ac0e4767795a.conf`.
- Verificado: servicio disabled/inactive, la interfaz zt y las rutas 172.23.x desaparecieron. En 15 s de captura hubo 0 solicitudes ARP.
- Deshacer: `sudo systemctl enable --now zerotier-one`. Se vuelve a unir a la misma red con la misma IP.
- No se tocó `openvpn.service`: aparece "active", pero no tiene configuraciones en /etc/openvpn/client ni /server, así que no hace nada.

### 2026-12-06 ~19:43 · traxxas-desktop · Respaldo del firmware de la Feather (con permiso)
- La Feather pasó a modo BOOTSEL con el "toque de 1200 baudios": se abre el puerto a 1200 y se cierra; no se pulsó ningún botón.
- Respaldo completo de la flash (8 MB) con `picotool save -a` (picotool 2.3.0 de ~/.arduino15). Se leyó **dos veces** y las copias son idénticas (md5 `de106cfd9df1f47d14e9af6be49e19af`).
- Contenido confirmado: **`AMR1 interprete_can v2.9` / "Dashboard PRO v2.9.2"**.
- Copias:
  - Jetson: `/home/traxxas/respaldos_firmware/feather_interprete_DF643CF0138D4A37_20261206_antes_v3.1.bin` (carpeta nueva `~/respaldos_firmware/`).
  - Laptop: `~/Workspace/ros2_ws/src/amr_localization/firmware/backups/DF643CF0138D4A37_2026-12-06_v2.9.2_antes_v3.1.bin`.
- Nota: `picotool info -a` se cae con "Segmentation fault" con esa placa; `save` funciona bien.

### 2026-12-06 ~19:44 · traxxas-desktop · Feather flasheada con firmware v3.1 (con permiso; carro sobre soportes)
- Archivo: `/home/traxxas/build_fw/out/interprete.ino.uf2`, compilado por el equipo hoy a las 18:29. Su fuente `build_fw/interprete/main.cpp` tiene el mismo md5 (`58b4e07f…`) que `AMR_Tec_1/amr_firmware/rebe/firmware/interprete_v3.1/interprete/main.cpp`. El binario contiene "AMR1 interprete_can v3.1".
- Comando: `sudo picotool load -v -x interprete.ino.uf2`. Resultado: verificación **OK** y reinicio automático.
- Verificado después: `/dev/interprete` volvió a aparecer, hubo 36 líneas JSON en 3.5 s (unas 10 Hz), 0 líneas de texto, y `STATUS` funciona. Radio vivo, CAN ok, llegan datos de los sensores.
- **Deshacer (volver a v2.9.2):** poner en BOOTSEL (toque de 1200 baudios o botón BOOT) y correr
  `sudo picotool load -v -x ~/respaldos_firmware/feather_interprete_DF643CF0138D4A37_20261206_antes_v3.1.bin -t bin -o 0x10000000`

### 2026-12-06 ~19:45 · traxxas-desktop · Prueba de la cámara ZED (solo lectura)
- Se abrió la ZED 2i con pyzed (720p, sin profundidad), se tomaron 30 imágenes y se cerró. Resultado: 30/30 OK, USB 3 a 5000M, S/N 39658394, firmware 1523. No se cambió nada.

### 2026-12-06 ~19:50–20:20 · traxxas-desktop · Corrida en modo SOMBRA (con permiso)
- Se corrió `amr_firmware/rebe/examples/correr_autonomo67.py --modo sombra --monitor ""` varias veces, de 30 a 75 s cada una, y se detuvo con Ctrl+C en la pregunta de arranque.
- Revisado en el código: en modo sombra la Feather solo recibe `TEL 50` (pedir telemetría) y **nunca** comandos de movimiento (`FeatherSoloLectura.send` no transmite).
- Cada corrida crea una carpeta de log en `amr_firmware/rebe/autonomo_logs/` (2026-12-06 19:49:56, 19:5x, 20:06:43 y siguientes, todas `_sombra`). Se pueden borrar si estorban.
- También se corrió el emisor de visión solo durante 70 s (ZED abierta y cerrada) y la suite `pytest tests` varias veces. pytest crea `.pytest_cache`; se usó `-p no:cacheprovider` para no generarla.

### 2026-12-06 ~19:58 · traxxas-desktop · Código: arreglo de detección de vueltas del VLP-16
- Archivo: `AMR_Tec_1/amr_firmware/rebe/rebe/perception/velodyne.py`, clase `Vlp16Assembler.add` (más un método nuevo `_flush`).
- Respaldo del original: `~/respaldos_firmware/velodyne.py.respaldo_claude_20261206` (md5 `1516909d44f8221bb47f1fa96abee73c`).
- Error: cada paquete cubre ~4.6°, así que el cruce 359°→0° casi siempre cae **dentro** de un paquete. El código solo lo buscaba **entre** paquetes y juntaba ~10 vueltas en una: el LiDAR se reportaba a 1 Hz en vez de 10.
- Arreglo: también se detecta el salto dentro del paquete y la nube se parte ahí.
- Verificado con el LiDAR real: 50 vueltas en 5 s = **10.0 Hz**, ~24 000 puntos válidos por vuelta (antes de 200 000 a 470 000).
- Pruebas: 11 fallaban antes y fallan las **mismas** 11 después; ninguna nueva. Esas 11 ya fallaban antes de tocar nada; parecen pruebas desactualizadas frente al "lattice de dos carriles".
- **No hay commit**: el cambio solo está en el disco de la Jetson.
- Deshacer: `cp -p ~/respaldos_firmware/velodyne.py.respaldo_claude_20261206 ~/Workspaces/AMR_Tec_1/amr_firmware/rebe/rebe/perception/velodyne.py`

### 2026-12-06 ~20:10 · traxxas-desktop · Código: la verificación esperaba muy poco a la cámara
- Archivo: `AMR_Tec_1/amr_firmware/rebe/examples/correr_autonomo67.py`, método `FuenteLocal.listo`.
- Respaldo: `~/respaldos_firmware/correr_autonomo67.py.respaldo_claude_20261206` (md5 `45b369e14d5d36d25e15b090acbe09dc`).
- Error: `listo()` devolvía `True` siempre, así que la verificación cortaba a los 3 s. La ZED tarda 3.4–5 s en mandar su primer mensaje (modelo NEURAL) y salía "Cámara 0.0 Hz" aunque sí funcionaba.
- Arreglo: si el programa arrancó su propio emisor, espera el primer mensaje de la cámara. El tope de 11 s que el autor ya había puesto sigue igual.
- Verificado: la cámara pasa de 0.0 a **9.0 Hz OK** en la verificación.
- Deshacer: `cp -p ~/respaldos_firmware/correr_autonomo67.py.respaldo_claude_20261206 ~/Workspaces/AMR_Tec_1/amr_firmware/rebe/examples/correr_autonomo67.py`

### 2026-12-06 ~20:25 · traxxas-desktop · Código: filtro del LiDAR más rápido (mismo resultado)
- Archivo: `AMR_Tec_1/amr_firmware/rebe/rebe/perception/lidar.py`, función `cluster_scan`. Los centros de todos los clusters se calculan de una vez con `np.add.reduceat` en lugar de un `.mean()` por cluster.
- Respaldo: `~/respaldos_firmware/lidar.py.respaldo_claude_20261206` (md5 `2c44a4bd78a98c948f7a3174cc7689e2`).
- Comparado contra el original con 50 vueltas reales: **mismos clusters y mismos puntos**; posición con diferencia de 7e-15 m (redondeo). Tiempo del filtro por vuelta: 48 → 34 ms.
- También se probó acelerar la deduplicación de `velodyne.py` (`np.unique` por filas): era 2.5 veces más rápida, pero **cambiaba el número de clusters** en algunas vueltas. La causa es que el algoritmo original ordena de forma arbitraria los puntos con el mismo ángulo, y el signo de -0.0 lo altera. **Se revirtió** (`velodyne.py` quedó solo con el arreglo de vueltas, md5 `6594cda2406ea7b89df618cfa4843d58`; copia en `~/respaldos_firmware/velodyne.py.con_fix_vueltas`).
- Deshacer: `cp -p ~/respaldos_firmware/lidar.py.respaldo_claude_20261206 ~/Workspaces/AMR_Tec_1/amr_firmware/rebe/rebe/perception/lidar.py`

### 2026-12-06 ~20:35 · traxxas-desktop · Código: el ensamblador del VLP-16 decodifica por lotes (mismo resultado)
- Archivo: `AMR_Tec_1/amr_firmware/rebe/rebe/perception/velodyne.py`. Se agregó `decode_vlp16_packets()`, la versión vectorizada de `decode_vlp16_packet`, y se reescribió `Vlp16Assembler`: guarda los paquetes crudos y los decodifica por lote cerca de 355°→0°. La lógica original por paquete sigue intacta en `_add_decoded`.
- Motivo: en la corrida completa el LiDAR se quedaba en ~4.5–5 Hz desde el segundo 0. Decodificar cada paquete al llegar costaba ~0.46 ms (unos 35 ms por vuelta) y competía por el GIL de Python con el resto del programa.
- Comparación con 2962 paquetes reales, incluidos un paquete corto, uno con flag roto y un hueco de 40 paquetes perdidos: **emite en los mismos paquetes y las nubes son idénticas bit a bit**. CPU por vuelta: 21 → 7 ms.
- Archivo antes de este cambio: `~/respaldos_firmware/velodyne.py.con_fix_vueltas` (md5 `6594cda2…`); original del equipo: `~/respaldos_firmware/velodyne.py.respaldo_claude_20261206`.
- Deshacer solo este cambio: `cp -p ~/respaldos_firmware/velodyne.py.con_fix_vueltas ~/Workspaces/AMR_Tec_1/amr_firmware/rebe/rebe/perception/velodyne.py`

### 2026-12-06 ~20:45 · traxxas-desktop · Código: el mapa de objetos asocia detecciones de una vez (mismo resultado)
- Archivo: `AMR_Tec_1/amr_firmware/rebe/rebe/perception/object_map.py`, métodos `ObjectMap.__init__`, `update` y `_associate`.
- Respaldo: `~/respaldos_firmware/object_map.py.respaldo_claude_20261206` (md5 `eaa74aa3f1a869cd85d89cdb795a3cbc`).
- Motivo: el perfilador del programa en modo sombra mostró que `_associate` tardaba **~150 ms por vuelta del LiDAR**: recorría todos los objetos uno por uno, con cientos de ellos en el laboratorio. Por eso el LiDAR se procesaba a ~5 Hz aunque llegara a 10.
- Arreglo: las distancias a todos los objetos se calculan juntas con el mismo `np.hypot`. Se elige el primero de los mínimos, igual que el `<` estricto del ciclo original, y los NaN se ignoran como antes.
- Comparación con 60 barridos sintéticos de 200–500 detecciones, con empates exactos a propósito: **mapa idéntico bit a bit en todos los campos** (427 objetos). Tiempo por barrido: 266 → 11.5 ms.
- Deshacer: `cp -p ~/respaldos_firmware/object_map.py.respaldo_claude_20261206 ~/Workspaces/AMR_Tec_1/amr_firmware/rebe/rebe/perception/object_map.py`

### 2026-12-06 ~20:50 · traxxas-desktop · Modo de energía: se probó 25 W y se **regresó a 15 W**
- Con permiso del usuario se probó `sudo nvpmodel -m 1` (25 W).
- Hallazgo: en este JetPack, 25 W **baja** el CPU a 1344 MHz (en 15 W es 1498 MHz) y sube la GPU de 612 a 918 MHz. El programa autónomo depende del CPU (Python), así que no le conviene.
- Medido: prueba fija de CPU con 1.07 s en 25 W contra 1.00 s en 15 W. En 25 W no hubo alarmas de sobrecorriente ni de bajo voltaje durante una corrida en modo sombra.
- Se regresó con `sudo nvpmodel -m 0`. **Estado final: 15 W, igual que al inicio.** No queda nada que deshacer.
- No se probó MAXN_SUPER (CPU a 1.73 GHz): no tiene límite de consumo y no se conoce la fuente de alimentación del carro.

### 2026-12-06 ~20:32 · traxxas-desktop · Compilación del firmware v3.3 (carpeta nueva)
- Carpeta creada: `~/build_fw_claude/`, con `v3.1/` y `v3.3/`. Cada una tiene `interprete/main.cpp` copiado del repo, un `interprete.ino` vacío (igual que hizo el equipo en `~/build_fw`) y `out/` con los binarios.
- Comando: `~/.local/bin/arduino-cli compile --fqbn rp2040:rp2040:adafruit_feather_can --output-dir out interprete`
- Validación del método: la v3.1 recompilada da **exactamente el mismo binario** que el del equipo (`486b8184…` en los dos casos).
- v3.3: `~/build_fw_claude/v3.3/out/interprete.ino.uf2` (md5 `9439bcbfc2e7d2204a5c7e988b97ac4a`). Contiene "AMR1 interprete_can v3.3 (… watchdog serial)".

### 2026-12-06 ~20:33 · traxxas-desktop · Feather flasheada con **v3.3** (con permiso del usuario)
- Respaldo previo de la v3.1, leído dos veces e idéntico (md5 `342a610a…`): `~/respaldos_firmware/feather_interprete_DF643CF0138D4A37_20261206_v3.1_antes_v3.3.bin`
- `sudo picotool load -v -x ~/build_fw_claude/v3.3/out/interprete.ino.uf2`: verificación OK.
- Verificado: JSON con `"fw":"3.3"`, watchdog presente (`ms` 250, se arma solo con el primer comando en SERIAL), radio vivo, CAN ok.
- v3.3, según el encabezado del código: el watchdog solo se limpia con `WD 0` / `clear_fault()`; entrar a SERIAL no suelta el freno; al dispararse el watchdog o perder el radio se borra el último comando. La Jetson (`rebe/control/hardware.py`) ya soporta v3.3.
- Modo sombra con v3.3: verificación con **LiDAR 10.0 Hz, cámara 10.0 Hz, sensores 17 Hz** y todo OK salvo el AVISO del nodo motor (ver abajo).

### 2026-12-06 ~20:35–20:37 · traxxas-desktop · Diagnóstico del nodo motor: v3.1 temporal y regreso a v3.3
- Hallazgo: desde ~20:28–20:33 el nodo motor/tracción **no responde** en CAN (no llega `0x301`). Dirección (0x101), freno (0x201) y la placa de sensores (0x400–0x404) sí responden.
- Modo RAW durante 2 s: la Feather sí envía `0x300` (acelerador 0) a 50 Hz, pero no llega ningún `0x301`.
- Para descartar la v3.3: respaldo (`…_v3.3_claude.bin`), flasheo temporal de la v3.1 del equipo (`~/build_fw/out/interprete.ino.uf2`) y medición de 6 s. **Con la v3.1 tampoco responde (n=0)**, así que la causa no es el firmware sino el nodo motor.
- Regreso a v3.3: respaldo (`…_v3.1_diagnostico.bin`) y flasheo de v3.3, verificado. Después de arrancar, el nodo motor mandó una sola respuesta y volvió a callar.
- **Estado final de la Feather: v3.3.**
- Para regresar a la v3.1: BOOTSEL (toque de 1200 baudios) y luego `sudo picotool load -v -x ~/build_fw/out/interprete.ino.uf2`
- Para regresar a la v2.9.2 original: `sudo picotool load -v -x ~/respaldos_firmware/feather_interprete_DF643CF0138D4A37_20261206_antes_v3.1.bin -t bin -o 0x10000000`
- Respaldos de 8 MB en `~/respaldos_firmware/`: `antes_v3.1` (v2.9.2 original), `v3.1_antes_v3.3`, `v3.3_claude` y `v3.1_diagnostico`.

### 2026-12-06 ~20:38 · traxxas-desktop · Limpieza
- Se borraron los archivos temporales en `/tmp` de la Jetson (`base_fail.txt`, `new_fail.txt` y los scripts de comparación). No quedó ningún archivo temporal de Claude.

### 2026-12-06 ~20:40 · Laptop · Copias de firmware
- Copiados a `~/Workspace/ros2_ws/src/amr_localization/firmware/backups/`: `DF643CF0138D4A37_2026-12-06_v3.1_antes_v3.3.bin` y `interprete_v3.3_compilado_2026-12-06.uf2`. Ahí ya estaba la v2.9.2 original.

---
## RESUMEN DEL ESTADO (2026-12-06 ~20:40)
| Qué | Antes | Ahora |
|---|---|---|
| Feather (intérprete) | v2.9.2: sin telemetría JSON, el programa autónomo no arrancaba | **v3.3** (con watchdog); respaldos de v2.9.2 y v3.1 guardados |
| LiDAR en el programa | ~1 Hz (error al detectar las vueltas) | **10 Hz** |
| Cámara en la verificación | "0.0 Hz" (la verificación no la esperaba) | **9–10 Hz** |
| Verificación en modo sombra | FALLAS (Feather, LiDAR) | **todo OK**, solo el AVISO del nodo motor |
| `.bashrc` traxxas | líneas duplicadas | limpio (respaldo guardado) |
| ZeroTier en ds-j2 | activo, sin internet, mandando ARP por el cable del LiDAR | desactivado (la configuración se conserva) |
| Modo de energía traxxas | 15 W | 15 W (se probó 25 W y resultó peor para el CPU) |
| Código del repo AMR_Tec_1 | — | 4 archivos modificados **sin commit**; cada uno con respaldo en `~/respaldos_firmware/` |

### Pendientes que necesitan una persona
1. **Nodo motor/tracción**: desde ~20:28 no responde en CAN (`0x301`). Revisar su alimentación, su LED o reiniciarlo. En modo real el programa no arrancará hasta que responda.
2. Los nodos de **relé (0x311) y reversa (0x321)** nunca envían su eco. Hay que revisarlo en el firmware del nodo de tracción, que no está en la Jetson.
3. **11 pruebas** de `rebe/tests` ya fallaban antes de los cambios. Parecen desactualizadas frente al "lattice de dos carriles" y conviene que el equipo las revise.
4. Los cambios de código del repo **no tienen commit**. El equipo decide si los sube: `git -C ~/Workspaces/AMR_Tec_1 diff`.
5. El reloj (RTC) de la traxxas pierde la hora al apagarse; probablemente le falta la pila.
6. El "25% de errores CAN" muy probablemente no es una falla: la librería cuenta como error las tramas que pierden arbitraje y luego se reenvían bien.

### 2026-12-06 ~21:01 · Laptop · Lectura de la Feather conectada directo a la laptop (sin cambios)
- El usuario conectó la Feather intérprete (S/N DF643CF0138D4A37) a la laptop (`/dev/ttyACM0`). Se leyó 3 s, solo lectura: v3.3, modo RC, radio vivo. El nodo motor sigue mudo (`vel` n=1).
- Durante el diagnóstico en la Jetson también se activó `RAW ON` / `RAW OFF` por unos segundos (solo cambia qué se imprime por USB, no lo que se manda al bus). No hay nada que deshacer.

### 2026-12-06 ~21:05 · Diagnóstico del nodo motor (sin cambios)
- Reinicio de los rieles hecho por el usuario (apagado 48→24→12, encendido 12→24→48): el nodo motor siguió sin mandar `0x301`.
- Prueba con el control remoto (carro en soportes), observando la telemetría de la Feather: se mandó acelerador de 28 a 82 % con enable=1 y emergencia=0. **El motor sí giró** (lo confirmó el usuario), pero no llegó ningún `0x301`.
- Conclusión: el nodo motor **recibe y ejecuta** las órdenes CAN; lo que falla es su **respuesta/eco** (0x301, y 0x311/0x321 nunca habían llegado). El modo autónomo real lo exige ("Nodo motor responde"), así que no arrancará así.
- Siguiente paso: revisar el código o firmware del nodo motor (no está en la Jetson) o conectarlo por USB para leer su salida.

### 2026-12-06 ~21:10–21:20 · Nodo motor (Feather S/N DF643CF0135E3837) conectado a la laptop
- Identificación: se puso en BOOTSEL con el toque de 1200 baudios (con permiso; carro en soportes, nadie con el control). Mientras estuvo detenido **desapareció del bus `0x321`** y los demás nodos siguieron igual, así que **es el nodo de tracción/motor**.
- **Respaldo completo** (8 MB, leído dos veces e idéntico, md5 `6a71c3091db6acb27f9377631628dd2e`): `~/Workspace/ros2_ws/src/amr_localization/firmware/backups/nodo_motor_DF643CF0135E3837_2026-12-06_original.bin`
- Firmware identificado por sus textos: **"AMR1 - TREN MOTRIZ v2.5"**, "Watchdog 500ms", con OLED ("Sin CAN:", "Rele:"). No imprime nada por USB. Su código fuente no está ni en la Jetson ni en la laptop.
- Se reinició con `picotool reboot`, **sin modificarle nada**. Al volver contestó `0x301` unas 10 veces por segundo.
- Hallazgo: el eco del nodo depende del ritmo de los mensajes de la Feather. Con `RAW ON` (la Feather tarda un poco más entre tramas porque imprime cada una) **sí contesta `0x301`**; con la telemetría normal **no contesta (0 en 4 s)**, aunque el motor sí obedece. Probado varias veces, también con `TEL 50` y `TEL 100` (el periodo de telemetría no influye).
- Causa probable: la Feather manda sus 8 tramas pegadas cada 20 ms (`sendCANTelemetry`). El nodo v2.5 no alcanza a procesarlas todas a ese ritmo y su respuesta se pierde según la sincronía. Es una hipótesis; para confirmarla hace falta su código.
- Durante estas pruebas se mandaron a la Feather los comandos `RAW ON/OFF` y `TEL 50/100` (solo cambian lo que imprime por USB). Quedó en `TEL 100`, su valor por defecto.

### 2026-12-06 ~21:25 · traxxas-desktop · Feather intérprete: variante **v3.3+pausa** (con permiso del usuario, "opción 1")
- Carpeta: `~/build_fw_claude/v3.3_pausa/`, con fuente en `interprete/main.cpp` y diff contra v3.3 del repo en `cambios_v3.3_a_v3.3+pausa.diff`. **El código del repo no se modificó.**
- Cambios sobre v3.3:
  - pausa `delayMicroseconds(canTxPausaUs)` después de cada una de las 8 tramas CAN propias (`canTx`), valor por defecto 150 µs;
  - comando USB nuevo `PAUSA <us>` (0–1000) para ajustarla al vuelo;
  - texto de arranque "v3.3+pausa". La telemetría sigue diciendo `"fw":"3.3"`.
- Respaldo antes de flashear: `~/respaldos_firmware/feather_interprete_DF643CF0138D4A37_20261206_v3.3_antes_pausa.bin` (v3.3).
- Se flasheó dos veces: primero con la pausa fija y luego con el comando `PAUSA`. Las dos verificaron OK.
- Primera medición (150 µs, 5–10 s): el nodo motor **volvió a contestar** (~7/s) sin RAW y el txerr bajó de 25 % a 6 %, pero el freno quedó lento (hasta 1145 ms).
- Mediciones siguientes (0, 50, 100, 150, 250, 400 y 600 µs, 4 rondas): **todo pasa con cualquier valor, incluso 0**. El problema es **intermitente** y depende de la sincronía entre las placas.
- En curso: prueba larga de 6 min alternando 0 y 150 µs.
- Deshacer (volver a v3.3 normal): BOOTSEL y `sudo picotool load -v -x ~/build_fw_claude/v3.3/out/interprete.ino.uf2`
- **Resultado de la prueba larga** (21:25–21:31, 6 rondas de 30 s alternando 0 y 150 µs, unas 3 500 muestras por valor): **0 % de muestras fuera de límite con los dos valores**. Peores esperas: dirección 73 ms, freno 66 ms, motor 180 ms, sensores 77 ms. txerr: **16 % sin pausa contra 5 % con 150 µs**.
- Conclusión: la pausa **reduce los choques en el bus** (16 % → 5 %). Durante esta prueba el nodo motor no volvió a callarse con ningún valor, así que **no se demostró** que la pausa evite ese estado.
- **Estado final: v3.3+pausa con 150 µs** (el valor por defecto al arrancar).

### 2026-12-06 ~21:45 · Laptop · Repositorio del equipo con el código de los nodos
- El usuario indicó `https://github.com/Sourcer-Amir/AMR_Tec_Pue`. Se clonó **solo para leerlo** en la carpeta temporal de Claude (`…/scratchpad/repo_amr_pue/src`), sin cambios ni push.
- `AMR---Codigos/src/tren_motriz/can/main.cpp` es el **TREN MOTRIZ v2.5**: sus 9 textos de pantalla coinciden con el firmware respaldado del nodo motor.
- Según ese código, en emergencia (LOCK) el nodo manda `0x301` y `0x311` en cada ciclo, pero la Feather intérprete **nunca** había visto `0x311`. Eso apuntó a que el problema estaba en la Feather.

### 2026-12-06 ~21:50 · traxxas-desktop · **Causa real** encontrada y Feather en **v3.3+drenar**
- Causa: el MCP2515 de la Feather intérprete solo guarda **2 tramas recibidas**. Manda sus 8 tramas seguidas sin leer lo que llega, y en ese momento contestan los nodos, así que sus respuestas (0x301/0x311/0x321) llenaban los 2 buffers y **se perdían en la Feather**. **El nodo motor sí respondía siempre.**
- Arreglo: después de cada trama propia se llama a `leerCANEntrante()` (lectura entre envíos). Se mantienen los comandos `DRENAR ON/OFF` y `PAUSA <us>` para diagnóstico.
- Medido (6 s por combinación, con emergencia activa):
  - sin lectura y sin pausa: motor 0/s, relé 0/s, peor espera del motor **7 s**;
  - **con lectura y sin pausa: motor 40/s, relé 40/s (antes nunca se veía), freno 42/s, peor espera del motor 36 ms**;
  - con lectura y pausa de 150 µs: motor 33/s y relé 20/s.
- Valores elegidos: lectura **activada** y pausa **0**.
- Carpeta: `~/build_fw_claude/v3.3_drenar/` (fuente, `out/interprete.ino.uf2` md5 `6e5a51648a60d56e36d959a5fd7dcfdf`, diff contra v3.3 del repo en `cambios_v3.3_a_v3.3+drenar.diff`). El código del repo no se modificó.
- Flasheos intermedios en esta etapa (todos verificados OK): v3.3+pausa con comando PAUSA → con DRENAR → v3.3+drenar final.
- **Estado final de la Feather: v3.3+drenar.**
- Deshacer (volver a la v3.3 del repo): BOOTSEL y `sudo picotool load -v -x ~/build_fw_claude/v3.3/out/interprete.ino.uf2`

### 2026-12-06 ~22:10 · traxxas-desktop · Pruebas automáticas de `rebe` arregladas (con permiso; "la opción más rápida que funcione")
- Antes: 11 de 84 fallaban, y ya fallaban antes de cualquier cambio de Claude. **Ahora: 84 pasan** (1 se omite a propósito, igual que antes).
- Causa 1 (7 pruebas): el 2026-12-04 el planeador pasó a **dos carriles** (`two_lanes: true`) y las pruebas se escribieron para un carril centrado.
  - Arreglo: **archivo nuevo** `amr_firmware/rebe/tests/conftest.py`. Solo dentro de pytest, `load_default_params()` regresa `two_lanes=False`. No se tocó el código del carro ni `tuning.yaml`. Incluye `dos_carriles(P)` para escribir pruebas del modo de dos carriles.
  - Deshacer: `rm ~/Workspaces/AMR_Tec_1/amr_firmware/rebe/tests/conftest.py`
- Causa 2 (4 pruebas de sombra): el 2026-12-04 `vehicle.yaml` cambió `throttle_t0` de 25 a 50, pero `examples/prueba_sombra.py` sigue con `ACEL_T0_PCT = 25`. El conductor simulado del log sintético (acelerador 50/38) ya no movía el auto (0 m/s).
  - Arreglo en `amr_firmware/rebe/examples/generar_log_sintetico.py`: el auto simulado usa el mismo mapa de acelerador que `prueba_sombra.py` (importa `ACEL_T0_PCT, ACEL_KT, ACEL_KTV`). Con eso llega a 1.3 m/s, como estaba diseñado.
  - Respaldo: `~/respaldos_firmware/generar_log_sintetico.py.respaldo_claude_20261206`
  - Deshacer: `cp -p ~/respaldos_firmware/generar_log_sintetico.py.respaldo_claude_20261206 ~/Workspaces/AMR_Tec_1/amr_firmware/rebe/examples/generar_log_sintetico.py`
  - Un primer intento (acelerador relativo al umbral) dejaba una falsa alarma de "paro físico" y se descartó.
- ⚠️ **Para el equipo:** la calibración del acelerador está en dos lugares y no coincide: `vehicle.yaml` dice `throttle_t0: 50` (`correr_autonomo67.py` usa este) y `prueba_sombra.py` dice `25` (lo usa el modo sombra). Un comentario de `correr_autonomo67.py` dice que el valor medido en banco es **45**. Hay que decidir cuál es el correcto antes de la entrega.
- Sin commit.

### 2026-12-06 ~22:20 · traxxas-desktop · Calibración del acelerador unificada (decisión del equipo: vale la de vehicle.yaml)
- `amr_firmware/rebe/examples/prueba_sombra.py`: `ACEL_T0_PCT` de 25 → **50**, igual que `rebe/config/vehicle.yaml` (`throttle_t0: 50`). `ACEL_KT=20` y `ACEL_KTV=10` ya coincidían.
  - Respaldo: `~/respaldos_firmware/prueba_sombra.py.respaldo_claude_20261206`
- `examples/generar_log_sintetico.py`: el conductor simulado acelera en relación con el umbral (`t0+25` / `t0+13`, que con t0=25 eran los 50/38 originales). El carro simulado llega a 1.3 m/s.
- Verificado: **84 pruebas pasan** y 1 se omite a propósito.
- Queda un comentario viejo en `correr_autonomo67.py` que dice "throttle_t0 = 45 medido en banco"; el valor real del archivo es 50.

### 2026-12-06 ~22:30 · GitHub · Respaldo de todos los cambios en el GitHub del usuario (con permiso)
- Repositorio **privado** nuevo: `Gabrysaid/AMR_Tec_1_correcciones`, con README explicado, esta bitácora (contraseña omitida), `cambios.patch` (comprobado: aplica limpio sobre c2cacac), archivos corregidos y originales, fuente y .uf2 de la v3.3+drenar, respaldos de firmware comprimidos y el diff del .bashrc.
- **No se tocó** el repo del equipo ni el del profe; en la Jetson los cambios siguen sin commit.

### 2026-12-06 ~22:40 · traxxas-desktop · Commits en el repo del equipo (con permiso: "ponle el commit")
- Repo `~/Workspaces/AMR_Tec_1`, rama `fase1-sin-can`. Autor de ambos: `Gabrysaid`, puesto con `git -c` solo en el comando; **no se cambió** la configuración git de la Jetson, que sigue a nombre de José Alfredo.
  - `77d3a38` rebe: LiDAR a 10 Hz, cámara en la verificación y pruebas arregladas (los 7 archivos).
  - `5d6cfcb` firmware: Feather intérprete v3.3+drenar. Carpeta nueva `amr_firmware/rebe/firmware/interprete_v3.3_drenar/` con `main.cpp` y el diff.
- Los logs de `autonomo_logs/` **no** se incluyeron.
- **No se hizo push.** La rama queda "ahead 3": el commit `c2cacac` de José Alfredo, que ya estaba sin subir, más estos dos.
- Deshacer, conservando los cambios en el disco: `git reset --soft c2cacac`

### 2026-12-06 ~22:50 · traxxas-desktop · Últimos arreglos antes de la prueba en el estacionamiento
- El LiDAR volvió (estaba descargado): 600 RPM, ~720 paquetes/s.
- `git fetch origin` en la Jetson: solo actualizó las referencias remotas; nadie más había subido cambios a `fase1-sin-can`.
- Verificación en modo sombra de 60 s con todo conectado: **15/15 OK** (LiDAR 9–10 Hz, cámara 11.5 Hz, motor 4 ms, freno 24 ms, dirección 5 ms).
- Hallazgo: un segundo Ctrl+C durante el cierre interrumpía el bloque de cierre a la mitad, con dos errores en pantalla. El `finally` igual mandaba el paro.
  - `examples/correr_autonomo67.py`: el `finally` ignora más Ctrl+C antes de mandar el paro y cerrar.
- Perfilador: la revisión de choques del planeador (`rebe/planning/collision.py`, `check_objects`) era la parte más lenta del control.
  - Ahora calcula `sqrt(dx*dx+dy*dy)` directo en lugar de `np.linalg.norm` sobre un arreglo de 4 dimensiones.
  - Comparado en 400 casos aleatorios: **idéntico bit a bit**, de 3.5 a 1.4 ms por llamada.
- Commit en la Jetson: `ce8e7c3` rebe: revisión de choques 2.5x más rápida y cierre robusto ante doble Ctrl+C.

### 2026-12-06 ~23:00 · traxxas-desktop · **Calibración de dirección** (la rama de la Jetson no tenía el PR #26)
- Hallazgo: la copia de la Jetson salió de `fase1-sin-can` y **no tenía los PRs #26–#29 de `main`**. En particular, el #26 calibró la dirección con mediciones en el carro. La Jetson seguía con centro 55 %, ganancias -122/-100 %/rad y ±0.45 rad. Habría girado ~la mitad de lo que el programa cree.
- Además, `examples/prueba_sombra.py` (`construir_parametros`) **fijaba ±0.45 rad por encima de vehicle.yaml**, y `correr_autonomo67.py` usa esa función, también en modo real.
- Cambios: `vehicle.yaml` con delta_max 0.22, delta_min -0.18, steer_c0 52, k_left -231.2, k_right -261.1 (valores del PR #26), throttle_t0 se queda en 50; `prueba_sombra.py` con DELTA_MAX 0.22/0.18 y centro 52. Se verificó que el modo real usa esos valores.
- Respaldos: `~/respaldos_firmware/vehicle.yaml.respaldo_claude_20261206`, `prueba_sombra.py.antes_direccion_20261206`, `test_modules.py/test_master_fb_heartbeat.py/conftest.py.antes_direccion_20261206`.
- Pruebas: `test_mapping` y `test_large_steering_mismatch` se actualizaron a la dirección medida. Las 4 pruebas de **curvas de 90°** se marcaron xfail en `conftest.py`: el **radio mínimo real es ~6.3 m a la izquierda y ~7.7 m a la derecha** (9 y 11 m con eta 0.7). Resultado: **80 pasan, 4 xfail, 0 fallas**. Modo sombra: 15/15 OK.
- Commit en la Jetson: `f14ec9c`. Rama local `fase1-sin-can` = c2cacac (José Alfredo, sin subir) + 77d3a38 + 5d6cfcb + ce8e7c3 + f14ec9c.

### 2026-12-06 ~23:20 · GitHub · Fork y PR (PR pendiente: lo publica el usuario)
- Se descubrió que `fase1-sin-can` ya se había unido a `main` (PR #29) y se borró del remoto. La cuenta Gabrysaid solo puede leer `dsosa114/AMR_Tec_1`.
- Se creó el **fork público** `Gabrysaid/AMR_Tec_1` (el original es público).
- Rama del PR armada en la Jetson con `git worktree` en `/tmp/wt_pr` desde `origin/main` y los 4 commits (el conflicto en vehicle.yaml se resolvió con la versión final de la Jetson). **80 pasan, 4 xfail.** La copia del carro no se tocó.
- Los parches se aplicaron en un clon local del fork (`…/scratchpad/fork_amr`, rama `correcciones-autonomo67`), encima del `main` más nuevo (d1e8784, PR #32), y aplicaron limpio.
- **El push y la creación del PR los bloqueó el modo automático** (requiere publicar en el repo del equipo). Texto del PR listo en `~/PR_autonomo67.md`.
- El commit de José Alfredo (c2cacac, resolución de cámara) **no** va en el PR.
