#!/usr/bin/env python3
"""Mide la relación motor:rueda con una distancia marcada en el piso (Claude, 2026-12-08).
Uso (el puerto /dev/interprete debe estar libre: sudo systemctl stop amr-autonomo):
  python3 ~/medir_relacion_engranes.py inicio          # carro en la marca de salida
  (avanzar con el control, despacio y derecho, hasta la marca de llegada)
  python3 ~/medir_relacion_engranes.py fin 5.0         # 5.0 = metros medidos con cinta
"""
import json, math, sys, time, serial
PPR, RADIO = 10200, 0.288                        # pulsos por vuelta del MOTOR, radio de la rueda [m]
F = "/tmp/relacion_engranes_inicio.json"

def leer(seg=1.5):
    s = serial.Serial("/dev/interprete", 115200, timeout=0.05); t0 = time.time(); buf = b""; last = None
    while time.time() - t0 < seg:
        buf += s.read(8192); *ls, buf = buf.split(b"\n")
        for l in ls:
            if l.startswith(b"{"):
                try: last = json.loads(l)
                except Exception: pass
    s.close()
    return last["sens"]["pulsos"], last["sens"].get("dist")

if sys.argv[1] == "inicio":
    p, d = leer(); json.dump({"p": p, "d": d}, open(F, "w")); print("inicio: pulsos", p, "| dist placa", d)
else:
    metros = float(sys.argv[2]); a = json.load(open(F)); p, d = leer()
    dp = abs(p - a["p"]); vueltas_rueda = metros / (2 * math.pi * RADIO)
    print("pulsos: %d | vueltas de rueda en %.2f m: %.3f" % (dp, metros, vueltas_rueda))
    print("RELACION_ENGRANES (vueltas motor por vuelta de rueda) = %.3f" % (dp / PPR / vueltas_rueda))
    print("pulsos por metro = %.0f" % (dp / metros))
    if d is not None and a["d"] is not None: print("la placa de sensores dice %.2f m (factor %.3f)" % (d - a["d"], metros / max(abs(d - a["d"]), 1e-6)))
