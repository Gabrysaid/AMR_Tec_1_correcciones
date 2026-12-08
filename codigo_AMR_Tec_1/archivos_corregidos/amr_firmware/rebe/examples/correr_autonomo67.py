#!/usr/bin/env python3
"""
PROGRAMA AUTÓNOMO DE UN SOLO COMANDO — AMR TEC 1 (prueba final 67)
==================================================================
Corre en el JETSON A (Orin Nano). Todo en una sola máquina:

    VLP-16 ──Ethernet (UDP 2368, sin ROS)──┐
    ZED 2i ──USB 3.0 (emisor de visión)────┤──> JETSON A ──USB──> Feather (Intérprete v3.1)
    Feather ─USB (encoder + IMU por CAN)───┘        │                 └─CAN─> dirección / freno / motor
                                                    └──UDP──> laptop (monitor_laptop.py)

    Sistema: EKF + fusión cámara/LiDAR + lattice de dos carriles + MPC (rebe).

MODOS
    --modo simulacion   Sin hardware: auto, conos, LiDAR y cámara simulados. Sirve para
                        revisar el programa y la carga del Orin Nano en el escritorio.
    --modo sombra       El operador maneja con el RC (CH4 en RC). El sistema corre con los
                        sensores reales y registra lo que HABRÍA mandado. Nunca manda comandos.
    --modo real         El sistema maneja (CH4 en SERIAL, -100). Operador con el hombre
                        muerto (CH3/CH5) en la mano y acompañante junto a los botones de paro.

USO
    python3 examples/correr_autonomo67.py --modo simulacion
    python3 examples/correr_autonomo67.py --modo sombra
    python3 examples/correr_autonomo67.py --modo real --sin-watchdog-acepto
    opciones: --distancia 60       detenerse solo después de recorrer 60 m (0 = sin límite)
              --duracion 300       tiempo máximo [s]
              --v-crucero 0.8      velocidad del planeador [m/s]
              --monitor 192.168.1.7  IP de la laptop (estado por UDP 5010, cámara 5011)
              --sin-camara         solo LiDAR
              --emisor-externo     el emisor de visión ya está corriendo en otra terminal
              --escenario rebase|recto   (simulación) con o sin obstáculo en el carril derecho

DURANTE LA CORRIDA (escribe la letra y Enter)
    p   parar: frena suave hasta detenerse y termina
    r   rearmar después de un paro físico / percepción perdida (cuando ya es seguro)
    q   salir de inmediato (paro de emergencia)
    Ctrl+C = paro de emergencia.

ANTES DE --modo real (ver la lista que imprime la verificación)
    * Feather con v3.1 (sin watchdog): la protección si la Jetson se congela es SOLO el
      hombre muerto del RC.
    * Encoder midiendo (con pulsos = 0 el detector de paro físico frena el auto).
    * Calibración de sensores hecha (examples/calibrar_sensores.py) y pegada en
      examples/prueba_sombra.py (CAMARA_* y LIDAR_*): este programa la toma de ahí.
    * Una corrida en --modo sombra por la pista sin avisos raros.

SALIDA: autonomo_logs/<fecha>_<modo>/
    raw.jsonl     sensores, cámara y LiDAR (compatible con prueba_sombra_rc.py --replay)
    pasos.csv     estado y comandos a 10 Hz
    eventos.json  CRUISE/EVADE/STOP, paros, avisos
    enlace.jsonl  bitácora del enlace con el Feather (solo --modo real)
    emisor.log    salida del emisor de visión
    resumen.json  distancia, tiempos, errores, tasas de sensores
"""
# =============================================================================
# CONFIGURACIÓN
# =============================================================================
ANCHO_PISTA = 7.0                      # [m] separación entre las filas de conos (medida en el carro: 6.8-7.3 m, 2026-12-07)
PUERTO_FEATHER = "/dev/interprete"     # alias udev del Feather (o /dev/ttyACM0)
IP_MONITOR = "192.168.1.7"             # laptop
PUERTO_MONITOR = 5010                  # estado (JSON)
MONITOR_HZ = 5.0
PUERTO_CAMARA = 5005                   # emisor de visión -> este programa
TIMEOUT_LIDAR_S = 0.5                  # sin vueltas del LiDAR más que esto -> frenar (latido)
CAMARA_VIGENCIA_S = 1.0                # sin cámara más que esto -> aviso (sigue con LiDAR)
DEADLINE_HW_S = 0.3                    # el master debe mandar comando cada < 0.3 s (Orin Nano)
VERIFICACION_S = 3.0                   # segundos de datos para la verificación previa
CARPETA_SALIDA = "autonomo_logs"
CH4_SERIAL_MAX, CH4_RC_MIN, CH4_RC_MAX = -50, -40, 40     # (antes de v3.4)
CH4_AUTO_MAX, CH4_MANUAL_MIN = 40, 50                     # firmware v3.6: |CH4|<=40 (centro) = Jetson; extremos = manual
SBUS_ALTO = 1500

# =============================================================================
import argparse
import csv
import json
import math
import os
import dataclasses
import queue
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI.parent))
import prueba_sombra as ps                                                    # noqa: E402
import prueba_sombra_rc as psrc                                               # noqa: E402
from rebe.control import MasterController                                    # noqa: E402
from rebe.control.hardware import HardwareInterface, InterpreterSerial       # noqa: E402
from rebe.control.link_monitor import LinkParams                             # noqa: E402
from rebe.control.mapping import ActuatorMapper                              # noqa: E402
from rebe.frenet import D, DELTA, EPSI, S, V, vehicle_local_pose, wrap_angle  # noqa: E402
from rebe.perception import CONE, OBSTACLE                                   # noqa: E402


class Latido:
    """Edad del último barrido del LiDAR; el Master frena si .stale() (igual que HeartbeatMonitor)."""
    def __init__(self, timeout_s):
        self.timeout_s, self.last = timeout_s, None

    def feed(self, seq=None):
        self.last = time.monotonic()

    def age(self):
        return None if self.last is None else time.monotonic() - self.last

    def stale(self):
        a = self.age()
        return a is None or a > self.timeout_s


# =============================================================================
# Marco del punto de arranque (para el monitor y el resumen; sobrevive a las vueltas)
# =============================================================================
def instalar_marco(m):
    m._marco = (0.0, 0.0, 0.0)
    reset_original = m.ekf.reset_frame

    def reset_con_registro(s0=None, d0=0.0, new_path=None):
        s0v = float(m.ekf.x[0]) if s0 is None else float(s0)
        xo, yo, po = m.path.to_local(s0v, d0)
        X, Y, P_ = m._marco
        c, s = math.cos(P_), math.sin(P_)
        m._marco = (X + c * float(xo) - s * float(yo), Y + s * float(xo) + c * float(yo), P_ + float(po))
        return reset_original(s0, d0, new_path)
    m.ekf.reset_frame = reset_con_registro


def a_arranque(m, xl, yl):
    X, Y, P_ = m._marco
    c, s = math.cos(P_), math.sin(P_)
    xl, yl = np.asarray(xl, float), np.asarray(yl, float)
    return X + c * xl - s * yl, Y + s * xl + c * yl


def pose_arranque(m):
    xl, yl, pl = vehicle_local_pose(m.ekf.x, m.path)
    x, y = a_arranque(m, xl, yl)
    return float(x), float(y), float(m._marco[2] + pl)


class MasterReal(MasterController):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        instalar_marco(self)


class MasterSombra(psrc.MasterSombraRC):
    """Shadow: el EKF usa lo que el RC está aplicando (tx del Feather). El marco de
    arranque ya lo lleva ps.MasterSombra (mismo atributo _marco)."""


