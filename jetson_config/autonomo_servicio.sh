#!/bin/bash
# Servicio amr-autonomo (creado por Claude 2026-12-08 con permiso explícito del usuario): al prender la
# Jetson deja el programa autónomo ESPERANDO el control. Arranca SOLO cuando el operador pasa CH4 de
# manual (arriba o abajo) a AUTO (centro) con el hombre muerto sostenido (ese gesto también rearma el watchdog); al terminar una
# corrida vuelve a esperar. Ver en vivo: tmux attach -t autonomo  (salir sin cerrar: Ctrl+b y luego d)
# Desactivar: sudo systemctl disable --now amr-autonomo
export EN_BUCLE=1 REARME_POR_CH4=1 FORZAR=1 CONOS_SOLO_CAMARA=0 VEL=0.5 DIST=0 DURACION=3600
sleep 15     # dar tiempo a la red del LiDAR y a la cámara al arrancar
while true; do
  bash ~/autonomo_con_control.sh
  echo "=== $(date +%T) esperando otra vez el control ==="; sleep 3
done
