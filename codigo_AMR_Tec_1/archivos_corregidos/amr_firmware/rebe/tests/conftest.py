"""Configuración común de las pruebas de rebe.

El 2026-12-04 el planeador pasó al modo de DOS carriles (`two_lanes: true` en tuning.yaml:
circular por el carril derecho y rebasar por el izquierdo). Estas pruebas se escribieron
para el modo de UN carril centrado y fallaban solo por eso (p. ej. esperaban la candidata
central en d = 0). Aquí se corren con `two_lanes=False`, sin tocar el código del carro
ni tuning.yaml. Las pruebas del modo de dos carriles deben pedirlo explícitamente con
`dos_carriles(P)` (abajo).
"""
import rebe.config as _cfg

_load_default_params_original = _cfg.load_default_params


def _un_carril(**overrides):
    P = _load_default_params_original(**overrides)
    P.planner.two_lanes = False
    return P


_cfg.load_default_params = _un_carril


def dos_carriles(P):
    """Para pruebas nuevas del modo de dos carriles: regresa P con two_lanes=True."""
    P.planner.two_lanes = True
    return P