# =============================================================================
# Feather
# =============================================================================
class InterpreteFrenoPrimero(InterpreterSerial):
    """2026-12-07: no acelerar hasta que el freno MEDIDO esté suelto (<= FRENO_SUELTO_PCT).

    Al arrancar, el programa aceleraba (52-60 %) mientras el freno aún bajaba de 100 % a 0 % (~1 s):
    el motor empujaba contra el freno, el controlador de 48 V entraba en protección y el carro ya no
    avanzaba en las corridas siguientes hasta reiniciar los 48 V. Solo pone el acelerador en 0; el
    freno, la dirección y la habilitación pasan igual.
    """
    FRENO_SUELTO_PCT = 5

    # 2026-12-08: el controlador de 48 V se queda sin empujar y con el control se destraba al
    # cambiar de reversa a adelante (el nodo motriz corta 150 ms y cambia la línea de dirección).
    # Cada clear_fault() (gesto CH4 del operador) manda PULSO_REVERSA_S de "320 1" con acelerador 0
    # y luego vuelve a "320 0". Sin acelerador, el carro no se mueve. PULSO_REVERSA_S=0 lo apaga.
    PULSO_REVERSA_S = float(os.environ.get("PULSO_REVERSA_S", "0.6"))
    # Marcha alta (2026-12-08): con el control SIEMPRE avanzan en marcha alta (CH7=172, hg=1) y jala
    # bien; en autónomo se mandaba marcha baja y el motor dejaba de empujar. MARCHA_ALTA=0 = baja.
    MARCHA_ALTA = 1 if os.environ.get("MARCHA_ALTA", "1") == "1" else 0
    _pulso_hasta = 0.0

    def clear_fault(self):
        super().clear_fault()
        if self.PULSO_REVERSA_S > 0:
            self._pulso_hasta = time.monotonic() + self.PULSO_REVERSA_S
            print(">> pulso de reversa (acelerador 0) para destrabar el controlador de 48 V", flush=True)

    def _send_lines(self, c, emergency=False):
        rev = 1 if time.monotonic() < self._pulso_hasta else 0
        if rev:
            c = dataclasses.replace(c, throttle_pct=0)
        self._sent, self._sent_emergency = c, emergency
        try:
            self._write(f"100 {int(c.steer_pct)}")
            self._write(f"200 {int(c.brake_pct)}")
            self._write(f"300 {int(c.throttle_pct)}")
            self._write(f"310 {int(c.enable)}")
            self._write(f"320 {rev}")
            self._write(f"330 {self.MARCHA_ALTA}")
            if emergency:
                self._write("210 1")
        except Exception as exc:
            self.fault = f"serial error: {exc}"

    RAMPA_INICIO_PCT = 40       # 2026-12-07: el nodo motriz aplica el PWM de golpe (0 -> 60 %) y el
    RAMPA_PCT_POR_S = 20.0      # controlador de 48 V a veces se bloquea; con el control (rampa humana) no.
    _acel_prev = 0.0
    _t_prev = None

    def send(self, cmd):
        if cmd.throttle_pct > 0:
            fr = self.read_feedback().get("brake_meas_pct")
            if cmd.brake_pct > 0 or fr is None or fr > self.FRENO_SUELTO_PCT:
                cmd = dataclasses.replace(cmd, throttle_pct=0)
        now = time.monotonic()
        dt = 0.0 if self._t_prev is None else min(now - self._t_prev, 0.2)
        self._t_prev = now
        if cmd.throttle_pct > 0:
            tope = max(self._acel_prev, self.RAMPA_INICIO_PCT) + self.RAMPA_PCT_POR_S * dt
            if cmd.throttle_pct > tope:
                cmd = dataclasses.replace(cmd, throttle_pct=int(tope))
        self._acel_prev = float(cmd.throttle_pct)
        return super().send(cmd)


class FeatherSoloLectura(InterpreterSerial):
    """Abre el puerto, pide telemetría y SOLO lee. Nunca manda comandos de movimiento."""

    def __init__(self, params):
        super().__init__(params, install_handlers=False, link_params=LinkParams(enabled=False))
        self.enviados = 0
        self.ultimo = None

    def open(self):
        import serial
        self._ser = serial.Serial(self.p.port, self.p.baud, timeout=0, exclusive=True)
        self._write("TEL 50")                 # solo telemetría (funciona en cualquier modo)
        self._running = True
        self._thread = threading.Thread(target=self._leer, name="feather-ro", daemon=True)
        self._thread.start()

    def _leer(self):
        while self._running:
            with self._lock:
                self._drain()
            time.sleep(0.01)

    def send(self, cmd):
        self.ultimo = cmd
        self.enviados += 1                    # contado, NUNCA transmitido

    def emergency_stop(self):
        pass

    def close(self):
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        if self._ser is not None:
            self._ser.close()
            self._ser = None


def telemetria(hw):
    if hasattr(hw, "telemetria"):
        return hw.telemetria()
    with hw._lock:
        return hw.telemetry, hw.telemetry_rx


# =============================================================================
# Simulación (sin hardware): auto + Feather + LiDAR + cámara
# =============================================================================
class MundoSimulado(HardwareInterface):
    def __init__(self, P, escenario):
        from rebe.sim import SimConfig, VehicleSim, WorldObject, cone_corridor
        rw = getattr(P.planner, "road_width", 0.0)
        half = 0.5 * rw if rw > 0 else 3.5
        objs = cone_corridor(half_width=half, x_from=-6.0, x_to=160.0, spacing=3.0)
        if escenario == "rebase":
            objs.append(WorldObject(35.0, -0.25 * 2 * half, 0.4, OBSTACLE))
        cfg = SimConfig(lidar_fov_half_angle=math.pi, lidar_range=20.0, fov_range=15.0)
        y0 = -0.5 * half if getattr(P.planner, "two_lanes", False) else 0.0
        self.sim = VehicleSim(P, objs, (0.0, y0, 0.0), cfg)
        self.P = P
        self.lock = threading.Lock()
        self.t0 = time.monotonic()
        self.seq = 0
        self.dist = 0.0
        self.ultimo = ActuatorMapper.safe_stop()
        self._run = True
        threading.Thread(target=self._bucle, daemon=True, name="sim").start()

    def _bucle(self):
        while self._run:
            objetivo = time.monotonic() - self.t0
            with self.lock:
                while self.sim.t < objetivo:
                    v0 = self.sim.v
                    self.sim.step()
                    self.dist += v0 * self.sim.cfg.dt
            time.sleep(0.002)

    # --- HardwareInterface
    def open(self):
        pass

    def send(self, cmd):
        with self.lock:
            self.ultimo = cmd
            self.sim.apply(cmd)

    def emergency_stop(self):
        self.send(ActuatorMapper.safe_stop())

    def close(self):
        self._run = False

    def read_feedback(self):
        tel, t_rx = self.telemetria()
        return {"t_feather_ms": tel["t"], "age_s": 0.0, "mode": "SERIAL",
                "steer_meas_pct": tel["fb"]["dir"]["v"], "brake_meas_pct": tel["fb"]["brk"]["v"],
                "applied": {}, "fault": None, "raw": tel}

    # --- lo mismo que manda el Feather
    def telemetria(self):
        with self.lock:
            s, c = self.sim, self.ultimo
            t_ms = 50 * int(s.t * 20.0)         # como el Feather: una muestra nueva cada 50 ms
            self.seq = (self.seq + 1) % 256
            pulsos = int(ps.SIGNO_ENCODER * self.dist * ps.PULSOS_POR_REV * ps.RELACION_ENGRANES
                         / (2 * math.pi * ps.RADIO_RUEDA))
            yaw_deg = math.degrees(ps.SIGNO_YAW * s.psi) % 360.0
            gz = math.degrees(ps.SIGNO_GYRO_Z * s.yaw_rate)
            dir_pct = int(round(ActuatorMapper(self.P.mapping, self.P.vehicle).steer_pct(s.delta)))
        tel = {"t": t_ms, "modo": "SERIAL", "usb": 1,
               "radio": {"vivo": 1, "fs": 0, "edad": 5, "ch": [992, 992, 172, 172, 1811, 172, 992] + [992] * 9},
               "rc": {"dir": 50, "vel": 0, "brk": 0, "en": 1, "rev": 0, "hg": 0, "lock": 0},
               "tx": {"dir": c.steer_pct, "emg": 0, "emgdir": 0, "brk": c.brake_pct, "vel": c.throttle_pct,
                      "en": c.enable, "rev": 0, "hg": 0},
               "fb": {"dir": {"v": dir_pct, "edad": 10, "n": t_ms}, "brk": {"v": c.brake_pct, "edad": 10, "n": t_ms},
                      "vel": {"v": c.throttle_pct, "edad": 10, "n": t_ms}, "rele": {"v": 1, "edad": 10, "n": 1},
                      "rev": {"v": 0, "edad": 10, "n": t_ms}},
               "sens": {"edad": 20, "seq": self.seq, "perdidos": 0, "ts": t_ms, "pulsos": pulsos,
                        "dist": 0.0, "vel": 0.0, "yaw": yaw_deg, "gx": 0.0, "gy": 0.0, "gz": gz,
                        "cal": {"sys": 3, "gyr": 3, "acc": 3, "mag": 3}},
               "can": {"ok": 1, "rx": t_ms, "tx": t_ms, "txerr": 0}}
        return tel, t_ms

    def percepcion(self):
        """(cámara en marco de la cámara, LiDAR en marco del LiDAR) como los mandan los sensores."""
        with self.lock:
            cam, lid = self.sim._perception()          # marco del auto
        ce, le = psrc.extrinsecos()[:2]

        def a_sensor(e, xb, yb):
            dx, dy = xb - e.x, yb - e.y
            c, s = math.cos(e.yaw), math.sin(e.yaw)
            return c * dx + s * dy, -s * dx + c * dy
        lj = []
        for l in lid:
            x, y = a_sensor(le, l.x, l.y)
            lj.append({"x": x, "y": y, "extent": l.extent, "n": l.n_points})
        cj = []
        for c in cam:
            r = c.range if c.range is not None else 10.0
            x, y = a_sensor(ce, r * math.cos(c.bearing), r * math.sin(c.bearing))
            cj.append({"bearing": math.atan2(y, x), "label": c.label, "confidence": c.confidence,
                       "range": math.hypot(x, y)})
        return cj, lj


