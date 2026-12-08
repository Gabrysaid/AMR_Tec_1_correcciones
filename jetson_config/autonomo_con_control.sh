#!/bin/bash
# Arranca el modo autónomo REAL cuando el operador pone el control en posición:
#   CH4 en AUTO (centro), hombre muerto (CH3) sostenido y CH5 en enable, durante 2 s seguidos (firmware v3.4).
# Luego corre la verificación completa de correr_autonomo67.py y, SOLO si pasa, confirma ARRANCAR.
# Corre UNA sola vez (no se relanza al terminar). Creado por Claude 2026-12-07 a pedido del usuario.
# Detener: soltar CH3 (paro del firmware), o en esta ventana: p+Enter (suave), q+Enter / Ctrl+C (emergencia).
VEL=${VEL:-0.5}; DIST=${DIST:-15}
source /opt/ros/humble/setup.bash; export ROS_DOMAIN_ID=7
cd ~/Workspaces/AMR_Tec_1/amr_firmware/rebe
av=""; while [ ! -e /dev/interprete ]; do [ -z "$av" ] && echo "(sin /dev/interprete: ¿Feather conectada y encendida? esperando...)" && av=1; sleep 2; done
echo "=== Esperando el control: CH4 en AUTO (centro) + CH3 sostenido + CH5 enable (2 s seguidos) ==="
python3 - <<'PY' || { echo "Cancelado."; [ "$EN_BUCLE" = 1 ] || read -p "Enter para cerrar"; exit 1; }
import json, serial, sys, time
CH4_AUTO_MAX, SBUS_ALTO = 40, 1500                    # mismos valores que correr_autonomo67.py (v3.6: centro = AUTO)
ch_pct = lambda v: (int(v) - 172) * 200.0 / (1811 - 172) - 100.0
s = serial.Serial("/dev/interprete", 115200, timeout=0.05, exclusive=True)
buf, t_ok, t_msg = b"", None, 0
import os
armado = os.environ.get("SIN_ARMADO") == "1"   # SIN_ARMADO=1: arranca aunque el control ya estuviera en posición
while True:
    buf += s.read(8192)
    *ls, buf = buf.split(b"\n")
    js = [l for l in ls if l.startswith(b"{")]
    if not js:
        continue
    try:
        d = json.loads(js[-1])
    except Exception:
        continue
    ch, r = d["radio"]["ch"], d["radio"]
    c4 = ch_pct(ch[3]); dm = ch[2] <= SBUS_ALTO and ch[4] > SBUS_ALTO
    ok = r["vivo"] and not r["fs"] and abs(c4) <= CH4_AUTO_MAX and dm
    now = time.time()
    if now - t_msg > 2:
        t_msg = now
        print(f"  radio={'vivo' if r['vivo'] else 'NO'}  CH4={c4:+.0f}% ({'AUTO' if abs(c4) <= CH4_AUTO_MAX else 'manual'})"
              f"  hombre muerto={'OK' if dm else 'no'}  -> {'LISTO' if ok else 'esperando'}", flush=True)
    if not ok:
        armado = True
    elif not armado and now - t_msg < 0.1:
        print("  !! El control YA estaba en posición: pon CH4 ARRIBA (manual) y luego otra vez EN MEDIO (AUTO)", flush=True)
    t_ok = (t_ok or now) if (ok and armado) else None
    if t_ok and now - t_ok >= 2.0:
        break
s.close()
print("=== Control en posición. Lanzando modo REAL (verificación primero) ===", flush=True)
PY
# confirmar ARRANCAR solo cuando el programa lo pida (es decir, si la verificación pasó)
( for i in $(seq 1 120); do
    sleep 0.5
    if tmux capture-pane -p -t autonomo 2>/dev/null | grep -q "Escribe ARRANCAR"; then
      tmux send-keys -t autonomo "ARRANCAR" Enter; break
    fi
  done ) &
python3 -u examples/correr_autonomo67.py --modo real --v-crucero "$VEL" --distancia "$DIST" --duracion "${DURACION:-600}" ${FORZAR:+--forzar} --monitor ""
echo "=== Terminó. No se vuelve a arrancar solo. ==="
[ "$EN_BUCLE" = 1 ] || read -p "Enter para cerrar esta ventana"
