# Reporte final: cambios al AMR Tec 1 (6 a 8 de diciembre de 2026)

Resumen de **todo lo que se movió**. El detalle paso a paso, con cómo deshacer cada cosa, está en
`BITACORA_CAMBIOS_JETSONS.md` (laptop) / `BITACORA_CAMBIOS.md` (GitHub).
Código y firmware: https://github.com/Gabrysaid/AMR_Tec_1_correcciones

---

## 1. Placas Feather (firmware)

| Placa | Antes | Ahora | Respaldo previo |
|---|---|---|---|
| Intérprete (S/N DF643CF0138D4A37) | v2.9.2 | **v3.7** | flash completa antes de **cada** cambio, en `~/respaldos_firmware/` de traxxas |
| Nodo tren motriz (DF643CF0135E3837) | v2.5 | v2.5 (sin cambios) | copia leída el 6 dic |

Versiones del intérprete: v3.1 (JSON + OLED en core 1) → v3.3 (watchdog 250 ms) → v3.3+drenar (no
perder respuestas CAN) → v3.4 (CH4 manda; reversa 80 %) → v3.5 (pantalla "AUTO") → v3.6 (**CH4 en
medio = AUTO**, extremos = manual) → v3.7 (**radio perdido aunque el receptor siga mandando cuadros**).

## 2. Jetson traxxas-desktop (192.168.1.100)

- **Código del repo** `~/Workspaces/AMR_Tec_1`, rama `fase1-sin-can`: commits locales a nombre de
  Gabrysaid `77d3a38`, `5d6cfcb`, `ce8e7c3`, `f14ec9c` (6 dic) y `696f051` (8 dic). **Sin push** al repo
  del profesor.
- **Servicio nuevo** `amr-autonomo` (systemd): al prender deja el programa esperando el control.
  Archivos `~/autonomo_con_control.sh`, `~/autonomo_servicio.sh`, `/etc/systemd/system/amr-autonomo.service`.
- **Hora automática**: chrony toma la hora de la laptop (`/etc/chrony/sources.d/laptop-amr.sources`) +
  fake-hwclock. Pendiente: pila del RTC (`sudo hwclock -w` cuando llegue).
- `~/.bashrc` corregido (con permiso; diff en GitHub `jetson_config/bashrc_traxxas.diff`).
- Modo de energía: se probó 25 W y se regresó a **15 W**.
- Scripts de apoyo: `~/medir_relacion_engranes.py`.

## 3. Jetson ds-j2 (192.168.1.101)

- ZeroTier desactivado (con permiso). Sigue la hora de traxxas.

## 4. Laptop

- Perfil de red `AMR-switch` (192.168.1.50 en enp6s0), servidor de hora chrony
  (`/etc/chrony/conf.d/amr-servidor-hora.conf`) y regla ufw 123/udp en enp6s0.
- `~/sincronizar_hora_jetsons.sh`, `~/PR_autonomo67.md` (texto del PR, sin publicar).

## 5. Qué hace ahora el modo autónomo

- Arranca y se rearma **solo con el control** (CH4 arriba → en medio, hombre muerto sostenido).
- Va a 0.5 m/s por el **carril derecho**; **conos = referencia** (no frenan); personas/objetos frenan.
- Cono vs. persona **por altura** (LiDAR > 0.8 m = obstáculo siempre, aunque la cámara diga cono).
- Mapa siempre actualizado; ignora lo que está a los lados/atrás; se **reacomoda solo** si queda girado.
- Firmware frena si se pierde el radio (también en modo "mantener" del receptor).

## 6. Errores que encontré y corregí (los míos incluidos)

- Del código original: LiDAR leído a 1 Hz (detección de vueltas), verificación que no esperaba a la
  cámara, firmware sin JSON, respuestas CAN perdidas, calibración de dirección vieja en la rama de la
  Jetson, planeador que nunca salía de WAIT (curvatura mal calculada), recta de conos que cruzaba al
  carro, corredor rígido, mapa que nunca olvidaba lo de los lados, fusión donde la cámara podía
  convertir a una persona en "cono".
- **Míos, ya corregidos:** rearme por CH4 que no limpiaba el watchdog (lo hacía antes de leer la
  telemetría); `realinear()` dejaba el plan vacío y el programa tronó; un momento en que los conos por
  LiDAR podían tapar a una pierna (resuelto con la regla de altura).

## 7. Pendientes

1. **Medir la relación motor:rueda** (`RELACION_ENGRANES = 1.0 PENDIENTE`): el encoder marca ~4× la
   velocidad que estima el programa; probable causa de los tirones de velocidad y volantazos.
   Script listo: `~/medir_relacion_engranes.py` (5 m marcados en el piso).
2. **Motor que deja de empujar — causa encontrada (8 dic, laboratorio): cableado nodo → controlador.**
   Cable naranja de reversa sin contacto (Alex) y PWM fijo en 2.1 V al acelerar. Falta arreglar el cable,
   volver a medir el PWM y probar en soportes. Detalle y conectores en README §6 y `diagnostico/`.
3. Afinar la dirección (volantazos) después del punto 1.
4. Mover los ajustes de `correr_autonomo67.py` a sus módulos (después de la entrega).
5. Pila del RTC; PR al repo del equipo (lo publica el usuario).