def hilo_sim_percepcion(cola, t0, alto, mundo, con_camara):
    k = 0
    while not alto.is_set():
        cam, lid = mundo.percepcion()
        t = time.monotonic() - t0
        cola.put((t, "lidar", {"lidar": lid}))
        if con_camara:
            cola.put((t, "camara", {"camera": cam, "latency": 0.03, "seq": k, "src": "sim"}))
        k += 1
        time.sleep(0.1)


# =============================================================================
# Sesión: alimenta al Master, registra y calcula tasas
# =============================================================================
class Sesion:
    def __init__(self, P, master, hw, salida, modo, con_camara):
        self.P, self.m, self.hw, self.modo, self.con_camara = P, master, hw, modo, con_camara
        cam_ext, lid_ext, _ = psrc.extrinsecos()
        master.fusion.cam, master.fusion.lid = cam_ext, lid_ext
        master.fusion.p.max_dt = psrc.MAX_DT_CAMARA_LIDAR
        self.hb = Latido(TIMEOUT_LIDAR_S)
        self.salida = salida
        salida.mkdir(parents=True, exist_ok=True)
        self.raw = open(salida / "raw.jsonl", "w")
        self.csv_f = open(salida / "pasos.csv", "w", newline="")
        self.csv = csv.writer(self.csv_f)
        self.csv.writerow(["t", "estado", "mpc", "s", "d", "e_psi", "v", "delta", "std_d", "dir_pct",
                           "freno_pct", "acel_pct", "d_f", "x", "y", "psi", "odometro", "paso_ms",
                           "v_encoder", "falla"])
        self._enc_prev = None
        self._t_quieto = None
        self._ts_sens = None
        self._t_tel = None
        self.v_enc = 0.0
        self.v_vo = 0.0
        self.pulsos_vistos = set()
        self.cal = {}
        self.usar_heading = ps.USAR_HEADING_IMU
        self._cam_ultimo = None
        self.t_cam = -math.inf
        self.t_lidar = -math.inf
        self.tasas = {k: deque(maxlen=200) for k in ("lidar", "camara", "sensores", "control", "vo")}
        self.usar_encoder = True          # False (--sin-encoder): la velocidad viene de la odometría visual
        self.n_conos_lidar = 0
        self.odometro = 0.0
        self.pasos_ms = deque(maxlen=600)
        self.avisos = []
        self._aviso_cam = False

    # ------------------------------------------------------------ entradas
    def tasa(self, k, ahora, ventana=2.0):
        return sum(1 for x in self.tasas[k] if ahora - x <= ventana) / ventana

    def _raw(self, t, src, data):
        self.raw.write(json.dumps({"t": round(t, 4), "src": src, "data": data}) + "\n")

    def leer_feather(self, t):
        """Toma la telemetría más nueva del Feather: encoder, giroscopio, rumbo y (sombra) el RC."""
        tel, t_rx = telemetria(self.hw)
        if tel is None or t_rx == self._t_tel:
            return tel
        self._t_tel = t_rx
        m = self.m
        if isinstance(m, MasterSombra):                 # el humano maneja: entrada = lo aplicado
            tx = tel.get("tx", {})
            if all(k in tx for k in ("dir", "brk", "vel")):
                d_, a_ = m.mapper.inverse(tx["dir"], tx["brk"], tx["vel"], float(m.ekf.x[V]),
                                          tx.get("en", 1), tx.get("emg", 0))
                m.rc_cmd = (d_, a_, t)
        s = tel.get("sens") or {}
        if "pulsos" not in s or s.get("ts") == self._ts_sens or (s.get("edad", 999) or 999) > 500:
            return tel
        self._ts_sens = s.get("ts")
        self.tasas["sensores"].append(t)
        self.cal = s.get("cal") or {}
        self.pulsos_vistos.add(int(s["pulsos"]))
        d = {"pulsos": s["pulsos"], "timestamp": s["ts"], "gz": s.get("gz", 0.0), "yaw": s.get("yaw", 0.0)}
        self._raw(t, "sensores", d)
        tm = max(t, m.ekf.t)
        p, ts = float(d["pulsos"]), float(d["timestamp"])
        if self._enc_prev is not None:
            dt = (ts - self._enc_prev[1]) / 1000.0
            if dt > 0:
                self.v_enc = (ps.SIGNO_ENCODER * (p - self._enc_prev[0]) * 2 * math.pi * ps.RADIO_RUEDA
                              / (ps.PULSOS_POR_REV * ps.RELACION_ENGRANES) / dt)
                if self.usar_encoder:
                    m.on_encoder(self.v_enc, tm)
        self._enc_prev = (p, ts)
        m.on_gyro(ps.SIGNO_GYRO_Z * math.radians(float(d["gz"])), tm)
        if self.usar_heading and self.cal.get("mag", 0) >= 2:
            m.on_imu_heading(float(wrap_angle(ps.SIGNO_YAW * math.radians(float(d["yaw"])))), tm)
        if not self.usar_encoder:
            return tel
        if abs(self.v_enc) < 0.01:
            self._t_quieto = t if self._t_quieto is None else self._t_quieto
            if t - self._t_quieto > 0.5:
                m.on_measurement("zupt", 0.0, tm)
        else:
            self._t_quieto = None
        return tel

    def evento(self, t, src, datos):
        m = self.m
        if src == "camara":
            self._raw(t, "camara", datos)
            self.tasas["camara"].append(t)
            self.t_cam = t
            lat = float(datos.get("latency", 0.0))
            tc = max(t - lat, m.ekf.t)
            cam, _ = ps.percepcion_desde_json({"camera": datos.get("camera", [])}, tc)
            self._cam_ultimo = (tc, cam)
            if "vo" in datos:
                m.on_visual_odometry(float(datos["vo"]["v"]), float(datos["vo"]["w"]), tc)
        elif src == "extrinsecos":                       # posición de sensores tomada del TF (URDF)
            from rebe.frenet import Extrinsics
            m.fusion.cam = Extrinsics(*datos["cam"])
            m.fusion.lid = Extrinsics(*datos["lid"])
            self._raw(t, "extrinsecos", datos)
        elif src == "vo":                                # odometría visual de la ZED (tópico odom)
            self._raw(t, "vo", datos)
            self.tasas["vo"].append(t)
            self.v_vo = float(datos["v"])
            m.on_visual_odometry(float(datos["v"]), float(datos["w"]), max(t, m.ekf.t))
        elif src == "lidar":
            self._raw(t, "lidar", datos)
            self.tasas["lidar"].append(t)
            self.t_lidar = t
            self.hb.feed()
            tl = max(t - float(datos.get("latency", 0.0)), m.ekf.t)
            _, lid = ps.percepcion_desde_json({"lidar": datos.get("lidar", [])}, tl)
            lo, hi = m.fusion.p.cone_extent
            self.n_conos_lidar = sum(1 for l in lid if lo <= l.extent <= hi)
            cam = []
            if self._cam_ultimo is not None and abs(self._cam_ultimo[0] - tl) <= psrc.MAX_DT_CAMARA_LIDAR:
                cam = list(self._cam_ultimo[1])
                for c in cam:
                    c.t = tl
            m.on_perception(cam, lid, tl)

    # ------------------------------------------------------------ control
    def paso(self, t):
        m = self.m
        t0 = time.perf_counter()
        st = m.step(max(t, m.ekf.t))
        ms = 1e3 * (time.perf_counter() - t0)
        self.pasos_ms.append(ms)
        self.tasas["control"].append(t)
        del m.log[:-20]                                  # memoria acotada (el detector usa el último)
        self.odometro += max(float(st.x[V]), 0.0) / self.P.rates.control
        if self.con_camara and t - self.t_cam > CAMARA_VIGENCIA_S and t > 5.0:
            if not self._aviso_cam:
                m.events.append((t, "camara_perdida_sigue_con_lidar"))
                self._aviso_cam = True
        else:
            self._aviso_cam = False
        self.escribir_paso(st, ms)
        return st

    def escribir_paso(self, st, ms):
        c, x, sd = st.cmd, st.x, st.std
        px, py, pp = pose_arranque(self.m)
        falla = getattr(self.hw, "fault", None) or ""
        self.csv.writerow([f"{st.t:.3f}", st.state, st.mpc_status, *(f"{v:.4f}" for v in x[:5]),
                           f"{sd[1]:.4f}", c.steer_pct, c.brake_pct, c.throttle_pct,
                           "" if st.d_f is None else f"{st.d_f:.3f}", f"{px:.3f}", f"{py:.3f}", f"{pp:.4f}",
                           f"{self.odometro:.2f}", f"{ms:.1f}", f"{self.v_enc:.3f}", falla])

    def cerrar(self, extra):
        self.raw.close()
        self.csv_f.close()
        ev = [[v.tolist() if isinstance(v, np.ndarray) else v for v in e] for e in self.m.events]
        (self.salida / "eventos.json").write_text(json.dumps(ev, indent=1, default=str))
        pm = np.array(self.pasos_ms) if self.pasos_ms else np.zeros(1)
        res = {"modo": self.modo, "odometro_m": round(self.odometro, 2),
               "paso_ms_mediana": round(float(np.median(pm)), 1),
               "paso_ms_p95": round(float(np.percentile(pm, 95)), 1),
               "paso_ms_max": round(float(pm.max()), 1),
               "eventos": len(self.m.events), **extra}
        (self.salida / "resumen.json").write_text(json.dumps(res, indent=1, default=str))
        return res


# =============================================================================
# Verificación previa
# =============================================================================
def ch_pct(v):
    return (int(v) - 172) * 200.0 / (1811 - 172) - 100.0


def verificar(ses, modo, args, ahora):
    """Lista de (nombre, ok, detalle, critico)."""
    r = []
    tel, t_rx = telemetria(ses.hw)
    real = modo == "real"
    if tel is None:
        return [("Feather: telemetría", False, f"nada en {PUERTO_FEATHER}", True)]
    edad = 0.0 if modo == "simulacion" else time.monotonic() - (t_rx or 0)
    r.append(("Feather: telemetría", edad < 0.5, f"última hace {edad:.2f} s", True))
    if real:
        r.append(("Firmware sin watchdog (v3.1)", "wd" in tel or args.sin_watchdog_acepto,
                  "v3.2+ con watchdog" if "wd" in tel else
                  "v3.1: si la Jetson se congela solo protege el hombre muerto (--sin-watchdog-acepto)", True))
    rad = tel.get("radio") or {}
    ch = rad.get("ch") or [0] * 16
    r.append(("Radio vivo", bool(rad.get("vivo")) and not rad.get("fs"), f"vivo={rad.get('vivo')} fs={rad.get('fs')}",
              modo != "simulacion"))
    c4 = ch_pct(ch[3]) if len(ch) > 3 else 0
    if real:
        r.append(("CH4 en AUTO (centro)", abs(c4) <= CH4_AUTO_MAX, f"CH4 = {c4:+.0f} %", True))
        dm = len(ch) > 4 and ch[2] <= SBUS_ALTO and ch[4] > SBUS_ALTO
        r.append(("Hombre muerto (CH3 sostenido, CH5 enable)", dm, f"CH3={ch[2]} CH5={ch[4]}", True))
    elif modo == "sombra":
        r.append(("CH4 en manual (arriba o abajo)", abs(c4) >= CH4_MANUAL_MIN, f"CH4 = {c4:+.0f} %", False))
    fb = tel.get("fb") or {}

    def fresco(k, lim):
        e = (fb.get(k) or {}).get("edad", -1)
        return e is not None and 0 <= e <= lim, e
    for nombre, k, lim, crit in (("Nodo dirección responde", "dir", 300, True),
                                 ("Nodo freno responde", "brk", 300, True),
                                 ("Nodo motor responde", "vel", 500, real)):
        ok, e = fresco(k, lim)
        r.append((nombre, ok, f"edad {e} ms", crit))
    s = tel.get("sens") or {}
    es = s.get("edad")
    r.append(("Placa de sensores (encoder + IMU)",
              es is not None and 0 <= es <= 300 and ses.tasa("sensores", ahora) > 5,
              f"edad {s.get('edad')} ms, {ses.tasa('sensores', ahora):.0f} Hz", True))
    if ses.usar_encoder:
        enc_ok = len(ses.pulsos_vistos) > 1 or (s.get("pulsos", 0) or 0) != 0
        r.append(("Encoder ha contado", enc_ok or modo == "simulacion",
                  f"pulsos={s.get('pulsos')}" + ("" if enc_ok else
                                                 " (nunca ha contado: empuja el auto unos cm para probar)"), real))
        if real:
            r.append(("Auto quieto", abs(ses.v_enc) < 0.05, f"v encoder {ses.v_enc:+.2f} m/s", True))
    else:
        fv = ses.tasa("vo", ahora)
        r.append(("Encoder", True, "ignorado (--sin-encoder): velocidad = odometría visual de la ZED", False))
        r.append(("Odometría visual ZED", fv >= 5, f"{fv:.1f} Hz (sin encoder es la única medida de velocidad)",
                  real))
        if real:
            r.append(("Auto quieto", abs(ses.v_vo) < 0.05, f"v odometría visual {ses.v_vo:+.2f} m/s", True))
    cal = ses.cal or (s.get("cal") or {})
    r.append(("IMU giroscopio calibrado", cal.get("gyr", 0) >= 2, f"cal {cal}", False))
    r.append(("IMU rumbo (magnetómetro)", True,
              "se usa" if cal.get("mag", 0) >= 2 and ses.usar_heading else "no se usa (mag < 2): solo giroscopio",
              False))
    can = tel.get("can") or {}
    err = (can.get("txerr", 0) or 0) / max(can.get("tx", 1) or 1, 1)
    r.append(("CAN: errores de envío", err < 0.30, f"{100 * err:.0f} % (revisar terminaciones si > 30 %)", False))
    fl = ses.tasa("lidar", ahora)
    r.append(("LiDAR VLP-16 (vueltas)", fl >= 5, f"{fl:.1f} Hz (esperado ~10)", True))
    r.append(("LiDAR ve conos", ses.n_conos_lidar >= 4, f"{ses.n_conos_lidar} clusters tamaño cono", False))
    if ses.con_camara:
        fc = ses.tasa("camara", ahora)
        r.append(("Cámara ZED (emisor)", fc >= 5, f"{fc:.1f} Hz", False))
    fit = ses.m.last_lane_fit
    if fit is not None and fit.valid:
        txt = f"centro a {fit.center_offset:+.2f} m" + (f", ancho {fit.width:.1f} m" if fit.width else " (una orilla)")
    else:
        txt = "todavía no (el auto no arranca hasta ver el carril)"
    r.append(("Carril de conos detectado", bool(fit is not None and fit.valid), txt, False))
    return r


def imprimir_verificacion(res):
    print("\n" + "=" * 78)
    print(" VERIFICACIÓN PREVIA")
    print("=" * 78)
    for nombre, ok, det, crit in res:
        marca = "OK   " if ok else ("FALLA" if crit else "AVISO")
        print(f" [{marca}] {nombre:42s} {det}")
    print("=" * 78)
    return all(ok or not crit for _, ok, _, crit in res)


# =============================================================================
# Monitor (laptop) y teclado
# =============================================================================
class Monitor:
    def __init__(self, ip):
        self.ip = ip
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if ip else None
        self.t = 0.0

    def enviar(self, ses, st, ahora, extra):
        if self.sock is None or ahora - self.t < 1.0 / MONITOR_HZ:
            return
        self.t = ahora
        m = ses.m
        px, py, pp = pose_arranque(m)
        objs = []
        for o in m.objects.confirmed():
            x, y = a_arranque(m, o.x, o.y)
            objs.append([round(float(x), 2), round(float(y), 2), 1 if o.kind == CONE else 0])
        plan = []
        if m.plan is not None:
            ss = m.plan.s[::4]
            dd = m.plan.d[::4]
            xl, yl, _ = m.path.to_local(ss, dd)
            xa, ya = a_arranque(m, xl, yl)
            plan = [[round(float(a), 2), round(float(b), 2)] for a, b in zip(np.atleast_1d(xa), np.atleast_1d(ya))]
        c = st.cmd if st is not None else None
        msg = {"t": round(ahora, 2), "modo": ses.modo, "estado": st.state if st else "VERIFICANDO",
               "mpc": st.mpc_status if st else "", "v": round(float(m.ekf.x[V]), 2),
               "d": round(float(m.ekf.x[D]), 2), "epsi": round(float(m.ekf.x[EPSI]), 3),
               "delta": round(float(m.ekf.x[DELTA]), 3), "d_f": None if m.plan is None else round(float(m.plan.d_f), 2),
               "pose": [round(px, 2), round(py, 2), round(pp, 3)], "odometro": round(ses.odometro, 1),
               "cmd": None if c is None else [c.steer_pct, c.brake_pct, c.throttle_pct],
               "objetos": objs[:300], "plan": plan,
               "tasas": {k: round(ses.tasa(k, ahora), 1) for k in ses.tasas},
               "paso_ms": round(ses.pasos_ms[-1], 1) if ses.pasos_ms else None,
               "falla": getattr(ses.hw, "fault", None),
               "eventos": [str(e[1]) for e in m.events[-6:]], **extra}
        try:
            data = json.dumps(msg).encode()
            if len(data) > 60000:
                msg["objetos"] = objs[:80]
                data = json.dumps(msg).encode()
            self.sock.sendto(data, (self.ip, PUERTO_MONITOR))
        except OSError:
            pass


def hilo_teclado(cola_tecla, alto):
    while not alto.is_set():
        try:
            linea = sys.stdin.readline()
        except Exception:
            return
        if not linea:
            time.sleep(0.2)
            continue
        cola_tecla.put(linea.strip().lower())


def iniciar_emisor(args, salida):
    if getattr(args, "sin_camara", False) or getattr(args, "emisor_externo", False) or args.modo == "simulacion":
        return None
    emisor = AQUI / "jetson_vision_emisor.py"
    cmd = [sys.executable, str(emisor), "--destino", "127.0.0.1"]
    if args.monitor and "--miniatura" in emisor.read_text(encoding="utf-8", errors="ignore"):
        cmd += ["--miniatura", args.monitor]      # solo si el emisor ya tiene esa opción
    log = open(salida / "emisor.log", "w")
    print("Arrancando emisor de visión:", " ".join(cmd))
    return subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)


# =============================================================================
# Fuentes de percepción (este programa: VLP-16 directo + emisor UDP, o simulación).
# nodo_autonomo67.py define otra fuente (tópicos ROS 2) y reutiliza todo lo demás.
# =============================================================================
class FuenteLocal:
    nombre = "local"

    def argumentos(self, ap):
        ap.add_argument("--sin-camara", action="store_true")
        ap.add_argument("--emisor-externo", action="store_true")
        ap.add_argument("--escenario", choices=["rebase", "recto"], default="rebase")

    def iniciar(self, args, P, hw, cola, teclas, t0, alto, salida):
        if args.modo == "simulacion":
            hilos = [threading.Thread(target=hilo_sim_percepcion, args=(cola, t0, alto, hw, not args.sin_camara),
                                      daemon=True)]
        else:
            hilos = [threading.Thread(target=psrc.hilo_velodyne, args=(cola, t0, alto, psrc.filtro_nube(P)),
                                      daemon=True)]
            if not args.sin_camara:
                hilos.append(threading.Thread(target=psrc.hilo_udp,
                                              args=(cola, t0, alto, PUERTO_CAMARA, "camara"), daemon=True))
        self.emisor = iniciar_emisor(args, salida)
        for h in hilos:
            h.start()

    def espera_verificacion(self, args):
        return VERIFICACION_S + (8.0 if self.emisor is not None else 0.0)    # la ZED tarda en abrir

    def listo(self, ses, ahora):
        # Con emisor propio, la ZED tarda ~4-5 s en mandar su primer mensaje (modelo NEURAL).
        # Antes devolvía True siempre: la verificación cortaba a los 3 s y la cámara salía 0 Hz.
        return self.emisor is None or len(ses.tasas["camara"]) > 0

    def publicar(self, ses, st, ahora, extra):
        pass

    def detener(self):
        if self.emisor is not None:
            self.emisor.terminate()


# =============================================================================
# Programa
# =============================================================================
def construir(args):
    # Relación motor:rueda del encoder (2026-12-08): prueba_sombra.py la deja en 1.0 (PENDIENTE; sus
    # pruebas usan logs sintéticos hechos con 1.0). Estimada con LiDAR (38 m / 820915 pulsos en 3
    # corridas) y con el EKF: ~3.85. Con 1.0 el encoder marcaba ~4x la velocidad y el EKF lo
    # descartaba -> tirones y volantazos. Medir con cinta: ~/medir_relacion_engranes.py
    ps.RELACION_ENGRANES = float(os.environ.get("RELACION_ENGRANES", "3.85"))
    P = ps.construir_parametros()
    # construir_parametros() fija los mapas de actuadores con constantes de prueba_sombra.py;
    # aquí mandan los de rebe/config/vehicle.yaml (ahí está throttle_t0 = 45 medido en banco)
    from rebe.config import load_default_params
    P.mapping = load_default_params().mapping
    # ACEL_T0 (variable de entorno): umbral del acelerador [%] para esta corrida, sin tocar vehicle.yaml
    # (2026-12-07: con la batería más baja, 60 % ya no sacaba al carro del reposo).
    if os.environ.get("ACEL_T0"):
        P.mapping.throttle_t0 = float(os.environ["ACEL_T0"])
    P.hardware.port = args.puerto
    P.hardware.deadline = DEADLINE_HW_S
    # Manejo más suave (2026-12-08; SUAVE=0 = antes): penaliza más los cambios rápidos de dirección,
    # aprieta menos el regreso al centro y retoma 1 s después de que se quita un obstáculo (antes 2 s).
    if os.environ.get("SUAVE", "1") == "1":
        P.mpc.r_ddelta = float(os.environ.get("MPC_R_DDELTA", "20.0"))
        P.mpc.q_d = float(os.environ.get("MPC_Q_D", "1.0"))
        P.planner.t_clear = float(os.environ.get("T_CLEAR", "1.0"))
    if args.v_crucero is not None:
        P.planner.v_cruise = args.v_crucero
    if args.modo == "sombra":
        P.ekf.sigma_a, P.ekf.sigma_delta_cmd = psrc.EKF_SIGMA_A_RC, psrc.EKF_SIGMA_DELTA_RC
    else:
        # construir_parametros() sube el ruido de proceso para cuando maneja un humano;
        # aquí el sistema conoce sus propios comandos: valores normales
        from rebe.config import load_default_params
        d = load_default_params().ekf
        P.ekf.sigma_a, P.ekf.sigma_delta_cmd = d.sigma_a, d.sigma_delta_cmd
    return P


def main(fuente=None, modos=("simulacion", "sombra", "real"), monitor_defecto=IP_MONITOR):
    fuente = fuente or FuenteLocal()
    ap = argparse.ArgumentParser(description="AMR TEC 1 — programa autónomo de un solo comando")
    ap.add_argument("--modo", choices=list(modos), required=True)
    ap.add_argument("--puerto", default=PUERTO_FEATHER)
    ap.add_argument("--monitor", default=monitor_defecto, help="IP de la laptop ('' = no mandar)")
    ap.add_argument("--duracion", type=float, default=600.0)
    ap.add_argument("--distancia", type=float, default=0.0, help="detenerse tras recorrer esto [m] (0 = sin límite)")
    ap.add_argument("--v-crucero", type=float, default=None)
    ap.add_argument("--sin-encoder", action="store_true",
                    help="ignorar el encoder: la velocidad sale de la odometría visual de la ZED")
    ap.add_argument("--sin-watchdog-acepto", action="store_true")
    ap.add_argument("--forzar", action="store_true", help="arrancar aunque haya FALLAS no de seguridad")
    ap.add_argument("--auto-arranque", action="store_true", help="(simulación/pruebas) no pedir ARRANCAR")
    fuente.argumentos(ap)
    args = ap.parse_args()

    modo = args.modo
    con_camara = not args.sin_camara
    P = construir(args)
    salida = Path(CARPETA_SALIDA) / f"{datetime.now():%Y%m%d_%H%M%S}_{modo}"
    salida.mkdir(parents=True, exist_ok=True)
    print(getattr(fuente, "cabecera", None) or __doc__.split("MODOS")[0])
    print(f" Modo: {modo.upper()}   cámara: {'sí' if con_camara else 'no'}   v_crucero: {P.planner.v_cruise} m/s"
          f"   salida: {salida}")

    # ---------------- hardware (en verificación SIEMPRE solo lectura)
    if modo == "simulacion":
        hw = MundoSimulado(P, args.escenario)
    else:
        hw = FeatherSoloLectura(P.hardware)
        try:
            hw.open()
        except Exception as e:
            sys.exit(f"No se pudo abrir el Feather en {args.puerto}: {e}")

    master = (MasterSombra if modo == "sombra" else MasterReal)(P, hw, require_lane_fit=True)
    # El estimador de carril solo acepta anchos entre 0.5x y 2x el nominal (16.5 m por defecto):
    # un corredor real de 4 m nunca se aceptaba y el carril salía de coches/banquetas lejanas.
    master.lane_est.p.nominal_width = ANCHO_PISTA
    master.lane_model.p.nominal_width = ANCHO_PISTA
    master.lane_model.width = ANCHO_PISTA
    # Detector de paro físico (estop.py, umbrales PENDING): con 1.5 s se disparaba al arrancar, porque el
    # freno tarda ~1 s en soltarse y el motor arranca lento desde parado. 4 s (2026-12-07).
    master.estop.p.stall_time = 6.0   # rampa de acelerador incluida
    master.estop.p.window = 4.0
    # La prueba de "falta de tracción" daba falsos positivos con el ruido del encoder (0.7->0.3 m/s a 59 %):
    # se desactiva (déficit enorme). Queda la de motor muerto (stall: 4 s acelerando sin moverse). 2026-12-07.
    master.estop.p.deficit = 1e9
    # Conos: margen 0.3 -> 0.1 m (personas/obstáculos siguen con r_safe 0.5). Giro usable 70 % -> 90 %.
    # Con el carro girado 22 grados y un cono a 1.7 m de lado, las 5 trayectorias salían inviables. 2026-12-07.
    master.p.planner.r_safe_cone = 0.1
    # 2026-12-08 (usuario: "solo parar si algo se atraviesa POR EN FRENTE"): el planificador ignora lo
    # que está DETRÁS del eje trasero (s < s_carro). Avanzando nunca se choca con eso, y la persona del
    # control parada detrás/junto a la defensa trasera bloqueaba las 5 trayectorias.
    # Mapa siempre actualizado (2026-12-08): el ObjectMap solo olvidaba lo que caía dentro de la vista
    # de la cámara, así que lo de los lados/atrás se quedaba para siempre. Ahora, en cualquier dirección:
    # obstáculos no vistos en OLVIDO_OBST s y conos no vistos en OLVIDO_CONO s se borran.
    _olvido_obst = float(os.environ.get("OLVIDO_OBST", "1.0"))
    _olvido_cono = float(os.environ.get("OLVIDO_CONO", "3.0"))
    _prune_orig = master.objects._prune

    def _prune_fresco(t, x_hat, path):
        _prune_orig(t, x_hat, path)
        master.objects.objects = [o for o in master.objects.objects
                                  if t - o.last_seen <= (_olvido_cono if o.kind == CONE else _olvido_obst)]
    master.objects._prune = _prune_fresco
    # Corredor SUAVE (2026-12-08, usuario: los conos son referencia): salirse del corredor ya no hace
    # inviable una trayectoria; el corredor solo orienta (d_pref y costos). CORREDOR_ESTRICTO=1 = antes.
    if os.environ.get("CORREDOR_ESTRICTO") != "1":
        import rebe.planning.lattice as _lat
        _lat.check_corridor = lambda *a_, **k_: (True, None)
    # Abanico de trayectorias alrededor del CARRO (2026-12-08): el modo "corridor" las ponía solo dentro
    # del tramo más angosto del corredor; con conos mal ajustados, las 5 obligaban a ir a un lado.
    # Ahora: d_carro + {0, ±1, ±2} m, reemplazando la más cercana por el carril preferido (recortado a
    # ±2 m). El costo elige. ABANICO_CORREDOR=1 = antes.
    if os.environ.get("ABANICO_CORREDOR") != "1":
        def _abanico(x_hat, world, d_pref):
            d0 = float(x_hat[1])
            ds = [d0 - 2.0, d0 - 1.0, d0, d0 + 1.0, d0 + 2.0]
            dp = float(np.clip(d_pref, d0 - 2.0, d0 + 2.0))
            k = int(np.argmin([abs(v - dp) for v in ds]))
            ds[k] = dp
            return ds
        master.behavior.lattice.terminal_offsets = _abanico
    # Esquivar estando parado (2026-12-08, usuario: "que no tenga que detenerse cada que detecta un
    # obstáculo"): en STOP/WAIT el comportamiento original solo reanuda cuando el camino recto queda
    # libre. Ahora, tras ESQUIVAR_PARADO_S detenido, si hay una trayectoria VIABLE (sin choque, curva
    # posible), la toma para rodear el obstáculo. ESQUIVAR_PARADO_S=0 lo apaga.
    _esq_s = float(os.environ.get("ESQUIVAR_PARADO_S", "1.0"))
    if _esq_s > 0:
        _bh = master.behavior
        _stopped_orig = _bh._step_stopped

        def _step_stopped_esquiva(t, x_hat, path, world, d_pref, cands, info, extra=None):
            out = _stopped_orig(t, x_hat, path, world, d_pref, cands, info, extra)
            st_ = str(getattr(out, "state", ""))
            if st_.endswith("WAIT") or st_.endswith("STOP"):
                if getattr(_bh, "_parado_desde", None) is None:
                    _bh._parado_desde = t
                viables = [c for c in (cands or []) if c.feasible]
                if (viables and t - _bh._parado_desde >= _esq_s and float(x_hat[V]) < 0.1
                        and getattr(_bh, "turn", None) is None):
                    best = min(viables, key=lambda c: c.cost)
                    _bh._parado_desde = None
                    _bh._clear_since = None
                    print(">> esquiva desde parado: rodea el obstáculo (candidata %d)" % best.index, flush=True)
                    return _bh._start(best, cands, info)
            else:
                _bh._parado_desde = None
            return out
        _bh._step_stopped = _step_stopped_esquiva
    _wv_orig = master.world_view
    _carril_der = float(os.environ.get("CARRIL_DERECHA", "1.75"))
    _min_orilla = float(os.environ.get("CARRIL_MIN_ORILLA", "1.5"))
    _conos_obst = os.environ.get("CONOS_SON_OBSTACULO") == "1"
    _frente = float(os.environ.get("IGNORAR_HASTA_FRENTE", "1.8"))   # eje trasero -> defensa delantera [m]

    def _world_view_sin_atras():
        wv = _wv_orig()
        if len(wv.obj_s) == 0:
            return wv
        # Carril derecho (2026-12-08): ir CARRIL_DERECHA m a la derecha del centro del corredor
        # (sin conos, el centro es donde arrancó el carro). 0 = centro.
        # Entre conos: nunca más cerca de CARRIL_MIN_ORILLA m de la orilla derecha del corredor.
        _s0 = float(master.ekf.x[0])
        _lo, _hi = master.lane_model.corridor(np.array([_s0]))
        master.p.planner.d_pref = min(max(float(master.lane_model.d_center) - _carril_der,
                                          float(_lo[0]) + _min_orilla), float(master.lane_model.d_center))
        # Solo cuenta lo que está MÁS ADELANTE de la defensa delantera: lo que quedó junto a la
        # carrocería (p. ej. alguien que se acercó y se fue) el LiDAR no lo ve ahí y no se borraba.
        keep = np.asarray(wv.obj_s) >= float(master.ekf.x[0]) + _frente
        # Conos = referencia del carril (corredor), NO obstáculos para frenar (usuario, 2026-12-08).
        # Con CONOS_SON_OBSTACULO=1 vuelve el comportamiento anterior.
        if not _conos_obst:
            _kinds = {o.id: o.kind for o in master.objects.objects}
            keep &= np.array([_kinds.get(i) != CONE for i in wv.obj_ids], dtype=bool)
        if keep.all():
            return wv
        sel = lambda a_: None if a_ is None else np.asarray(a_)[keep]
        return dataclasses.replace(wv, obj_s=sel(wv.obj_s), obj_d=sel(wv.obj_d), obj_r=sel(wv.obj_r),
                                   obj_rsafe=sel(wv.obj_rsafe), obj_x=sel(wv.obj_x), obj_y=sel(wv.obj_y),
                                   obj_ids=[i for i, k in zip(wv.obj_ids, keep) if k])
    master.world_view = _world_view_sin_atras
    for _o in (master.p.planner, getattr(master.behavior.lattice, "p", None)):
        if _o is not None and hasattr(_o, "eta"):
            _o.eta = 0.9
    if hasattr(master.behavior, "wall_clearance"):
        master.behavior.wall_clearance = 0.15 + 0.1
    # Pista real: filas largas de conos. Basta 1 cono por lado (el par de enfrente) para el centro y el
    # ancho; al avanzar entran más conos y el ajuste se corrige. Alcance 15 m (antes 12) (2026-12-07).
    for _lp in (master.lane_est.p, master.lane_model.p):
        if hasattr(_lp, "min_cones"):
            _lp.min_cones = 1
        if hasattr(_lp, "max_cone_range"):
            _lp.max_cone_range = 15.0
    # Cono = lo que la cámara confirma como naranja; lo que solo ve el LiDAR es obstáculo (se esquiva,
    # pero no se usa para trazar el carril). Sin cámara (--sin-camara) se deja como estaba.
    # CONOS_SOLO_CAMARA=0 (variable de entorno): también cuenta como cono lo que el LiDAR ve tamaño cono
    # (útil con poca luz, afuera y sin gente/muebles cerca). Por defecto 1.
    if con_camara and modo != "simulacion":
        master.fusion.p.cone_requires_camera = os.environ.get("CONOS_SOLO_CAMARA", "1") != "0"
        master.fusion.p.lidar_cone_min_ahead = 1.0      # conos del LiDAR solo adelante del carro...
        master.fusion.p.lidar_cone_max_lateral = 5.0    # ...y a menos de 5 m a cada lado
    if modo == "sombra":
        master.zupt_on_hold = False
    ses = Sesion(P, master, hw, salida, modo, con_camara)
    ses.usar_encoder = not args.sin_encoder
    master.heartbeat = ses.hb

    cola, alto, t0 = queue.Queue(), threading.Event(), time.monotonic()
    teclas = queue.Queue()
    fuente.iniciar(args, P, hw, cola, teclas, t0, alto, salida)
    threading.Thread(target=hilo_teclado, args=(teclas, alto), daemon=True).start()
    mon = Monitor(args.monitor or None)

    def procesar(hasta_t=None):
        while True:
            try:
                t, src, datos = cola.get_nowait()
            except queue.Empty:
                return
            if src == "error":
                print("ERROR:", datos)
            else:
                ses.evento(t, src, datos)

    # ---------------- 1) verificación previa (sin mover nada)
    espera = fuente.espera_verificacion(args)
    print(f"\nRecolectando datos para la verificación (hasta {espera:.0f} s) ...")
    t_fin = time.monotonic() + espera
    t_listo = None
    while time.monotonic() < t_fin:
        ahora = time.monotonic() - t0
        ses.leer_feather(ahora)
        procesar()
        mon.enviar(ses, None, ahora, {"verificacion": True})
        fuente.publicar(ses, None, ahora, {"verificacion": True})
        if fuente.listo(ses, ahora):                     # sensores llegando: VERIFICACION_S más y listo
            t_listo = t_listo or time.monotonic()
            if time.monotonic() - t_listo >= VERIFICACION_S:
                break
        time.sleep(0.02)
    res = verificar(ses, modo, args, time.monotonic() - t0)
    ok = imprimir_verificacion(res)
    seguridad = ("Radio vivo", "CH4 en AUTO (+100)", "Hombre muerto (CH3 sostenido, CH5 enable)",
                 "Firmware sin watchdog (v3.1)", "Auto quieto", "Feather: telemetría")
    fallas_seg = [n for n, o, _, c in res if not o and c and n in seguridad]
    if not ok and (fallas_seg or not args.forzar):
        print("No se arranca. Corrige las FALLAS" + ("" if fallas_seg else " o usa --forzar") + ".")
        alto.set()
        fuente.detener()
        hw.close()
        ses.cerrar({"arranque": False, "verificacion": res})
        return

    # ---------------- 2) confirmación y arranque
    if modo == "real" and not args.auto_arranque:
        print("\n  EL AUTO SE VA A MOVER SOLO. Hombre muerto en la mano, acompañante en su lugar.")
        print("  Escribe ARRANCAR y Enter (otra cosa cancela): ", end="", flush=True)
        try:
            resp = teclas.get(timeout=120)
        except queue.Empty:
            resp = ""
        if resp != "arrancar":
            print("Cancelado.")
            alto.set()
            fuente.detener()
            hw.close()
            ses.cerrar({"arranque": False, "cancelado": True})
            return
        # Mientras se esperaba ARRANCAR nadie vació la cola de LiDAR/cámara. Procesarla aquí, aún en
        # solo lectura: si se procesaba después de abrir el enlace real, el primer comando salía
        # tarde (> deadline de 0.3 s) y saltaba "master deadline missed" al arrancar (2026-12-07).
        procesar()
        hw.close()                                         # cerrar solo lectura -> abrir el real
        link = LinkParams(log_path=str(salida / "enlace.jsonl"))
        hw = InterpreteFrenoPrimero(P.hardware, link_params=link)
        hw.open()                                          # MODE SERIAL, TEL 50, espera telemetría
        hw.send(master.mapper.command(0.0, 0.0, 0.0, hold=True))   # freno de inmediato (v3.1 lo suelta)
        master.hw = hw
        ses.hw = hw
        while True:                                        # DESCARTAR lo que llegó mientras se abría el
            try:                                           # enlace (procesarlo aquí tardaba > 250 ms y
                cola.get_nowait()                          # disparaba el watchdog del Feather)
            except queue.Empty:
                break
        hw.send(master.mapper.command(0.0, 0.0, 0.0, hold=True))   # renovar el deadline justo antes del lazo
    print("\nCORRIENDO.  p+Enter = parar suave   r+Enter = rearmar   q+Enter / Ctrl+C = paro de emergencia\n")

    # ---------------- 3) lazo principal
    dt = 1.0 / P.rates.control
    t_sig = time.monotonic() - t0
    t_pant = 0.0
    st = None
    ultimo_cmd = None
    parando = None                                         # razón del paro suave final
    motivo_fin = "duracion"
    t_inicio = time.monotonic() - t0
    try:
        while True:
            ahora = time.monotonic() - t0
            if ahora - t_inicio > args.duracion and parando is None:
                parando = "duracion"
            ses.leer_feather(ahora)
            procesar()
            try:
                tecla = teclas.get_nowait()
            except queue.Empty:
                tecla = None
            # 2026-12-08: el OPERADOR rearma con el control: pasar CH4 de manual a AUTO (la Feather
            # cambia de RC a SERIAL) equivale a "r". También una vez al inicio cuando el lanzador
            # arrancó por ese mismo gesto (REARME_POR_CH4=1).
            if tecla is None and modo == "real" and os.environ.get("REARME_POR_CH4") == "1":
                _tel = telemetria(hw)[0] or {}
                _m = _tel.get("modo")
                _prev = getattr(main, "_modo_prev", None)
                main._modo_prev = _m
                if not getattr(main, "_rearme_inicial", False) and _m == "SERIAL" and ahora - t_inicio > 1.0:
                    main._rearme_inicial = True          # 1 s después: la telemetría (y el WD) ya llegaron
                    tecla = "r"
                    main._wd_forzar = True
                    print(">> rearme del operador: el lanzador arrancó al pasar CH4 a AUTO")
                elif _prev is not None and _prev != "SERIAL" and _m == "SERIAL":
                    tecla = "r"
                    main._wd_forzar = True
                    main._realinear = True       # a mitad de corrida: lo movieron con el control
                    print(">> rearme del operador: CH4 pasó de manual a AUTO")
            if tecla == "p" and parando is None:
                parando = "operador"
            elif tecla == "r":
                if getattr(main, "_realinear", False) and os.environ.get("REALINEAR_EN_GESTO", "1") == "1":
                    main._realinear = False
                    try:
                        realinear(master)            # gesto CH4 del operador: nuevo "adelante"
                    except Exception as exc:
                        print(">> realinear falló:", exc, flush=True)
                master.rearm()
                # gesto de CH4 del operador: SIEMPRE "WD 0" (aunque aún no se sepa que estaba enganchado;
                # si no lo estaba, el firmware solo responde "OK WD sin disparo").
                if hasattr(hw, "clear_fault") and (getattr(hw, "fault", None) or getattr(main, "_wd_forzar", False)):
                    hw.clear_fault()
                main._wd_forzar = False
                print(">> rearmado")
            elif tecla == "q":
                motivo_fin = "salida_inmediata"
                break
            if args.distancia > 0 and ses.odometro >= args.distancia and parando is None:
                parando = "distancia"
            if ahora >= t_sig:
                t_sig += dt
                if t_sig < ahora:                          # nos atrasamos: no acumular
                    t_sig = ahora + dt
                if parando is None:
                    st = ses.paso(ahora)
                    ultimo_cmd = st.cmd
                else:                                      # paro suave: frenar hasta quieto
                    v = float(master.ekf.x[V])
                    master.ekf.predict_to(max(ahora, master.ekf.t))
                    cmd = master.mapper.command(float(master.ekf.x[DELTA]), P.vehicle.a_comfort, v, hold=v < 0.05)
                    hw.send(cmd)
                    ultimo_cmd = cmd
                    ses.odometro += max(v, 0.0) * dt
                    if abs(ses.v_enc) < 0.03 and v < 0.05:
                        if not hasattr(main, "_quieto"):
                            main._quieto = ahora
                        if ahora - main._quieto > 1.0:
                            motivo_fin = parando
                            break
                if getattr(hw, "fault", None) and modo == "real":
                    if not getattr(main, "_falla_avisada", False):
                        print(f"\n!! FALLA DEL ENLACE: {hw.fault}  (frenado; r+Enter para limpiar si ya es seguro)")
                        main._falla_avisada = True
                else:
                    main._falla_avisada = False
            mon.enviar(ses, st, ahora, {"parando": parando})
            fuente.publicar(ses, st, ahora, {"parando": parando})
            if ahora - t_pant >= 1.0 and st is not None:
                t_pant = ahora
                c = ultimo_cmd or st.cmd
                print(f"t={ahora - t_inicio:6.1f}s {st.state:6s} {st.mpc_status[:14]:14s} v={float(master.ekf.x[V]):.2f} "
                      f"d={st.x[1]:+.2f} d_f={'' if st.d_f is None else f'{st.d_f:+.2f}'} "
                      f"cmd dir {c.steer_pct:3d} fr {c.brake_pct:3d} acel {c.throttle_pct:3d} | "
                      f"odo {ses.odometro:5.1f} m | LiDAR {ses.tasa('lidar', ahora):4.1f} Hz "
                      f"cam {ses.tasa('camara', ahora):4.1f} Hz | paso {ses.pasos_ms[-1] if ses.pasos_ms else 0:4.0f} ms"
                      + (f" | PARANDO ({parando})" if parando else ""))
                nuevos = master.events[getattr(main, "_n_ev", 0):]
                main._n_ev = len(master.events)
                for e in nuevos:
                    print("   evento:", e[1], *[x for x in e[2:3] if not isinstance(x, np.ndarray)])
            time.sleep(0.003)
    except KeyboardInterrupt:
        motivo_fin = "ctrl_c"
        print("\nCtrl+C")
    finally:
        # Un segundo Ctrl+C (p. ej. presionarlo dos veces por nervios) ya no corta el paro ni el
        # cierre a la mitad: se ignora a partir de aquí. (El paro ya lo mandó el manejador de
        # InterpreterSerial en modo real, y el watchdog v3.3 frena si dejan de llegar comandos.)
        try:
            import signal
            signal.signal(signal.SIGINT, signal.SIG_IGN)
        except ValueError:                                 # no estamos en el hilo principal
            pass
        if motivo_fin in ("ctrl_c", "salida_inmediata"):
            hw.emergency_stop()
        alto.set()
        fuente.detener()
        time.sleep(0.2)
        hw.close()                                         # real: paro + MODE RADIO
        resumen = ses.cerrar({"motivo_fin": motivo_fin, "duracion_s": round(time.monotonic() - t0 - t_inicio, 1),
                              "falla_enlace": getattr(hw, "fault", None),
                              "tasas_finales": {k: round(ses.tasa(k, time.monotonic() - t0, 5.0), 1)
                                                for k in ses.tasas}})
        print("\nFIN:", motivo_fin)
        print(json.dumps(resumen, indent=1, default=str))
        print(f"Bitácoras en {salida}")


def realinear(m):
    """2026-12-08: el operador movió el carro con el control: su posición y orientación actuales son el
    nuevo origen ("adelante" = hacia donde apunta). Gira el mapa, reinicia carril y plan anterior."""
    from rebe.frenet import StraightPath
    x = m.ekf.x
    s0, d0, epsi = float(x[S]), float(x[D]), float(x[EPSI])
    if not isinstance(m.path, StraightPath):
        return                                   # solo marco recto (el de este programa)
    m.objects.transform(s0, d0, epsi)
    m.objects.refresh(m.path)
    x[S] = x[D] = x[EPSI] = 0.0
    for i in (S, D, EPSI):
        m.ekf.P[i, :] = 0.0
        m.ekf.P[:, i] = 0.0
    m.ekf.P[S, S], m.ekf.P[D, D], m.ekf.P[EPSI, EPSI] = 0.05 ** 2, 0.2 ** 2, 0.05 ** 2
    m.ekf.ctx.psi0 = float(wrap_angle(m.ekf.ctx.psi0 + epsi))
    lm = m.lane_model.__class__(m.lane_model.p)
    lm.width = m.lane_model.p.nominal_width
    m.lane_model = lm
    m.lane_est._center_prev = None
    # plan recto nuevo en el marco nuevo (None hacía tronar behavior._step_stopped -> recheck(None))
    m.behavior.plan = m.behavior.straight_plan(0.0)
    m.events.append((m.ekf.t, "realineado"))
    print(">> realineado: 'adelante' = hacia donde apunta el carro (giro %+.0f grados)" % math.degrees(epsi), flush=True)


# 2026-12-07: diagnóstico (solo imprime) de por qué se queda en STOP/WAIT. Cada 3 s en esos estados.
_paso_orig = Sesion.paso
_diag_t = [-1e9]


def _paso_diag(self, t):
    st = _paso_orig(self, t)
    if os.environ.get("PRUEBA_OBSTACULO") and t > 12 and not getattr(_paso_diag, "_po", False) and hasattr(self.hw, "sim"):
        _paso_diag._po = True                       # simulación: obstáculo de golpe 3.5 m enfrente
        from rebe.sim.simulator import WorldObject
        _dob = float(os.environ.get("PRUEBA_OBSTACULO"))
        with self.hw.lock:
            sm = self.hw.sim
            sm.objects.append(WorldObject(sm.X + _dob * math.cos(sm.psi), sm.Y + _dob * math.sin(sm.psi), 0.35, OBSTACLE))
        print(">> PRUEBA: obstáculo puesto %.1f m enfrente" % _dob, flush=True)
    if os.environ.get("PRUEBA_REALINEAR") and t > 6 and not getattr(_paso_diag, "_pr", False):
        _paso_diag._pr = True
        self.m.ekf.x[EPSI] += float(os.environ.get("PRUEBA_GIRO", "0.6"))   # simula un giro grande
        if os.environ.get("PRUEBA_REALINEAR") == "manual":
            realinear(self.m)
    # 2026-12-08 (usuario: "que solito se reacomode"): si está detenido porque NINGUNA trayectoria
    # es viable SOLO por curvatura/razón de giro (muy girado respecto al marco) y NINGUNA choca con
    # nada, durante 2 revisiones seguidas (~2 s), toma su orientación actual como nuevo "adelante".
    # Si alguna choca con algo (obstáculo real), NO se reacomoda: espera. AUTO_REACOMODO=0 lo apaga.
    try:
        if (os.environ.get("AUTO_REACOMODO", "1") == "1" and st is not None
                and (str(getattr(st, "state", "")) in ("STOP", "WAIT")
                     or "tracking_lost" in str(getattr(st, "mpc_status", "")))
                and t - getattr(_paso_diag, "_t_reac", -1e9) > 1.0):
            _paso_diag._t_reac = t
            m = self.m
            cands = m.behavior.lattice.plan(m.ekf.x, m.path, m.world_view(), m.p.planner.d_pref, prev=m.behavior.plan)
            perdido = "tracking_lost" in str(getattr(st, "mpc_status", ""))
            solo_giro = (len(cands) > 0 and all(c.collision_free for c in cands)
                         and (perdido or (not any(c.feasible for c in cands)
                                          and all((not c.kappa_ok) or (not c.rate_ok) for c in cands))))
            _paso_diag._n_reac = getattr(_paso_diag, "_n_reac", 0) + 1 if solo_giro else 0
            if _paso_diag._n_reac >= 2 and t - getattr(_paso_diag, "_t_ult_reac", -1e9) > 5.0:
                _paso_diag._n_reac = 0
                _paso_diag._t_ult_reac = t
                print(">> se reacomoda solo: ninguna trayectoria le da por la curva y no hay obstáculos", flush=True)
                realinear(m)
    except Exception as exc:
        print("   reacomodo error", exc, flush=True)
    try:
        if st is not None and str(getattr(st, "state", "")) in ("STOP", "WAIT") and t - _diag_t[0] > 3.0:
            _diag_t[0] = t
            import numpy as _np
            from rebe.frenet import local_to_body
            m = self.m; b = m.behavior; s0 = float(m.ekf.x[0])
            objs = []
            for o in m.objects.objects:
                if o.n_obs < m.p.perception.min_obs_confirm:
                    continue
                bx, by = local_to_body(_np.array([[o.x, o.y]]), m.ekf.x, m.path)[0]
                if -0.5 < bx < 10 and abs(by) < 5:
                    objs.append("%s %.1fad %+.1flat" % (o.kind[:4], bx, by))
            lo, hi = m.lane_model.corridor(_np.array([s0, s0 + 5.0]))
            cands = b.lattice.plan(m.ekf.x, m.path, m.world_view(), m.p.planner.d_pref, prev=b.plan)
            malos = []
            _diag_vistos = set()
            for c in cands:
                d = c.diagnostics()
                if not c.feasible:
                    bad = [k for k, v in d.get("min_clearance", {}).items() if v < 0]
                    for _k in bad:                     # dónde está lo que "choca" (cuerpo: x adelante, y izq)
                        for _o in m.objects.objects:
                            if getattr(_o, "id", None) == _k and _k not in _diag_vistos:
                                _diag_vistos.add(_k)
                                _bx, _by = local_to_body(_np.array([[_o.x, _o.y]]), m.ekf.x, m.path)[0]
                                objs.append("CHOCA %s %.1fad %+.1flat n%d" % (_o.kind[:4], _bx, _by, _o.n_obs))
                    malos.append("df%+.1f:%s%s%s%s" % (d["d_f"], "" if d["kappa_ok"] else "K", "" if d["rate_ok"] else "R",
                                                     "" if d["corridor_ok"] else "C", ("X" + str(len(bad))) if bad else ""))
            print("   DIAG %s d=%+.2f psi=%+.2f corr[%+.1f,%+.1f]->[%+.1f,%+.1f] fact %d/%d %s | %s" % (
                st.state, float(m.ekf.x[1]), float(m.ekf.x[2]), lo[0], hi[0], lo[1], hi[1],
                sum(c.feasible for c in cands), len(cands), " ".join(malos), "; ".join(objs[:12])), flush=True)
    except Exception as exc:
        print("   DIAG error", exc, flush=True)
    return st


Sesion.paso = _paso_diag


if __name__ == "__main__":
    main()