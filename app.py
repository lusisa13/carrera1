import csv
import datetime
import io
import json
import os
import re
import unicodedata

import streamlit as st
from fpdf import FPDF

# Filepath del archivo de respaldo local
ARCHIVO_LOCAL = "datos_caja_enduro.json"

# Configuración de la página
st.set_page_config(page_title="Sistema de Caja - Enduro", page_icon="🏎️", layout="wide")

# Lista general de categorías
CATEGORIAS = [
    "Sénior A", "Senior B", "Júnior A", "Junior B", "Master A", "Master B",
    "Master C", "Master D", "Master Principiantes", "Master Leyenda",
    "Principiantes A1", "Principiantes A2", "Principiantes B", "Sub17",
    "Infantiles A", "Infantiles B", "Mini", "Damas", "Otra"
]

DESTINATARIOS_BASE = ["Mercedes", "Marcelo", "Lourdes"]
MEDIOS_BASE = ["Efectivo", "Transferencia"]
MEDIOS_PAGO_SEGURO = ["Efectivo", "Transferencia", "Depósito", "Cheque", "Otro"]
ORIGENES_PAGO_SEGURO = DESTINATARIOS_BASE + ["Fondo común / Otro"]
CATEGORIAS_GASTO = ["Pago de servicios", "Otros"]
MEDIOS_GASTO = ["Efectivo", "Transferencia"]

CONFIG_DEFAULT = {
    "precio_seguro": 40000.0,
    "tarifas": [100000.0, 130000.0, 140000.0],
    "seguros_bonificados": 0,
}


def _normalizar_config(cfg):
    if not isinstance(cfg, dict):
        cfg = {}
    seguro = float(cfg.get("precio_seguro", CONFIG_DEFAULT["precio_seguro"]) or 0.0)
    try:
        bonificados = max(0, int(float(cfg.get("seguros_bonificados", CONFIG_DEFAULT["seguros_bonificados"]) or 0)))
    except (TypeError, ValueError):
        bonificados = 0
    tarifas_raw = cfg.get("tarifas", CONFIG_DEFAULT["tarifas"])
    tarifas = []
    if isinstance(tarifas_raw, list):
        for t in tarifas_raw:
            try:
                val = float(t)
                if val > 0 and val not in tarifas:
                    tarifas.append(val)
            except (TypeError, ValueError):
                pass
    if not tarifas:
        tarifas = list(CONFIG_DEFAULT["tarifas"])
    return {
        "precio_seguro": seguro,
        "tarifas": tarifas,
        "seguros_bonificados": bonificados,
    }


def _clave(t):
    t = unicodedata.normalize("NFD", str(t))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return t.strip().lower()


def _solo_digitos(t):
    return re.sub(r"\D+", "", str(t or ""))


def _num(v):
    if v is None or v == "":
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace("$", "").replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return 0.0


def _bool(v):
    return str(v).strip().lower() in ("true", "1", "si", "sí", "yes", "x", "verdadero")


def parsear_fecha_nacimiento(valor):
    """Convierte string o date a datetime.date; devuelve None si no es válida."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime.datetime):
        return valor.date()
    if isinstance(valor, datetime.date):
        return valor
    s = str(valor).strip()
    if not s or s == "-":
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


def formatear_fecha_iso(valor):
    f = parsear_fecha_nacimiento(valor)
    return f.isoformat() if f else ""


def formatear_fecha_visible(valor):
    f = parsear_fecha_nacimiento(valor)
    return f.strftime("%d/%m/%Y") if f else "-"


def calcular_edad(fecha_nac, fecha_ref=None):
    """Calcula la edad automática en años cumplidos a partir de la fecha de nacimiento."""
    nac = parsear_fecha_nacimiento(fecha_nac)
    if nac is None:
        return None
    ref = fecha_ref or datetime.date.today()
    if nac > ref:
        return None
    edad = ref.year - nac.year - ((ref.month, ref.day) < (nac.month, nac.day))
    return edad if edad >= 0 else None


def edad_texto(fecha_nac, edad_respaldo=None):
    edad = calcular_edad(fecha_nac)
    if edad is not None:
        return f"{edad} años"
    if edad_respaldo not in (None, "", "-", 0):
        try:
            e_num = int(float(edad_respaldo))
            if e_num > 0:
                return f"{e_num} años"
        except (TypeError, ValueError):
            pass
    return "-"


def _norm_piloto(d):
    fnac = formatear_fecha_iso(d.get("fecha_nacimiento", ""))
    edad_calc = calcular_edad(fnac)
    if edad_calc is None and d.get("edad") not in (None, "", "-"):
        try:
            edad_calc = int(float(d.get("edad")))
        except (TypeError, ValueError):
            edad_calc = None
    return {
        "nombre": str(d.get("nombre", "") or "").strip(),
        "documento": str(d.get("documento", "") or "").strip(),
        "fecha_nacimiento": fnac,
        "edad": edad_calc if edad_calc is not None else "",
        "placa": str(d.get("placa", "-") or "-").strip(),
        "telefono": str(d.get("telefono", "") or "").strip(),
        "categoria": str(d.get("categoria", "Otra") or "Otra").strip(),
        "monto": _num(d.get("monto")),
        "medio": str(d.get("medio", "Ninguno") or "Ninguno").strip(),
        "destinatario": str(d.get("destinatario", "Ninguno") or "Ninguno").strip(),
        "monto2": _num(d.get("monto2")),
        "medio2": str(d.get("medio2", "Ninguno") or "Ninguno").strip(),
        "destinatario2": str(d.get("destinatario2", "Ninguno") or "Ninguno").strip(),
        "situacion": str(d.get("situacion", "Gratis") or "Gratis").strip(),
        "categoria2": str(d.get("categoria2", "") or "").strip(),
        "placa2": str(d.get("placa2", "-") or "-").strip(),
        "monto_extra": _num(d.get("monto_extra")),
        "medio_extra": str(d.get("medio_extra", "Ninguno") or "Ninguno").strip(),
        "destinatario_extra": str(d.get("destinatario_extra", "Ninguno") or "Ninguno").strip(),
        "monto_extra2": _num(d.get("monto_extra2")),
        "medio_extra2": str(d.get("medio_extra2", "Ninguno") or "Ninguno").strip(),
        "destinatario_extra2": str(d.get("destinatario_extra2", "Ninguno") or "Ninguno").strip(),
        "es_segunda": _bool(d.get("es_segunda", False)),
        "titular": str(d.get("titular", "") or "").strip(),
        "numero_entregado": _bool(d.get("numero_entregado", False)),
        "deslinde_firmado": _bool(d.get("deslinde_firmado", False)),
        "excluir_seguro": _bool(d.get("excluir_seguro", False)),
        "descripcion": str(d.get("descripcion", "") or "").strip(),
    }


def _norm_piloto_base(d):
    """Normaliza un registro de la Base de Datos permanente de Pilotos."""
    fnac = formatear_fecha_iso(d.get("fecha_nacimiento", ""))
    edad_calc = calcular_edad(fnac)
    if edad_calc is None and d.get("edad") not in (None, "", "-"):
        try:
            edad_calc = int(float(d.get("edad")))
        except (TypeError, ValueError):
            edad_calc = None
    cat_hab = str(d.get("categoria_habitual") or d.get("categoria") or "Sénior A").strip()
    if cat_hab not in CATEGORIAS:
        cat_hab = "Otra"
    placa_hab = str(d.get("placa_habitual") or d.get("placa") or "-").strip() or "-"
    return {
        "documento": str(d.get("documento", "") or "").strip(),
        "nombre": str(d.get("nombre", "") or "").strip(),
        "fecha_nacimiento": fnac,
        "edad": edad_calc if edad_calc is not None else "",
        "telefono": str(d.get("telefono", "") or "").strip(),
        "placa_habitual": placa_hab,
        "categoria_habitual": cat_hab,
        "notas": str(d.get("notas") or d.get("descripcion") or "").strip(),
    }


def _norm_gasto(d):
    cat_raw = str(d.get("categoria", "") or "").strip()
    if _clave(cat_raw) in ("pago de servicios", "servicios", "servicio"):
        cat = "Pago de servicios"
    elif cat_raw in CATEGORIAS_GASTO:
        cat = cat_raw
    else:
        cat = "Otros"
    medio = "Transferencia" if _clave(d.get("medio", "")).startswith("transf") else "Efectivo"
    return {
        "descripcion": str(d.get("descripcion", "") or "").strip(),
        "categoria": cat,
        "monto": _num(d.get("monto")),
        "medio": medio,
    }


def _norm_pago_seguro(d):
    """Normaliza un registro de pago realizado al seguro."""
    fecha_iso = formatear_fecha_iso(d.get("fecha", ""))
    if not fecha_iso:
        fecha_iso = datetime.date.today().isoformat()
    medio_raw = str(d.get("medio", "Efectivo") or "Efectivo").strip()
    origen_raw = str(d.get("origen", "Fondo común / Otro") or "Fondo común / Otro").strip()
    nota_raw = str(d.get("nota", "") or "").strip()
    return {
        "fecha": fecha_iso,
        "monto": _num(d.get("monto")),
        "medio": medio_raw if medio_raw else "Efectivo",
        "origen": origen_raw if origen_raw else "Fondo común / Otro",
        "nota": nota_raw,
    }


# ==========================================
# INICIALIZACIÓN DEL ESTADO (SESSION STATE)
# ==========================================
if "pilotos" not in st.session_state:
    st.session_state.pilotos = []

if "gastos" not in st.session_state:
    st.session_state.gastos = []

if "historial" not in st.session_state:
    st.session_state.historial = []

if "config" not in st.session_state:
    st.session_state.config = _normalizar_config(CONFIG_DEFAULT)

if "base_pilotos" not in st.session_state:
    st.session_state.base_pilotos = []

if "pagos_seguro" not in st.session_state:
    st.session_state.pagos_seguro = []

# Cargar datos guardados previamente en el disco al iniciar la aplicación
if os.path.exists(ARCHIVO_LOCAL) and "cargado" not in st.session_state:
    try:
        with open(ARCHIVO_LOCAL, "r", encoding="utf-8") as f:
            datos_guardados = json.load(f)
            st.session_state.pilotos = [_norm_piloto(p) for p in datos_guardados.get("pilotos", [])]
            st.session_state.gastos = [_norm_gasto(g) for g in datos_guardados.get("gastos", [])]
            st.session_state.historial = datos_guardados.get("historial", [])
            st.session_state.config = _normalizar_config(datos_guardados.get("config"))
            st.session_state.base_pilotos = [
                _norm_piloto_base(b) for b in datos_guardados.get("base_pilotos", [])
                if str(b.get("nombre", "") or "").strip()
            ]
            st.session_state.pagos_seguro = [
                _norm_pago_seguro(ps) for ps in datos_guardados.get("pagos_seguro", [])
                if _num(ps.get("monto")) > 0
            ]
        st.session_state.cargado = True
    except Exception:
        pass


def guardar_autoguardado():
    """Guarda los datos en el archivo local del sistema."""
    datos = {
        "pilotos": st.session_state.pilotos,
        "gastos": st.session_state.gastos,
        "historial": st.session_state.historial,
        "config": st.session_state.config,
        "base_pilotos": st.session_state.base_pilotos,
        "pagos_seguro": st.session_state.pagos_seguro,
    }
    with open(ARCHIVO_LOCAL, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=4)


def upsert_piloto_en_base(reg_crudo):
    """Agrega o actualiza un piloto en la base de datos permanente (coincidencia por DNI o nombre)."""
    nuevo = _norm_piloto_base(reg_crudo)
    if len(nuevo["nombre"]) < 2:
        return False

    doc_nuevo = _solo_digitos(nuevo["documento"])
    nom_nuevo = _clave(nuevo["nombre"])

    idx_existente = None
    for i, b in enumerate(st.session_state.base_pilotos):
        doc_b = _solo_digitos(b.get("documento", ""))
        if doc_nuevo and doc_b and doc_nuevo == doc_b:
            idx_existente = i
            break
    if idx_existente is None:
        for i, b in enumerate(st.session_state.base_pilotos):
            if _clave(b.get("nombre", "")) == nom_nuevo:
                idx_existente = i
                break

    if idx_existente is not None:
        actual = dict(st.session_state.base_pilotos[idx_existente])
        for campo in ["documento", "nombre", "fecha_nacimiento", "telefono", "notas"]:
            if nuevo.get(campo):
                actual[campo] = nuevo[campo]
        if nuevo.get("placa_habitual") and nuevo["placa_habitual"] != "-":
            actual["placa_habitual"] = nuevo["placa_habitual"]
        if nuevo.get("categoria_habitual"):
            actual["categoria_habitual"] = nuevo["categoria_habitual"]
        edad_c = calcular_edad(actual.get("fecha_nacimiento", ""))
        actual["edad"] = edad_c if edad_c is not None else actual.get("edad", "")
        st.session_state.base_pilotos[idx_existente] = actual
    else:
        st.session_state.base_pilotos.append(nuevo)
    return True


def get_precio_seguro():
    return float(st.session_state.config.get("precio_seguro", 40000.0))


def get_seguros_bonificados():
    return max(0, int(st.session_state.config.get("seguros_bonificados", 0) or 0))


def get_tarifas():
    return list(st.session_state.config.get("tarifas", [100000.0, 130000.0, 140000.0]))


def resumen_pago_seguro(total_a_pagar, pagos_seguro):
    """Calcula total pagado, saldo pendiente (cuánto falta), excedente y desglose por medio."""
    pagos = pagos_seguro or []
    total_pagado = sum(float(ps.get("monto", 0.0) or 0.0) for ps in pagos)
    diferencia = float(total_a_pagar) - total_pagado
    falta_pagar = max(0.0, diferencia)
    excedente = max(0.0, -diferencia)

    por_medio = {}
    por_origen = {}
    for ps in pagos:
        m = ps.get("medio", "Otro")
        o = ps.get("origen", "Fondo común / Otro")
        val = float(ps.get("monto", 0.0) or 0.0)
        por_medio[m] = por_medio.get(m, 0.0) + val
        por_origen[o] = por_origen.get(o, 0.0) + val

    return {
        "total_a_pagar": float(total_a_pagar),
        "total_pagado": total_pagado,
        "falta_pagar": falta_pagar,
        "excedente": excedente,
        "por_medio": por_medio,
        "por_origen": por_origen,
    }


def _clasificar_medio_caja(medio):
    """Normaliza cualquier medio de pago a Efectivo, Transferencia u Otros."""
    m = _clave(medio or "")
    if m == "efectivo":
        return "Efectivo"
    if m.startswith("transf"):
        return "Transferencia"
    return "Otros"


def calcular_resumen_financiero(pilotos, gastos, pagos_seguro, precio_seguro, seguros_bonificados=0):
    """Fuente única de verdad para ingresos, gastos extra (sin seguro), seguro aparte y saldos."""
    pilotos = pilotos or []
    gastos = gastos or []
    pagos_seguro = pagos_seguro or []

    titulares = [p for p in pilotos if not p.get("es_segunda")]
    segundas = [p for p in pilotos if p.get("es_segunda")]
    dobles = [p for p in titulares if p.get("categoria2")]
    excluidos = [p for p in titulares if p.get("excluir_seguro")]

    bonif_global = max(0, int(seguros_bonificados or 0))
    bonif_total = len(excluidos) + bonif_global
    seguros_a_rendir = max(0, len(titulares) - bonif_total)
    precio = float(precio_seguro or 0.0)
    total_seguro = seguros_a_rendir * precio
    res_seg = resumen_pago_seguro(total_seguro, pagos_seguro)

    ing_ef = ing_tr = ing_otros = 0.0
    for pg in lista_pagos(pilotos):
        val = float(pg.get("monto", 0.0) or 0.0)
        if val <= 0:
            continue
        tipo_m = _clasificar_medio_caja(pg.get("medio", ""))
        if tipo_m == "Efectivo":
            ing_ef += val
        elif tipo_m == "Transferencia":
            ing_tr += val
        else:
            ing_otros += val
    ing_tot = ing_ef + ing_tr + ing_otros

    gastos_serv = sum(float(g.get("monto", 0.0) or 0.0) for g in gastos if g.get("categoria") == "Pago de servicios")
    gastos_otr_cat = sum(float(g.get("monto", 0.0) or 0.0) for g in gastos if g.get("categoria", "Otros") != "Pago de servicios")
    gastos_ef = sum(float(g.get("monto", 0.0) or 0.0) for g in gastos if _medio_gasto(g) == "Efectivo")
    gastos_tr = sum(float(g.get("monto", 0.0) or 0.0) for g in gastos if _medio_gasto(g) == "Transferencia")
    gastos_tot = gastos_ef + gastos_tr

    seg_pag_ef = seg_pag_tr = seg_pag_otros = 0.0
    for ps in pagos_seguro:
        val = float(ps.get("monto", 0.0) or 0.0)
        if val <= 0:
            continue
        tipo_m = _clasificar_medio_caja(ps.get("medio", ""))
        if tipo_m == "Efectivo":
            seg_pag_ef += val
        elif tipo_m == "Transferencia":
            seg_pag_tr += val
        else:
            seg_pag_otros += val
    seg_pag_tot = seg_pag_ef + seg_pag_tr + seg_pag_otros

    sal_ef = gastos_ef + seg_pag_ef
    sal_tr = gastos_tr + seg_pag_tr
    sal_otros = seg_pag_otros
    sal_tot = sal_ef + sal_tr + sal_otros

    caja_ef = ing_ef - sal_ef
    caja_tr = ing_tr - sal_tr
    caja_otros = ing_otros - sal_otros
    caja_tot = ing_tot - sal_tot

    neto_antes_gastos = ing_tot - total_seguro
    fondo_neto = neto_antes_gastos - gastos_tot
    total_comprometido = gastos_tot + total_seguro

    return {
        "titulares": titulares,
        "segundas": segundas,
        "dobles": dobles,
        "excluidos": excluidos,
        "bonif_global": bonif_global,
        "bonif_total": bonif_total,
        "seguros_a_rendir": seguros_a_rendir,
        "precio_seguro": precio,
        "hay_otros_medios": (ing_otros > 0 or seg_pag_otros > 0),
        "ingresos": {
            "efectivo": ing_ef,
            "transferencia": ing_tr,
            "otros": ing_otros,
            "total": ing_tot,
        },
        "gastos_extra": {
            "servicios": gastos_serv,
            "otros_cat": gastos_otr_cat,
            "efectivo": gastos_ef,
            "transferencia": gastos_tr,
            "total": gastos_tot,
        },
        "seguro": {
            "total_a_pagar": res_seg["total_a_pagar"],
            "pagado_efectivo": seg_pag_ef,
            "pagado_transferencia": seg_pag_tr,
            "pagado_otros": seg_pag_otros,
            "total_pagado": res_seg["total_pagado"],
            "falta_pagar": res_seg["falta_pagar"],
            "excedente": res_seg["excedente"],
            "por_medio": res_seg["por_medio"],
            "por_origen": res_seg["por_origen"],
        },
        "salidas_reales": {
            "efectivo": sal_ef,
            "transferencia": sal_tr,
            "otros": sal_otros,
            "total": sal_tot,
        },
        "saldo_real_caja": {
            "efectivo": caja_ef,
            "transferencia": caja_tr,
            "otros": caja_otros,
            "total": caja_tot,
        },
        "neto_antes_gastos": neto_antes_gastos,
        "total_comprometido": total_comprometido,
        "fondo_neto": fondo_neto,
    }


def _armar_tabla_caja_completa(res, incluir_ingresos=True):
    """Construye (encabezados, filas) con valores Monto para ver caja, seguro y gastos extra juntos."""
    hay_otros = res["hay_otros_medios"]
    enc = ["Concepto", "Efectivo", "Transferencia"]
    if hay_otros:
        enc.append("Otros medios")
    enc.append("Total")

    def _fila(etiqueta, ef, tr, otr, tot):
        f = [etiqueta, ef, tr]
        if hay_otros:
            f.append(otr)
        f.append(tot)
        return f

    filas = []
    if incluir_ingresos:
        ing = res["ingresos"]
        filas.append(_fila("Ingresos recaudados (pilotos)", Monto(ing["efectivo"]), Monto(ing["transferencia"]), Monto(ing["otros"]), Monto(ing["total"])))

    ge = res["gastos_extra"]
    seg = res["seguro"]
    sal = res["salidas_reales"]
    caja = res["saldo_real_caja"]
    prefijo = "(-) " if incluir_ingresos else ""

    filas.append(_fila(f"{prefijo}Gastos extra (solo extra, sin seguro)", Monto(ge["efectivo"]), Monto(ge["transferencia"]), Monto(0.0), Monto(ge["total"])))
    filas.append(_fila(f"{prefijo}Seguro ya pagado (aparte)", Monto(seg["pagado_efectivo"]), Monto(seg["pagado_transferencia"]), Monto(seg["pagado_otros"]), Monto(seg["total_pagado"])))
    filas.append(_fila("(=) TOTAL SALIDAS REALES (extra + seguro pagado)", Monto(sal["efectivo"]), Monto(sal["transferencia"]), Monto(sal["otros"]), Monto(sal["total"])))

    if incluir_ingresos:
        filas.append(_fila("(=) SALDO REAL EN CAJA (ingresos - salidas reales)", Monto(caja["efectivo"]), Monto(caja["transferencia"]), Monto(caja["otros"]), Monto(caja["total"])))

    if seg["excedente"] > 0:
        filas.append(_fila("Excedente pagado de seguro (a favor)", "-", "-", "-", Monto(seg["excedente"])))
    elif seg["falta_pagar"] > 0:
        filas.append(_fila("Seguro pendiente por pagar (aún no salió)", "-", "-", "-", Monto(seg["falta_pagar"])))
    else:
        filas.append(_fila("Seguro pendiente por pagar", "-", "-", "-", Monto(0.0)))

    if incluir_ingresos:
        filas.append(_fila("(=) FONDO NETO ORG. (tras seguro total y gastos extra)", "-", "-", "-", Monto(res["fondo_neto"])))
    else:
        filas.append(_fila("TOTAL COMPROMETIDO (gastos extra + seguro total)", "-", "-", "-", Monto(res["total_comprometido"])))

    return enc, filas


# Funciones auxiliares
def resolver_situacion(opcion_sit, monto_custom=0.0, medio_op="Efectivo", dest_op="Mercedes", tarifa_elegida=100000.0):
    if opcion_sit == "Pagó Tarifa":
        return float(tarifa_elegida), medio_op, dest_op, "Pagado"

    elif opcion_sit == "Solo Seguro":
        return get_precio_seguro(), medio_op, dest_op, "Solo Seguro"

    elif opcion_sit == "Monto Personalizado":
        return float(monto_custom), medio_op, dest_op, "Personalizado"

    elif opcion_sit == "Indistinto / Nulo":
        return 0.0, "Ninguno", "Ninguno", "Indistinto/Nulo"

    elif opcion_sit == "Adeuda":
        return 0.0, "Ninguno", "Ninguno", "Adeuda"

    else:  # Gratis
        return 0.0, "Ninguno", "Ninguno", "Gratis"


TIPOS_INSCRIPCION = [
    "Inscripción normal",
    "Doble categoría en la misma inscripción",
    "Segunda inscripción (otra placa) de un piloto ya registrado",
]


def datos_extra_vacios():
    """Campos de doble categoría / segunda inscripción en su valor 'sin usar'."""
    return {
        "categoria2": "",
        "placa2": "-",
        "monto_extra": 0.0,
        "medio_extra": "Ninguno",
        "destinatario_extra": "Ninguno",
        "monto_extra2": 0.0,
        "medio_extra2": "Ninguno",
        "destinatario_extra2": "Ninguno",
        "es_segunda": False,
        "titular": "",
    }


def tipo_de_piloto(p):
    if p.get("es_segunda"):
        return TIPOS_INSCRIPCION[2]
    if p.get("categoria2"):
        return TIPOS_INSCRIPCION[1]
    return TIPOS_INSCRIPCION[0]


def monto_inscripcion_piloto(p):
    """Suma del pago 1 y pago 2 de la inscripción principal."""
    return float(p.get("monto", 0.0) or 0.0) + float(p.get("monto2", 0.0) or 0.0)


def monto_extra_piloto(p):
    """Suma del pago extra 1 y pago extra 2 por segunda categoría."""
    return float(p.get("monto_extra", 0.0) or 0.0) + float(p.get("monto_extra2", 0.0) or 0.0)


def monto_total_piloto(p):
    """Monto total abonado por el piloto (inscripción + pago extra por segunda categoría)."""
    return monto_inscripcion_piloto(p) + monto_extra_piloto(p)


def nombre_visible(p):
    return p["nombre"] + (" (2da inscripción)" if p.get("es_segunda") else "")


def categorias_texto(p):
    if p.get("categoria2"):
        return f"{p.get('categoria', '-')} + {p['categoria2']}"
    return p.get("categoria", "-")


def resumen_pagos_piloto(p):
    """Texto corto con el detalle de los medios y destinatarios de un piloto."""
    partes = []
    m1 = float(p.get("monto", 0.0) or 0.0)
    m2 = float(p.get("monto2", 0.0) or 0.0)
    if m1 > 0 or p.get("medio", "Ninguno") != "Ninguno":
        partes.append(f"${m1:,.0f} ({p.get('medio', '-')} → {p.get('destinatario', '-')})")
    if m2 > 0:
        partes.append(f"${m2:,.0f} ({p.get('medio2', '-')} → {p.get('destinatario2', '-')})")
    return " + ".join(partes) if partes else "Sin pago"


def fila_tabla_piloto(idx, p):
    """Fila estandarizada y numerada (1..N) para tablas de inscriptos."""
    placa_str = p.get("placa", "-")
    if p.get("categoria2") and p.get("placa2") not in ("", "-", None):
        placa_str = f"{placa_str} / {p['placa2']}"
    detalle_pago = resumen_pagos_piloto(p)
    extra_m = monto_extra_piloto(p)
    if extra_m > 0:
        detalle_pago += f" | Extra: ${extra_m:,.0f}"
    if p.get("es_segunda"):
        seguro_txt = "No aplica (2da insc.)"
    elif p.get("excluir_seguro"):
        seguro_txt = "Bonif. (no rinde)"
    else:
        seguro_txt = "Rinde"
    return {
        "#": idx,
        "Nombre": nombre_visible(p),
        "Documento": p.get("documento") or "-",
        "Edad": edad_texto(p.get("fecha_nacimiento", ""), p.get("edad")),
        "Placa": placa_str,
        "Categoría": categorias_texto(p),
        "Situación": p.get("situacion", "-"),
        "Total ($)": f"${monto_total_piloto(p):,.0f}",
        "Detalle de Pago": detalle_pago,
        "N° Entregado": "✅" if p.get("numero_entregado") else "❌",
        "Deslinde": "✅" if p.get("deslinde_firmado") else "❌",
        "Seguro": seguro_txt,
        "Teléfono": p.get("telefono") or "-",
        "Observación": p.get("descripcion") or "-",
    }


def lista_pagos(pilotos):
    """Una fila por cada pago registrado (pago 1, pago 2 si existe, y pagos extra)."""
    filas = []
    for p in pilotos:
        m1 = float(p.get("monto", 0.0) or 0.0)
        m2 = float(p.get("monto2", 0.0) or 0.0)
        sit = p.get("situacion", "-")

        filas.append({
            "nombre": nombre_visible(p),
            "categoria": p.get("categoria", "-"),
            "situacion": f"{sit} (1/2)" if m2 > 0 else sit,
            "monto": m1,
            "medio": p.get("medio", "Ninguno"),
            "destinatario": p.get("destinatario", "Ninguno"),
        })
        if m2 > 0:
            filas.append({
                "nombre": nombre_visible(p),
                "categoria": p.get("categoria", "-"),
                "situacion": f"{sit} (2/2)",
                "monto": m2,
                "medio": p.get("medio2", "Ninguno"),
                "destinatario": p.get("destinatario2", "Ninguno"),
            })

        me1 = float(p.get("monto_extra", 0.0) or 0.0)
        me2 = float(p.get("monto_extra2", 0.0) or 0.0)
        if me1 > 0:
            filas.append({
                "nombre": nombre_visible(p),
                "categoria": p.get("categoria2", "-"),
                "situacion": "Cat. extra (1/2)" if me2 > 0 else "Cat. extra",
                "monto": me1,
                "medio": p.get("medio_extra", "Ninguno"),
                "destinatario": p.get("destinatario_extra", "Ninguno"),
            })
        if me2 > 0:
            filas.append({
                "nombre": nombre_visible(p),
                "categoria": p.get("categoria2", "-"),
                "situacion": "Cat. extra (2/2)",
                "monto": me2,
                "medio": p.get("medio_extra2", "Ninguno"),
                "destinatario": p.get("destinatario_extra2", "Ninguno"),
            })
    return filas


def campos_doble_categoria(base=None, key_prefix="reg"):
    """Dibuja los campos de segunda categoría y pago extra (usar dentro de un st.form)."""
    base = base or {}

    st.markdown("**Segunda categoría**")
    c1, c2 = st.columns(2)
    cat2_actual = base.get("categoria2")
    idx_cat2 = CATEGORIAS.index(cat2_actual) if cat2_actual in CATEGORIAS else 0
    categoria2 = c1.selectbox("Segunda categoría:", CATEGORIAS, index=idx_cat2, key=f"{key_prefix}_cat2")
    placa2_actual = base.get("placa2", "")
    placa2 = c2.text_input(
        "Placa de la 2da categoría (vacío = misma placa):",
        value="" if placa2_actual in ("-", None) else placa2_actual,
        key=f"{key_prefix}_placa2",
    )

    st.markdown("**Pago extra por la segunda categoría**")
    d1, d2, d3 = st.columns(3)
    monto_extra = d1.number_input(
        "Monto extra 1 ($):", min_value=0.0, value=float(base.get("monto_extra", 0.0) or 0.0), step=1000.0,
        key=f"{key_prefix}_mextra1"
    )
    medio_actual = base.get("medio_extra")
    medio_extra = d2.selectbox(
        "Medio (pago extra 1):", MEDIOS_BASE,
        index=MEDIOS_BASE.index(medio_actual) if medio_actual in MEDIOS_BASE else 0,
        key=f"{key_prefix}_medextra1"
    )
    dest_actual = base.get("destinatario_extra")
    dest_extra = d3.selectbox(
        "Destinatario (pago extra 1):", DESTINATARIOS_BASE,
        index=DESTINATARIOS_BASE.index(dest_actual) if dest_actual in DESTINATARIOS_BASE else 0,
        key=f"{key_prefix}_destextra1"
    )

    if monto_extra <= 0:
        medio_extra, dest_extra = "Ninguno", "Ninguno"

    tiene_extra2 = float(base.get("monto_extra2", 0.0) or 0.0) > 0
    with st.expander("➕ Segundo medio de pago para categoría extra (opcional)", expanded=tiene_extra2):
        e1, e2, e3 = st.columns(3)
        monto_extra2 = e1.number_input(
            "Monto extra 2 ($):", min_value=0.0, value=float(base.get("monto_extra2", 0.0) or 0.0), step=1000.0,
            key=f"{key_prefix}_mextra2"
        )
        medio_actual2 = base.get("medio_extra2")
        medio_extra2 = e2.selectbox(
            "Medio (pago extra 2):", MEDIOS_BASE,
            index=MEDIOS_BASE.index(medio_actual2) if medio_actual2 in MEDIOS_BASE else 0,
            key=f"{key_prefix}_medextra2"
        )
        dest_actual2 = base.get("destinatario_extra2")
        dest_extra2 = e3.selectbox(
            "Destinatario (pago extra 2):", DESTINATARIOS_BASE,
            index=DESTINATARIOS_BASE.index(dest_actual2) if dest_actual2 in DESTINATARIOS_BASE else 0,
            key=f"{key_prefix}_destextra2"
        )

    if monto_extra2 <= 0:
        medio_extra2, dest_extra2 = "Ninguno", "Ninguno"

    return {
        "categoria2": categoria2,
        "placa2": placa2.strip() if placa2.strip() else "-",
        "monto_extra": monto_extra,
        "medio_extra": medio_extra,
        "destinatario_extra": dest_extra,
        "monto_extra2": monto_extra2,
        "medio_extra2": medio_extra2,
        "destinatario_extra2": dest_extra2,
    }


def limpiar_texto(texto):
    """Limpia caracteres especiales para compatibilidad con FPDF."""
    if not isinstance(texto, str):
        texto = str(texto)
    replacements = {
        'á': 'a', 'é': 'e', 'í': 'i', 'ó': 'o', 'ú': 'u',
        'Á': 'A', 'É': 'E', 'Í': 'I', 'Ó': 'O', 'Ú': 'U',
        'ñ': 'n', 'Ñ': 'N', '°': 'o'
    }
    for orig, repl in replacements.items():
        texto = texto.replace(orig, repl)
    return texto.encode('latin-1', 'replace').decode('latin-1')


def _ajustar(pdf, texto, ancho):
    """Recorta el texto para que entre en la celda del PDF."""
    texto = limpiar_texto(texto)
    while texto and pdf.get_string_width(texto) > ancho - 2:
        texto = texto[:-1]
    return texto


def _agregar_bloque_seguro_pdf(pdf, pilotos, pagos_seguro, precio_seguro, seguros_bonificados=0):
    """Agrega el resumen y detalle de pagos del seguro al pie del PDF."""
    if precio_seguro is None:
        return
    titulares = [p for p in pilotos if not p.get("es_segunda")]
    excluidos = [p for p in titulares if p.get("excluir_seguro")]
    bonif_global = max(0, int(seguros_bonificados or 0))
    seguros_a_rendir = max(0, len(titulares) - (len(excluidos) + bonif_global))
    total_seg = seguros_a_rendir * float(precio_seguro)
    pagos = pagos_seguro or []
    res = resumen_pago_seguro(total_seg, pagos)

    pdf.ln(6)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_fill_color(230, 230, 245)
    pdf.cell(0, 7, limpiar_texto("RESUMEN Y PAGOS DEL SEGURO"), border=1, ln=True, fill=True)

    pdf.set_font("Helvetica", "", 8.5)
    if excluidos or bonif_global > 0:
        detalle_cant = (
            f"{seguros_a_rendir} a rendir ({len(titulares)} tit. - {len(excluidos)} excl. - {bonif_global} bonif.)"
        )
    else:
        detalle_cant = f"{len(titulares)} pilotos"
    linea_resumen = (
        f"Total a pagar ({detalle_cant} x ${float(precio_seguro):,.0f}): ${res['total_a_pagar']:,.2f}   |   "
        f"Pagado: ${res['total_pagado']:,.2f}   |   "
    )
    if res["excedente"] > 0:
        linea_resumen += f"Falta: $0.00 (Excedente: ${res['excedente']:,.2f})"
    else:
        linea_resumen += f"Falta por pagar: ${res['falta_pagar']:,.2f}"
    pdf.multi_cell(0, 6, limpiar_texto(linea_resumen), border=1)

    if excluidos:
        nombres_excl = ", ".join(p["nombre"] for p in excluidos)
        pdf.multi_cell(
            0, 5.5,
            limpiar_texto(f"Seguros bonificados individuales (no rinden): {nombres_excl}"),
            border=1,
        )

    if res["por_medio"]:
        detalle_medios = " | ".join(f"{m}: ${v:,.2f}" for m, v in res["por_medio"].items())
        pdf.cell(0, 6, limpiar_texto(f"Por forma de pago: {detalle_medios}"), border=1, ln=True)

    if pagos:
        widths_s = [8, 22, 28, 34, 28, 70]
        headers_s = ["#", "Fecha", "Forma", "Origen", "Monto ($)", "Nota / Comprobante"]
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_fill_color(240, 240, 240)
        for i, h in enumerate(headers_s):
            pdf.cell(widths_s[i], 6, limpiar_texto(h), border=1, align="C", fill=True)
        pdf.ln()

        pdf.set_font("Helvetica", "", 8)
        for idx, ps in enumerate(pagos, 1):
            fila_s = [
                str(idx),
                formatear_fecha_visible(ps.get("fecha", "")),
                ps.get("medio", "-"),
                ps.get("origen", "-"),
                f"${float(ps.get('monto', 0.0) or 0.0):,.2f}",
                ps.get("nota", "") or "-",
            ]
            for i, val in enumerate(fila_s):
                align = "C" if i in [0, 1] else ("R" if i == 4 else "L")
                pdf.cell(widths_s[i], 6, _ajustar(pdf, val, widths_s[i]), border=1, align=align)
            pdf.ln()


def _agregar_bloque_gastos_y_resumen_pdf(pdf, pilotos, gastos, pagos_seguro, precio_seguro, seguros_bonificados=0):
    """Agrega el bloque de gastos extra (sin seguro) y el cuadro general de caja al PDF."""
    if precio_seguro is None or gastos is None:
        return
    res = calcular_resumen_financiero(pilotos, gastos, pagos_seguro, precio_seguro, seguros_bonificados)
    ge = res["gastos_extra"]

    if pdf.get_y() > 230:
        pdf.add_page()
    pdf.ln(5)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_fill_color(230, 230, 245)
    pdf.cell(0, 7, limpiar_texto("GASTOS EXTRA (SOLO EXTRA - SIN INCLUIR SEGURO)"), border=1, ln=True, fill=True)

    pdf.set_font("Helvetica", "", 8.5)
    if gastos:
        pdf.multi_cell(
            0, 6,
            limpiar_texto(
                f"Efectivo: ${ge['efectivo']:,.2f}   |   Transferencia: ${ge['transferencia']:,.2f}   |   "
                f"Total gastos extra: ${ge['total']:,.2f} "
                f"(Servicios: ${ge['servicios']:,.2f} / Otros: ${ge['otros_cat']:,.2f})"
            ),
            border=1,
        )
    else:
        pdf.cell(0, 6, limpiar_texto("Sin gastos extra registrados. El seguro se detalla en el bloque aparte."), border=1, ln=True)

    if pdf.get_y() > 225:
        pdf.add_page()
    pdf.ln(5)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_fill_color(220, 235, 220)
    pdf.cell(0, 7, limpiar_texto("RESUMEN GENERAL DE CAJA (TODO A LA VISTA)"), border=1, ln=True, fill=True)

    enc, filas = _armar_tabla_caja_completa(res, incluir_ingresos=True)
    if len(enc) == 5:
        anchos = [86, 26, 26, 26, 26]
    else:
        anchos = [100, 30, 30, 30]

    pdf.set_font("Helvetica", "B", 8)
    pdf.set_fill_color(240, 240, 240)
    for i, h in enumerate(enc):
        pdf.cell(anchos[i], 6, _ajustar(pdf, h, anchos[i]), border=1, align="C", fill=True)
    pdf.ln()

    for f in filas:
        es_destacada = str(f[0]).startswith(("(=)", "TOTAL"))
        if es_destacada:
            pdf.set_font("Helvetica", "B", 7.8)
            pdf.set_fill_color(242, 245, 250)
        else:
            pdf.set_font("Helvetica", "", 7.8)
        for i, v in enumerate(f):
            align = "L" if i == 0 else ("R" if isinstance(v, Monto) else "C")
            pdf.cell(anchos[i], 6, _ajustar(pdf, _fmt_celda(v), anchos[i]), border=1, align=align, fill=es_destacada)
        pdf.ln()


def generar_pdf(pilotos, tipo_reporte, pagos_seguro=None, precio_seguro=None, seguros_bonificados=0, gastos=None):
    pdf = FPDF(orientation='P', unit='mm', format='A4')
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Encabezado principal
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, limpiar_texto("Sistema de Caja - Enduro"), ln=True, align="C")
    pdf.set_font("Helvetica", "I", 11)

    # ----------------------------------------------------
    # REPORTE COMPLETO
    # ----------------------------------------------------
    if tipo_reporte == "Completo":
        total_tit_pdf = sum(1 for p in pilotos if not p.get("es_segunda"))
        pdf.cell(
            0, 8,
            limpiar_texto(f"Reporte Completo de Pilotos (Total: {len(pilotos)} inscripciones | {total_tit_pdf} titulares)"),
            ln=True, align="C"
        )
        pdf.ln(5)

        # Ordenar por Categoría respetando el orden oficial
        pilotos_ordenados = sorted(
            pilotos,
            key=lambda x: CATEGORIAS.index(x["categoria"]) if x.get("categoria") in CATEGORIAS else 999
        )

        widths = [7, 33, 13, 31, 17, 17, 15, 16, 17, 11, 13]
        headers = ["#", "Nombre", "Placa", "Categoria", "Situacion", "Inscrip.", "Extra", "Medio", "Destino", "Num", "Desl"]

        pdf.set_font("Helvetica", "B", 7.5)
        pdf.set_fill_color(220, 220, 220)
        for i, h in enumerate(headers):
            pdf.cell(widths[i], 8, limpiar_texto(h), border=1, align="C", fill=True)
        pdf.ln()

        pdf.set_font("Helvetica", "", 7.5)
        observaciones = []
        for idx, p in enumerate(pilotos_ordenados, 1):
            insc_tot = monto_inscripcion_piloto(p)
            extra = monto_extra_piloto(p)
            m2 = float(p.get("monto2", 0.0) or 0.0)
            medio_txt = f"{p['medio']}/{p['medio2']}" if m2 > 0 else p["medio"]
            dest_txt = f"{p['destinatario']}/{p['destinatario2']}" if m2 > 0 else p["destinatario"]
            num_txt = "Si" if p.get("numero_entregado") else "No"
            desl_txt = "Si" if p.get("deslinde_firmado") else "No"

            if str(p.get("descripcion", "") or "").strip():
                observaciones.append((nombre_visible(p), str(p["descripcion"]).strip()))

            row = [
                str(idx),
                nombre_visible(p),
                p.get("placa", "-"),
                categorias_texto(p),
                p["situacion"],
                f"${insc_tot:,.0f}",
                f"${extra:,.0f}" if extra > 0 else "-",
                medio_txt,
                dest_txt,
                num_txt,
                desl_txt,
            ]
            for i, val in enumerate(row):
                align = "C" if i in [0, 2, 9, 10] else ("R" if i in [5, 6] else "L")
                pdf.cell(widths[i], 7, _ajustar(pdf, val, widths[i]), border=1, align=align)
            pdf.ln()

        if observaciones:
            pdf.ln(4)
            pdf.set_font("Helvetica", "B", 9)
            pdf.cell(0, 6, limpiar_texto("Observaciones por piloto:"), ln=True)
            pdf.set_font("Helvetica", "", 8)
            for nom_obs, txt_obs in observaciones:
                pdf.multi_cell(0, 5, limpiar_texto(f"- {nom_obs}: {txt_obs}"))

        _agregar_bloque_seguro_pdf(pdf, pilotos, pagos_seguro, precio_seguro, seguros_bonificados)
        _agregar_bloque_gastos_y_resumen_pdf(pdf, pilotos, gastos, pagos_seguro, precio_seguro, seguros_bonificados)

    # ----------------------------------------------------
    # REPORTE: NOMBRE COMPLETO CON PLACA Y CATEGORÍA (AGRUPADO)
    # ----------------------------------------------------
    elif tipo_reporte == "Nombre completo con placa y categoría":
        pdf.cell(0, 8, limpiar_texto("Reporte de Pilotos Agrupados por Categoria"), ln=True, align="C")
        pdf.ln(5)

        global_idx = 1
        for cat in CATEGORIAS:
            pilotos_cat = []
            for p in pilotos:
                if p.get("categoria") == cat:
                    pilotos_cat.append((nombre_visible(p), p.get("placa", "-")))
                if p.get("categoria2") == cat:
                    placa_cat2 = p.get("placa2", "-")
                    pilotos_cat.append((
                        nombre_visible(p),
                        placa_cat2 if placa_cat2 not in ("", "-", None) else p.get("placa", "-"),
                    ))
            if not pilotos_cat:
                continue

            # Título de Categoría
            pdf.set_font("Helvetica", "B", 10)
            pdf.set_fill_color(200, 220, 240)
            pdf.cell(0, 7, limpiar_texto(f" CATEGORIA: {cat.upper()} ({len(pilotos_cat)} pilotos)"), border=1, ln=True, fill=True)

            # Encabezados de Tabla
            pdf.set_font("Helvetica", "B", 9)
            pdf.set_fill_color(240, 240, 240)
            widths = [15, 120, 55]
            headers = ["#", "Nombre Completo", "Placa / Dorsal"]
            for i, h in enumerate(headers):
                pdf.cell(widths[i], 7, limpiar_texto(h), border=1, align="C", fill=True)
            pdf.ln()

            # Filas de Pilotos por Categoría
            pdf.set_font("Helvetica", "", 9)
            for nombre_p, placa_p in pilotos_cat:
                pdf.cell(widths[0], 7, str(global_idx), border=1, align="C")
                pdf.cell(widths[1], 7, limpiar_texto(nombre_p), border=1, align="L")
                pdf.cell(widths[2], 7, limpiar_texto(placa_p), border=1, align="C")
                pdf.ln()
                global_idx += 1
            pdf.ln(3)

    # ----------------------------------------------------
    # REPORTE: NOMBRE Y DATOS DE PAGO (SEPARADO POR MEDIO / DESTINATARIO)
    # ----------------------------------------------------
    else:
        pdf.cell(0, 8, limpiar_texto("Reporte de Datos de Pago Separados por Medio y Destinatario"), ln=True, align="C")
        pdf.ln(5)

        secciones = [
            ("Efectivo - Mercedes", lambda p: p.get("medio") == "Efectivo" and p.get("destinatario") == "Mercedes"),
            ("Efectivo - Marcelo", lambda p: p.get("medio") == "Efectivo" and p.get("destinatario") == "Marcelo"),
            ("Efectivo - Lourdes", lambda p: p.get("medio") == "Efectivo" and p.get("destinatario") == "Lourdes"),
            ("Transferencia a Mercedes", lambda p: p.get("medio") == "Transferencia" and p.get("destinatario") == "Mercedes"),
            ("Transferencia a Marcelo", lambda p: p.get("medio") == "Transferencia" and p.get("destinatario") == "Marcelo"),
            ("Transferencia a Lourdes", lambda p: p.get("medio") == "Transferencia" and p.get("destinatario") == "Lourdes"),
            ("Otros / Sin Pago", lambda p: not (
                p.get("medio") in ["Efectivo", "Transferencia"] and
                p.get("destinatario") in ["Mercedes", "Marcelo", "Lourdes"]
            ))
        ]

        pagos = lista_pagos(pilotos)

        global_idx = 1
        for titulo_sec, filtro in secciones:
            pilotos_sec = [p for p in pagos if filtro(p)]
            if not pilotos_sec:
                continue

            total_sec = sum(p.get("monto", 0.0) for p in pilotos_sec)

            # Título de Sección
            pdf.set_font("Helvetica", "B", 10)
            pdf.set_fill_color(220, 235, 220)
            pdf.cell(0, 7, limpiar_texto(f" {titulo_sec.upper()} ({len(pilotos_sec)} pagos) - Total: ${total_sec:,.0f}"), border=1, ln=True, fill=True)

            # Encabezados
            widths = [10, 65, 45, 35, 35]
            headers = ["#", "Nombre Completo", "Categoria", "Situacion", "Monto ($)"]

            pdf.set_font("Helvetica", "B", 8)
            pdf.set_fill_color(240, 240, 240)
            for i, h in enumerate(headers):
                pdf.cell(widths[i], 7, limpiar_texto(h), border=1, align="C", fill=True)
            pdf.ln()

            # Filas
            pdf.set_font("Helvetica", "", 8)
            for p in pilotos_sec:
                pdf.cell(widths[0], 7, str(global_idx), border=1, align="C")
                pdf.cell(widths[1], 7, _ajustar(pdf, p["nombre"], widths[1]), border=1, align="L")
                pdf.cell(widths[2], 7, _ajustar(pdf, p.get("categoria", "-"), widths[2]), border=1, align="L")
                pdf.cell(widths[3], 7, _ajustar(pdf, p.get("situacion", "-"), widths[3]), border=1, align="C")
                pdf.cell(widths[4], 7, limpiar_texto(f"${p.get('monto', 0):,.0f}"), border=1, align="R")
                pdf.ln()
                global_idx += 1
            pdf.ln(4)

        _agregar_bloque_seguro_pdf(pdf, pilotos, pagos_seguro, precio_seguro, seguros_bonificados)
        _agregar_bloque_gastos_y_resumen_pdf(pdf, pilotos, gastos, pagos_seguro, precio_seguro, seguros_bonificados)

    # Exportación robusta a bytes (compatible con fpdf y fpdf2)
    out = pdf.output()
    if not out:
        out = pdf.output(dest="S")
    if isinstance(out, str):
        return out.encode('latin1')
    elif isinstance(out, bytearray):
        return bytes(out)
    return out


# ==========================================
# RESPALDO Y BASE DE DATOS (JSON, Excel, CSV, Word)
# ==========================================
CAMPOS_PILOTO = [
    "nombre", "documento", "fecha_nacimiento", "edad",
    "placa", "telefono", "categoria", "situacion",
    "monto", "medio", "destinatario",
    "monto2", "medio2", "destinatario2",
    "categoria2", "placa2",
    "monto_extra", "medio_extra", "destinatario_extra",
    "monto_extra2", "medio_extra2", "destinatario_extra2",
    "es_segunda", "titular",
    "numero_entregado", "deslinde_firmado", "excluir_seguro", "descripcion"
]
CAMPOS_GASTO = ["descripcion", "categoria", "monto", "medio"]
CAMPOS_BASE_PILOTO = [
    "documento", "nombre", "fecha_nacimiento", "edad",
    "telefono", "placa_habitual", "categoria_habitual", "notas"
]
CAMPOS_PAGO_SEGURO = ["fecha", "monto", "medio", "origen", "nota"]


def _armar(pilotos, gastos, historial, config=None, base_pilotos=None, pagos_seguro=None):
    base_src = base_pilotos if base_pilotos is not None else st.session_state.base_pilotos
    seg_src = pagos_seguro if pagos_seguro is not None else st.session_state.pagos_seguro
    return {
        "pilotos": [_norm_piloto(p) for p in pilotos if str(p.get("nombre", "") or "").strip()],
        "gastos": [_norm_gasto(g) for g in gastos if str(g.get("descripcion", "") or "").strip()],
        "historial": [str(h) for h in historial if str(h).strip()],
        "config": _normalizar_config(config if config is not None else st.session_state.config),
        "base_pilotos": [_norm_piloto_base(b) for b in base_src if str(b.get("nombre", "") or "").strip()],
        "pagos_seguro": [_norm_pago_seguro(ps) for ps in seg_src if _num(ps.get("monto")) > 0],
    }


def _clasificar(tablas):
    """tablas: lista de (encabezados, filas). Detecta qué es cada tabla."""
    pilotos, gastos, historial, base_pilotos, pagos_seguro = [], [], [], [], []
    for headers, filas in tablas:
        hs = [_clave(h) for h in headers]
        dicts = [dict(zip(hs, f)) for f in filas]
        if "situacion" in hs or ("nombre" in hs and "monto" in hs):
            pilotos += dicts
        elif "origen" in hs and "medio" in hs and "monto" in hs:
            pagos_seguro += dicts
        elif "documento" in hs or "fecha_nacimiento" in hs or "placa_habitual" in hs or "nombre" in hs:
            base_pilotos += dicts
        elif "descripcion" in hs:
            gastos += dicts
        elif "registro" in hs:
            historial += [d.get("registro", "") for d in dicts]
    return _armar(pilotos, gastos, historial, base_pilotos=base_pilotos, pagos_seguro=pagos_seguro)


def leer_respaldo(archivo):
    nombre = archivo.name.lower()
    raw = archivo.getvalue()

    if nombre.endswith(".json"):
        d = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(d, dict):
            raise ValueError("El JSON no tiene el formato esperado.")
        datos = _armar(
            d.get("pilotos", []),
            d.get("gastos", []),
            d.get("historial", []),
            d.get("config"),
            d.get("base_pilotos", []),
            d.get("pagos_seguro", []),
        )

    elif nombre.endswith((".xlsx", ".xlsm")):
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise ValueError("Falta agregar 'openpyxl' al requirements.txt")
        wb = load_workbook(io.BytesIO(raw), data_only=True)
        tablas = []
        for ws in wb.worksheets:
            filas = [list(r) for r in ws.iter_rows(values_only=True)
                     if any(c not in (None, "") for c in r)]
            if filas:
                tablas.append((filas[0], filas[1:]))
        datos = _clasificar(tablas)

    elif nombre.endswith(".csv"):
        texto = raw.decode("utf-8-sig", errors="replace")
        try:
            dialecto = csv.Sniffer().sniff(texto[:2000], delimiters=",;\t")
        except csv.Error:
            dialecto = csv.excel
        filas = [f for f in csv.reader(io.StringIO(texto), dialecto) if any(f)]
        datos = _clasificar([(filas[0], filas[1:])]) if filas else _armar([], [], [], base_pilotos=[], pagos_seguro=[])

    elif nombre.endswith(".docx"):
        try:
            from docx import Document
        except ImportError:
            raise ValueError("Falta agregar 'python-docx' al requirements.txt")
        doc = Document(io.BytesIO(raw))
        tablas = []
        for t in doc.tables:
            filas = [[c.text for c in r.cells] for r in t.rows]
            if filas:
                tablas.append((filas[0], filas[1:]))
        datos = _clasificar(tablas)

    else:
        raise ValueError("Formato no soportado. Usá JSON, Excel (.xlsx), CSV o Word (.docx). "
                         "El PDF es solo de lectura y no se puede importar.")

    if not (datos["pilotos"] or datos["gastos"] or datos["historial"] or datos["base_pilotos"] or datos["pagos_seguro"]):
        raise ValueError("No encontré datos reconocibles en el archivo.")
    return datos


def exportar_excel(datos):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Pilotos"
    ws.append(CAMPOS_PILOTO)
    for p in datos["pilotos"]:
        ws.append([p.get(c, "") for c in CAMPOS_PILOTO])
    ws = wb.create_sheet("Gastos")
    ws.append(CAMPOS_GASTO)
    for g in datos["gastos"]:
        ws.append([g.get(c, "") for c in CAMPOS_GASTO])
    ws = wb.create_sheet("Pagos_Seguro")
    ws.append(CAMPOS_PAGO_SEGURO)
    for ps in datos.get("pagos_seguro", []):
        ws.append([ps.get(c, "") for c in CAMPOS_PAGO_SEGURO])
    ws = wb.create_sheet("Historial")
    ws.append(["registro"])
    for h in datos["historial"]:
        ws.append([h])
    ws = wb.create_sheet("Base_Pilotos")
    ws.append(CAMPOS_BASE_PILOTO)
    for b in datos.get("base_pilotos", []):
        ws.append([b.get(c, "") for c in CAMPOS_BASE_PILOTO])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def exportar_word(datos):
    from docx import Document
    doc = Document()
    doc.add_heading("Respaldo - Sistema de Caja Enduro", level=1)

    def tabla(titulo, campos, filas):
        doc.add_heading(titulo, level=2)
        t = doc.add_table(rows=1, cols=len(campos))
        t.style = "Table Grid"
        for i, c in enumerate(campos):
            t.rows[0].cells[i].text = c
        for fila in filas:
            celdas = t.add_row().cells
            for i, v in enumerate(fila):
                celdas[i].text = str(v)

    tabla("Pilotos", CAMPOS_PILOTO,
          [[p.get(c, "") for c in CAMPOS_PILOTO] for p in datos["pilotos"]])
    tabla("Gastos", CAMPOS_GASTO,
          [[g.get(c, "") for c in CAMPOS_GASTO] for g in datos["gastos"]])
    tabla("Pagos del Seguro", CAMPOS_PAGO_SEGURO,
          [[ps.get(c, "") for c in CAMPOS_PAGO_SEGURO] for ps in datos.get("pagos_seguro", [])])
    tabla("Base de Pilotos", CAMPOS_BASE_PILOTO,
          [[b.get(c, "") for c in CAMPOS_BASE_PILOTO] for b in datos.get("base_pilotos", [])])
    tabla("Historial", ["registro"], [[h] for h in datos["historial"]])
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ==========================================
# REPORTE RESUMEN (PDF, Excel, Word, CSV, JSON, Texto)
# ==========================================
FORMATOS_REPORTE = ["PDF (.pdf)", "Excel (.xlsx)", "Word (.docx)", "CSV (.csv)", "JSON (.json)", "Texto (.txt)"]


class Monto(float):
    """Valor en pesos: se muestra con $ en pantalla/PDF/Word y se guarda como número en Excel/JSON."""


def _fmt_celda(v):
    if isinstance(v, Monto):
        f = float(v)
        return f"${f:,.0f}" if abs(f - round(f)) < 0.005 else f"${f:,.2f}"
    return "" if v is None else str(v)


def _medio_gasto(g):
    """Medio de pago de un gasto; los gastos viejos sin dato se toman como Efectivo."""
    return "Transferencia" if _clave(g.get("medio", "")).startswith("transf") else "Efectivo"


def calcular_reporte(pilotos, gastos, pagos_seguro, precio_seguro, seguros_bonificados=0):
    """Arma todos los datos del reporte resumen. Devuelve secciones (para mostrar/exportar) y datos (para JSON)."""
    pagos_seguro = pagos_seguro or []
    titulares = [p for p in pilotos if not p.get("es_segunda")]
    segundas = [p for p in pilotos if p.get("es_segunda")]
    dobles = [p for p in titulares if p.get("categoria2")]
    deudores = [p for p in titulares if p.get("situacion") == "Adeuda"]
    gratis = [p for p in titulares if p.get("situacion") == "Gratis"]
    excluidos = [p for p in titulares if p.get("excluir_seguro")]

    bonif_global = max(0, int(seguros_bonificados or 0))
    bonif_total = len(excluidos) + bonif_global
    a_rendir = max(0, len(titulares) - bonif_total)
    precio = float(precio_seguro or 0.0)
    total_seguro = a_rendir * precio
    res_seg = resumen_pago_seguro(total_seguro, pagos_seguro)
    res_fin = calcular_resumen_financiero(pilotos, gastos, pagos_seguro, precio_seguro, seguros_bonificados)

    secciones = []

    def sec(titulo, lineas=None, enc=None, filas=None):
        secciones.append({
            "titulo": titulo,
            "lineas": list(lineas or []),
            "tabla": (list(enc), [list(f) for f in filas]) if enc and filas else None,
        })

    # Cuadro ejecutivo inicial: todo junto en un solo vistazo
    enc_gen, filas_gen = _armar_tabla_caja_completa(res_fin, incluir_ingresos=True)
    lineas_gen = [
        "Gastos extra y seguro se llevan por separado. Este cuadro reúne ambos junto con lo recaudado para verlo todo de una vez.",
        f"Pilotos titulares: {len(titulares)} | Seguros a rendir: {a_rendir} x {_fmt_celda(Monto(precio))} = {_fmt_celda(Monto(total_seguro))} "
        f"| Pagado al seguro: {_fmt_celda(Monto(res_seg['total_pagado']))} "
        + (f"(Excedente: {_fmt_celda(Monto(res_seg['excedente']))})" if res_seg["excedente"] > 0 else f"(Falta: {_fmt_celda(Monto(res_seg['falta_pagar']))})"),
    ]
    sec(
        "RESUMEN GENERAL A LA VISTA (CAJA COMPLETA)",
        lineas_gen,
        enc_gen,
        filas_gen,
    )

    # 1. Pilotos totales y doble categoría
    lineas = [f"Pilotos totales (titulares): {len(titulares)}"]
    if segundas:
        lineas.append(
            f"Inscripciones totales: {len(pilotos)} (incluye {len(segundas)} segunda(s) inscripción(es) "
            f"con otra placa, que no cuentan como piloto nuevo)"
        )
        for p in segundas:
            lineas.append(f"2da inscripción: {p['nombre']} ({p.get('categoria', '-')}, {p.get('situacion', '-')})")
    lineas.append(
        f"Pilotos con doble categoría: {len(dobles)}" if dobles else "Ningún piloto con doble categoría."
    )
    sec(
        "1. PILOTOS TOTALES", lineas,
        ["#", "Piloto con doble categoría", "Categorías"],
        [[i, p["nombre"], categorias_texto(p)] for i, p in enumerate(dobles, 1)],
    )

    # 2. Pilotos que deben
    sec(
        "2. PILOTOS QUE DEBEN",
        [f"Cantidad: {len(deudores)}" if deudores else "Ningún piloto adeuda."],
        ["#", "Nombre", "Categoría"],
        [[i, p["nombre"], categorias_texto(p)] for i, p in enumerate(deudores, 1)],
    )

    # 3. Pilotos gratis
    sec(
        "3. PILOTOS GRATIS",
        [f"Cantidad: {len(gratis)}" if gratis else "Ningún piloto figura como gratis."],
        ["#", "Nombre", "Categoría"],
        [[i, p["nombre"], categorias_texto(p)] for i, p in enumerate(gratis, 1)],
    )

    # 4. Cantidad de pilotos por monto abonado
    grupos = {}
    for p in pilotos:
        m = round(monto_inscripcion_piloto(p), 2)
        if m > 0:
            g = grupos.setdefault(m, {"cant": 0, "sit": set()})
            g["cant"] += 1
            g["sit"].add(p.get("situacion", "-"))
    filas_monto = [
        [Monto(m), grupos[m]["cant"], ", ".join(sorted(grupos[m]["sit"])), Monto(m * grupos[m]["cant"])]
        for m in sorted(grupos)
    ]
    if filas_monto:
        filas_monto.append([
            "TOTAL", sum(g["cant"] for g in grupos.values()), "",
            Monto(sum(m * g["cant"] for m, g in grupos.items())),
        ])
    nota_monto = ["Incluye las segundas inscripciones (otra placa)."] if segundas and filas_monto else []
    sec(
        "4. PILOTOS POR MONTO ABONADO (INSCRIPCIÓN)",
        nota_monto or ([] if filas_monto else ["Todavía no hay pagos de inscripción registrados."]),
        ["Monto abonado", "Cantidad", "Situación", "Subtotal"],
        filas_monto,
    )

    grupos_extra = {}
    for p in pilotos:
        m = round(monto_extra_piloto(p), 2)
        if m > 0:
            grupos_extra[m] = grupos_extra.get(m, 0) + 1
    if grupos_extra:
        sec(
            "4b. PAGOS POR CATEGORÍA EXTRA (DOBLE CATEGORÍA)",
            [],
            ["Monto abonado", "Cantidad", "Subtotal"],
            [[Monto(m), c, Monto(m * c)] for m, c in sorted(grupos_extra.items())]
            + [["TOTAL", sum(grupos_extra.values()), Monto(sum(m * c for m, c in grupos_extra.items()))]],
        )

    # 5. Pilotos contados para el seguro
    lineas = [
        f"Pilotos titulares: {len(titulares)}",
        f"Bonificados por el seguro (global): {bonif_global}",
        f"Bonificados individuales (no rinden): {len(excluidos)}"
        + (": " + ", ".join(p["nombre"] for p in excluidos) if excluidos else ""),
        f"Total de seguros bonificados: {bonif_total}",
        f"Pilotos contados para el seguro (a pagar): {a_rendir}",
        f"Valor por piloto: {_fmt_celda(Monto(precio))} | Total a pagar al seguro: {_fmt_celda(Monto(total_seguro))}",
    ]
    sec("5. PILOTOS CONTADOS PARA EL SEGURO", lineas)

    # 6. Pagos realizados al seguro
    lineas = [
        f"Total a pagar: {_fmt_celda(Monto(res_seg['total_a_pagar']))}",
        f"Pagado al seguro: {_fmt_celda(Monto(res_seg['total_pagado']))}",
    ]
    if res_seg["excedente"] > 0:
        lineas.append(f"Falta por pagar: $0 (excedente: {_fmt_celda(Monto(res_seg['excedente']))})")
    else:
        lineas.append(f"Falta por pagar: {_fmt_celda(Monto(res_seg['falta_pagar']))}")
    if res_seg["por_medio"]:
        lineas.append("Por forma de pago: " + " | ".join(
            f"{m}: {_fmt_celda(Monto(v))}" for m, v in res_seg["por_medio"].items()
        ))
    if res_seg["por_origen"]:
        lineas.append("Por quién lo pagó: " + " | ".join(
            f"{o}: {_fmt_celda(Monto(v))}" for o, v in res_seg["por_origen"].items()
        ))
    lineas.append("El seguro se contabiliza aparte de los gastos extra (ver cuadro inicial y sección 9).")
    sec(
        "6. PAGOS AL SEGURO (APARTE DE GASTOS EXTRA)", lineas,
        ["#", "Fecha", "Forma", "Origen", "Monto", "Nota"],
        [
            [i, formatear_fecha_visible(ps.get("fecha", "")), ps.get("medio", "-"), ps.get("origen", "-"),
             Monto(float(ps.get("monto", 0.0) or 0.0)), ps.get("nota", "") or "-"]
            for i, ps in enumerate(pagos_seguro, 1)
        ],
    )

    # 7. Efectivo y transferencia por persona
    pagos = lista_pagos(pilotos)
    personas = list(DESTINATARIOS_BASE)
    for pg in pagos:
        d = pg.get("destinatario", "Ninguno")
        if d not in ("Ninguno", "-", "") and d not in personas:
            personas.append(d)

    def _sumar(filtro, medio):
        return sum(pg["monto"] for pg in pagos if filtro(pg) and pg["medio"] == medio)

    filas_pers = []
    tot_ef = tot_tr = 0.0
    for pers in personas:
        ef = _sumar(lambda pg, pers=pers: pg["destinatario"] == pers, "Efectivo")
        tr = _sumar(lambda pg, pers=pers: pg["destinatario"] == pers, "Transferencia")
        filas_pers.append([pers, Monto(ef), Monto(tr), Monto(ef + tr)])
        tot_ef += ef
        tot_tr += tr
    ef_sd = _sumar(lambda pg: pg["destinatario"] not in personas, "Efectivo")
    tr_sd = _sumar(lambda pg: pg["destinatario"] not in personas, "Transferencia")
    if ef_sd > 0 or tr_sd > 0:
        filas_pers.append(["Sin destinatario", Monto(ef_sd), Monto(tr_sd), Monto(ef_sd + tr_sd)])
        tot_ef += ef_sd
        tot_tr += tr_sd
    filas_pers.append(["TOTAL GENERAL", Monto(tot_ef), Monto(tot_tr), Monto(tot_ef + tot_tr)])
    sec(
        "7. RECAUDADO POR PERSONA (EFECTIVO Y TRANSFERENCIA)",
        [
            f"Total en efectivo: {_fmt_celda(Monto(tot_ef))} | Total en transferencia: {_fmt_celda(Monto(tot_tr))} "
            f"| Total recaudado: {_fmt_celda(Monto(tot_ef + tot_tr))}"
        ],
        ["Persona", "Efectivo", "Transferencia", "Total"],
        filas_pers,
    )

    # 8. Gastos extra en efectivo y transferencia (sin incluir el seguro)
    def _es_servicio(g):
        return g.get("categoria") == "Pago de servicios"

    gastos_ef = res_fin["gastos_extra"]["efectivo"]
    gastos_tr = res_fin["gastos_extra"]["transferencia"]
    gastos_serv = res_fin["gastos_extra"]["servicios"]
    gastos_otr_cat = res_fin["gastos_extra"]["otros_cat"]
    filas_cat = []
    for nombre_cat, filtro_cat in (
        ("Pago de servicios", _es_servicio),
        ("Otros", lambda g: not _es_servicio(g)),
    ):
        ef = sum(g["monto"] for g in gastos if filtro_cat(g) and _medio_gasto(g) == "Efectivo")
        tr = sum(g["monto"] for g in gastos if filtro_cat(g) and _medio_gasto(g) == "Transferencia")
        filas_cat.append([nombre_cat, Monto(ef), Monto(tr), Monto(ef + tr)])
    filas_cat.append(["TOTAL GASTOS EXTRA", Monto(gastos_ef), Monto(gastos_tr), Monto(gastos_ef + gastos_tr)])
    nota_solo_extra = "Solo incluye gastos extra de la organización; NO incluye el seguro (se registra aparte)."
    sec(
        "8. GASTOS EXTRA (EFECTIVO Y TRANSFERENCIA — SIN SEGURO)",
        [
            nota_solo_extra,
            f"Gastos extra en efectivo: {_fmt_celda(Monto(gastos_ef))} | Gastos extra en transferencia: "
            f"{_fmt_celda(Monto(gastos_tr))} | Total gastos extra: {_fmt_celda(Monto(gastos_ef + gastos_tr))}",
        ] if gastos else [nota_solo_extra, "No hay gastos extra registrados."],
        ["Categoría", "Efectivo", "Transferencia", "Total"],
        filas_cat if gastos else [],
    )
    if gastos:
        sec(
            "8b. DETALLE DE GASTOS EXTRA", [],
            ["#", "Descripción", "Categoría", "Medio", "Monto"],
            [
                [i, g.get("descripcion", ""), g.get("categoria", "Otros"), _medio_gasto(g), Monto(g["monto"])]
                for i, g in enumerate(gastos, 1)
            ],
        )

    # 9. Comparativa directa: Gastos extra + Seguro aparte = Total salidas y cierre
    enc_sal, filas_sal = _armar_tabla_caja_completa(res_fin, incluir_ingresos=False)
    sec(
        "9. SALIDAS TOTALES (GASTOS EXTRA + SEGURO APARTE)",
        [
            "Aquí se juntan los gastos extra y el seguro pagado para ver el total real que salió por cada medio sin sumar a mano.",
            f"Recaudado: {_fmt_celda(Monto(res_fin['ingresos']['total']))} | "
            f"Salidas reales: {_fmt_celda(Monto(res_fin['salidas_reales']['total']))} | "
            f"Saldo real en caja: {_fmt_celda(Monto(res_fin['saldo_real_caja']['total']))} | "
            f"Fondo neto org.: {_fmt_celda(Monto(res_fin['fondo_neto']))}",
        ],
        enc_sal,
        filas_sal,
    )

    datos = {
        "fecha": datetime.date.today().isoformat(),
        "pilotos_totales": len(titulares),
        "inscripciones_totales": len(pilotos),
        "segundas_inscripciones": [p["nombre"] for p in segundas],
        "doble_categoria": [{"nombre": p["nombre"], "categorias": categorias_texto(p)} for p in dobles],
        "pilotos_que_deben": {"cantidad": len(deudores), "nombres": [p["nombre"] for p in deudores]},
        "pilotos_gratis": {"cantidad": len(gratis), "nombres": [p["nombre"] for p in gratis]},
        "pilotos_por_monto": [
            {"monto": m, "cantidad": grupos[m]["cant"], "situaciones": sorted(grupos[m]["sit"])}
            for m in sorted(grupos)
        ],
        "seguro": {
            "titulares": len(titulares),
            "bonificados_globales": bonif_global,
            "bonificados_individuales": [p["nombre"] for p in excluidos],
            "total_bonificados": bonif_total,
            "pilotos_contados": a_rendir,
            "precio_por_piloto": precio,
            "total_a_pagar": res_seg["total_a_pagar"],
            "total_pagado": res_seg["total_pagado"],
            "falta_pagar": res_seg["falta_pagar"],
            "excedente": res_seg["excedente"],
            "por_medio": res_seg["por_medio"],
            "por_origen": res_seg["por_origen"],
            "pagos": [dict(ps) for ps in pagos_seguro],
        },
        "recaudado_por_persona": [
            {"persona": f[0], "efectivo": float(f[1]), "transferencia": float(f[2]), "total": float(f[3])}
            for f in filas_pers
        ],
        "gastos": {
            "solo_gastos_extra": True,
            "nota": "Incluye solo gastos extra; el seguro se contabiliza aparte.",
            "servicios": gastos_serv,
            "otros": gastos_otr_cat,
            "efectivo": gastos_ef,
            "transferencia": gastos_tr,
            "total": gastos_ef + gastos_tr,
            "detalle": [
                {"descripcion": g.get("descripcion", ""), "categoria": g.get("categoria", "Otros"),
                 "medio": _medio_gasto(g), "monto": g["monto"]}
                for g in gastos
            ],
        },
        "resumen_caja_por_medio": {
            "ingresos": res_fin["ingresos"],
            "gastos_extra": {
                "efectivo": gastos_ef,
                "transferencia": gastos_tr,
                "otros": 0.0,
                "total": gastos_ef + gastos_tr,
            },
            "seguro_pagado": {
                "efectivo": res_fin["seguro"]["pagado_efectivo"],
                "transferencia": res_fin["seguro"]["pagado_transferencia"],
                "otros": res_fin["seguro"]["pagado_otros"],
                "total": res_fin["seguro"]["total_pagado"],
            },
            "total_salidas_reales": res_fin["salidas_reales"],
            "saldo_real_caja": res_fin["saldo_real_caja"],
            "seguro_total_a_pagar": res_fin["seguro"]["total_a_pagar"],
            "seguro_falta_pagar": res_fin["seguro"]["falta_pagar"],
            "seguro_excedente": res_fin["seguro"]["excedente"],
            "total_comprometido": res_fin["total_comprometido"],
            "fondo_neto_organizacion": res_fin["fondo_neto"],
        },
    }
    return {
        "fecha": datetime.date.today().strftime("%d/%m/%Y"),
        "secciones": secciones,
        "datos": datos,
    }


def generar_resumen_sencillo(
    pilotos,
    gastos,
    pagos_seguro,
    precio_seguro,
    seguros_bonificados=0,
    contar_exentos_en_seguro=False,
):
    """Genera un resumen sencillo en texto plano listo para copiar en WhatsApp o convertir a PDF."""
    from collections import Counter

    pilotos = pilotos or []
    gastos = gastos or []
    pagos_seguro = pagos_seguro or []

    # 1. Pilotos totales (titulares) y doble categoría
    titulares = [p for p in pilotos if not p.get("es_segunda")]
    total_pilotos = len(titulares)
    doble_cat = sum(1 for p in titulares if p.get("categoria2"))

    # 2. Pilotos que deben
    que_deben = [p["nombre"] for p in titulares if p.get("situacion") == "Adeuda"]

    # 3. Pilotos gratis
    pilotos_gratis = [p["nombre"] for p in titulares if p.get("situacion") == "Gratis"]

    # 4. Número de pilotos por monto abonado (inscripción)
    montos_pagados = Counter()
    for p in pilotos:
        monto = monto_inscripcion_piloto(p)
        if monto > 0 and p.get("situacion") != "Gratis":
            montos_pagados[int(round(monto))] += 1

    # 5 y 6. Pilotos contados en el seguro y monto a pagar
    bonif_global = max(0, int(seguros_bonificados or 0))
    if contar_exentos_en_seguro:
        pilotos_seguro = max(0, total_pilotos - bonif_global)
    else:
        excluidos = sum(1 for p in titulares if p.get("excluir_seguro"))
        pilotos_seguro = max(0, total_pilotos - excluidos - bonif_global)

    precio_unit = float(precio_seguro or 0.0)
    monto_a_pagar_seguro = pilotos_seguro * precio_unit
    res_seg = resumen_pago_seguro(monto_a_pagar_seguro, pagos_seguro)

    # 8. Total en transferencia y efectivo separado por persona
    pagos_todos = lista_pagos(pilotos)
    personas = list(DESTINATARIOS_BASE)
    for pg in pagos_todos:
        d = pg.get("destinatario", "Ninguno")
        if d not in ("Ninguno", "-", "") and d not in personas:
            personas.append(d)

    por_persona = {}
    for pers in personas:
        ef = sum(pg["monto"] for pg in pagos_todos if pg["destinatario"] == pers and pg["medio"] == "Efectivo")
        tr = sum(pg["monto"] for pg in pagos_todos if pg["destinatario"] == pers and pg["medio"] == "Transferencia")
        por_persona[pers] = {"Efectivo": ef, "Transferencia": tr}

    # 9. Total de gastos en efectivo y transferencia (solo gastos extras, sin seguro)
    gastos_efectivo = sum(
        float(g.get("monto", 0.0) or 0.0) for g in gastos if _medio_gasto(g) == "Efectivo"
    )
    gastos_transferencia = sum(
        float(g.get("monto", 0.0) or 0.0) for g in gastos if _medio_gasto(g) == "Transferencia"
    )

    lineas = [
        "RESUMEN SENCILLO",
        "----------------",
        f"Pilotos totales: {total_pilotos} ({doble_cat} en doble categoría)",
        f"Pilotos que deben ({len(que_deben)}): {', '.join(que_deben) if que_deben else 'Ninguno'}",
        f"Pilotos gratis ({len(pilotos_gratis)}): {', '.join(pilotos_gratis) if pilotos_gratis else 'Ninguno'}",
        "",
        "Pilotos por monto pagado:",
    ]

    if montos_pagados:
        for monto in sorted(montos_pagados.keys()):
            lineas.append(f"  - ${monto:,.0f}: {montos_pagados[monto]}")
    else:
        lineas.append("  - Sin registros")

    if res_seg["por_medio"]:
        medios_seg_txt = ", ".join(f"{m}: ${v:,.0f}" for m, v in res_seg["por_medio"].items())
    else:
        medios_seg_txt = "Sin pagos"

    lineas.extend([
        "",
        f"Pilotos contados en el seguro: {pilotos_seguro}",
        f"Monto a pagar al seguro: ${monto_a_pagar_seguro:,.0f}",
        f"Monto pagado al seguro: ${res_seg['total_pagado']:,.0f} ({medios_seg_txt})",
    ])
    if res_seg["excedente"] > 0:
        lineas.append(f"Saldo seguro: Saldado (Excedente: ${res_seg['excedente']:,.0f})")
    else:
        lineas.append(f"Falta pagar al seguro: ${res_seg['falta_pagar']:,.0f}")

    lineas.extend([
        "",
        "Total por persona:",
    ])

    for persona, totales in por_persona.items():
        lineas.append(
            f"  - {persona}: Efectivo ${totales['Efectivo']:,.0f} | Transferencia ${totales['Transferencia']:,.0f}"
        )

    lineas.extend([
        "",
        "Total de gastos (solo gastos extra, sin seguro):",
        f"  - Efectivo: ${gastos_efectivo:,.0f}",
        f"  - Transferencia: ${gastos_transferencia:,.0f}",
    ])

    return "\n".join(lineas)


def resumen_sencillo_a_pdf(texto_resumen):
    """Genera el Resumen Sencillo en formato PDF (solo datos, limpio y directo)."""
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Encabezado
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_x(pdf.l_margin)
    pdf.cell(0, 10, limpiar_texto("Resumen Sencillo - Sistema de Caja Enduro"), ln=True, align="C")
    pdf.set_font("Helvetica", "I", 10)
    pdf.set_x(pdf.l_margin)
    pdf.cell(0, 6, limpiar_texto(f"Generado el {datetime.date.today().strftime('%d/%m/%Y')}"), ln=True, align="C")
    pdf.ln(5)

    # Contenido (mismo formato de solo datos)
    lineas = texto_resumen.splitlines()
    for linea in lineas:
        if linea in ("RESUMEN SENCILLO", "----------------"):
            continue
        if not linea.strip():
            pdf.ln(3)
            continue
        es_subtitulo = linea.strip().endswith(":") and not linea.startswith("  -")
        pdf.set_x(pdf.l_margin)
        if es_subtitulo:
            pdf.set_font("Helvetica", "B", 11)
            pdf.cell(0, 7, limpiar_texto(linea), ln=True)
        else:
            pdf.set_font("Helvetica", "", 11)
            pdf.multi_cell(0, 6.5, limpiar_texto(linea))

    out = pdf.output()
    if not out:
        out = pdf.output(dest="S")
    if isinstance(out, str):
        return out.encode("latin1")
    elif isinstance(out, bytearray):
        return bytes(out)
    return out


def reporte_a_texto(rep):
    out = ["REPORTE RESUMEN - SISTEMA DE CAJA ENDURO", f"Generado el {rep['fecha']}", ""]
    for s in rep["secciones"]:
        out.append(s["titulo"])
        out.append("-" * len(s["titulo"]))
        out.extend(s["lineas"])
        if s["tabla"]:
            enc, filas = s["tabla"]
            out.append(" | ".join(enc))
            for f in filas:
                out.append(" | ".join(_fmt_celda(v) for v in f))
        out.append("")
    return "\n".join(out).encode("utf-8")


def reporte_a_csv(rep):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["REPORTE RESUMEN - SISTEMA DE CAJA ENDURO"])
    w.writerow(["Generado el", rep["fecha"]])
    for s in rep["secciones"]:
        w.writerow([])
        w.writerow([s["titulo"]])
        for linea in s["lineas"]:
            w.writerow([linea])
        if s["tabla"]:
            enc, filas = s["tabla"]
            w.writerow(enc)
            for f in filas:
                w.writerow([float(v) if isinstance(v, Monto) else v for v in f])
    return buf.getvalue().encode("utf-8-sig")


def reporte_a_json(rep):
    return json.dumps(rep["datos"], ensure_ascii=False, indent=4).encode("utf-8")


def reporte_a_excel(rep):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    negrita = Font(bold=True)
    relleno = PatternFill("solid", fgColor="E6E6F5")
    ws.append(["REPORTE RESUMEN - SISTEMA DE CAJA ENDURO"])
    ws.cell(row=ws.max_row, column=1).font = Font(bold=True, size=14)
    ws.append(["Generado el", rep["fecha"]])
    anchos = {}
    for s in rep["secciones"]:
        ws.append([])
        ws.append([s["titulo"]])
        fila_t = ws.max_row
        for c in range(1, 7):
            ws.cell(row=fila_t, column=c).fill = relleno
        ws.cell(row=fila_t, column=1).font = negrita
        for linea in s["lineas"]:
            ws.append([linea])
        if s["tabla"]:
            enc, filas = s["tabla"]
            ws.append(enc)
            for c in range(1, len(enc) + 1):
                ws.cell(row=ws.max_row, column=c).font = negrita
                anchos[c] = max(anchos.get(c, 0), len(str(enc[c - 1])))
            relleno_tot = PatternFill("solid", fgColor="F2F5FA")
            for f in filas:
                ws.append([float(v) if isinstance(v, Monto) else v for v in f])
                es_destacada = str(f[0]).startswith(("TOTAL", "(=)"))
                for c, v in enumerate(f, 1):
                    celda = ws.cell(row=ws.max_row, column=c)
                    if es_destacada:
                        celda.font = negrita
                        celda.fill = relleno_tot
                    if isinstance(v, Monto):
                        celda.number_format = '"$"#,##0.##'
                    anchos[c] = max(anchos.get(c, 0), len(_fmt_celda(v)))
    for c, a in anchos.items():
        ws.column_dimensions[ws.cell(row=1, column=c).column_letter].width = min(max(a + 3, 12), 60)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def reporte_a_word(rep):
    from docx import Document
    doc = Document()
    doc.add_heading("Reporte Resumen - Sistema de Caja Enduro", level=1)
    doc.add_paragraph(f"Generado el {rep['fecha']}")
    for s in rep["secciones"]:
        doc.add_heading(s["titulo"], level=2)
        for linea in s["lineas"]:
            doc.add_paragraph(linea)
        if s["tabla"]:
            enc, filas = s["tabla"]
            t = doc.add_table(rows=1, cols=len(enc))
            t.style = "Table Grid"
            for i, h in enumerate(enc):
                t.rows[0].cells[i].text = str(h)
            for f in filas:
                celdas = t.add_row().cells
                for i, v in enumerate(f):
                    celdas[i].text = _fmt_celda(v)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def reporte_a_pdf(rep):
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_x(pdf.l_margin)
    pdf.cell(0, 10, limpiar_texto("Reporte Resumen - Sistema de Caja Enduro"), ln=True, align="C")
    pdf.set_font("Helvetica", "I", 10)
    pdf.set_x(pdf.l_margin)
    pdf.cell(0, 6, limpiar_texto(f"Generado el {rep['fecha']}"), ln=True, align="C")
    pdf.ln(3)

    for s in rep["secciones"]:
        limite_y = 232 if s["tabla"] else 250
        if pdf.get_y() > limite_y:
            pdf.add_page()
        pdf.set_font("Helvetica", "B", 10)
        pdf.set_fill_color(230, 230, 245)
        pdf.set_x(pdf.l_margin)
        pdf.cell(0, 7, limpiar_texto(s["titulo"]), border=1, ln=True, fill=True)

        pdf.set_font("Helvetica", "", 9)
        for linea in s["lineas"]:
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, 5.5, limpiar_texto(linea), border=1)

        if s["tabla"]:
            enc, filas = s["tabla"]
            largos = []
            for c in range(len(enc)):
                mayor = max([len(str(enc[c]))] + [len(_fmt_celda(f[c])) for f in filas])
                largos.append(min(max(mayor, 5), 40))
            total_l = float(sum(largos))
            anchos = [190.0 * l / total_l for l in largos]

            pdf.set_font("Helvetica", "B", 8)
            pdf.set_fill_color(240, 240, 240)
            pdf.set_x(pdf.l_margin)
            for i, h in enumerate(enc):
                pdf.cell(anchos[i], 6, _ajustar(pdf, str(h), anchos[i]), border=1, align="C", fill=True)
            pdf.ln()

            pdf.set_font("Helvetica", "", 8)
            for f in filas:
                pdf.set_x(pdf.l_margin)
                es_total = str(f[0]).startswith(("TOTAL", "(=)"))
                if es_total:
                    pdf.set_font("Helvetica", "B", 8)
                    pdf.set_fill_color(242, 245, 250)
                for i, v in enumerate(f):
                    if isinstance(v, Monto):
                        alin = "R"
                    elif enc[i] in ("#", "Cantidad", "Fecha"):
                        alin = "C"
                    else:
                        alin = "L"
                    pdf.cell(anchos[i], 6, _ajustar(pdf, _fmt_celda(v), anchos[i]), border=1, align=alin, fill=es_total)
                pdf.ln()
                if es_total:
                    pdf.set_font("Helvetica", "", 8)
        pdf.ln(4)

    out = pdf.output()
    if not out:
        out = pdf.output(dest="S")
    if isinstance(out, str):
        return out.encode("latin1")
    elif isinstance(out, bytearray):
        return bytes(out)
    return out


def generar_archivo_reporte(rep, formato):
    """Devuelve (bytes, nombre_de_archivo, mime) del reporte en el formato elegido."""
    base = f"reporte_resumen_enduro_{datetime.date.today().isoformat()}"
    if formato.startswith("PDF"):
        return reporte_a_pdf(rep), base + ".pdf", "application/pdf"
    if formato.startswith("Excel"):
        return (reporte_a_excel(rep), base + ".xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if formato.startswith("Word"):
        return (reporte_a_word(rep), base + ".docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    if formato.startswith("CSV"):
        return reporte_a_csv(rep), base + ".csv", "text/csv"
    if formato.startswith("JSON"):
        return reporte_a_json(rep), base + ".json", "application/json"
    return reporte_a_texto(rep), base + ".txt", "text/plain"


def exportar_base_pilotos_json(lista_base):
    payload = {
        "tipo": "base_datos_pilotos_enduro",
        "fecha_exportacion": datetime.date.today().isoformat(),
        "total": len(lista_base),
        "base_pilotos": [_norm_piloto_base(b) for b in lista_base],
    }
    return json.dumps(payload, ensure_ascii=False, indent=4).encode("utf-8")


def exportar_base_pilotos_excel(lista_base):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Base_Pilotos"
    ws.append(CAMPOS_BASE_PILOTO)
    for b in lista_base:
        bn = _norm_piloto_base(b)
        ws.append([bn.get(c, "") for c in CAMPOS_BASE_PILOTO])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def exportar_base_pilotos_csv(lista_base):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CAMPOS_BASE_PILOTO)
    for b in lista_base:
        bn = _norm_piloto_base(b)
        writer.writerow([bn.get(c, "") for c in CAMPOS_BASE_PILOTO])
    return buf.getvalue().encode("utf-8-sig")


def leer_base_pilotos(archivo):
    """Lee un archivo de Base de Datos de Pilotos (.json, .xlsx, .csv, .docx)."""
    nombre = archivo.name.lower()
    raw = archivo.getvalue()
    registros = []

    if nombre.endswith(".json"):
        d = json.loads(raw.decode("utf-8-sig"))
        if isinstance(d, list):
            registros = d
        elif isinstance(d, dict):
            if d.get("base_pilotos"):
                registros = d["base_pilotos"]
            elif d.get("pilotos"):
                registros = d["pilotos"]
            else:
                raise ValueError("El JSON no contiene una lista de pilotos ('base_pilotos' o 'pilotos').")
        else:
            raise ValueError("Formato JSON no reconocido.")

    elif nombre.endswith((".xlsx", ".xlsm")):
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise ValueError("Falta agregar 'openpyxl' al requirements.txt")
        wb = load_workbook(io.BytesIO(raw), data_only=True)
        for ws in wb.worksheets:
            filas = [list(r) for r in ws.iter_rows(values_only=True)
                     if any(c not in (None, "") for c in r)]
            if len(filas) >= 2:
                hs = [_clave(h) for h in filas[0]]
                if "nombre" in hs or "documento" in hs:
                    registros.extend(dict(zip(hs, f)) for f in filas[1:])

    elif nombre.endswith(".csv"):
        texto = raw.decode("utf-8-sig", errors="replace")
        try:
            dialecto = csv.Sniffer().sniff(texto[:2000], delimiters=",;\t")
        except csv.Error:
            dialecto = csv.excel
        filas = [f for f in csv.reader(io.StringIO(texto), dialecto) if any(f)]
        if len(filas) >= 2:
            hs = [_clave(h) for h in filas[0]]
            registros = [dict(zip(hs, f)) for f in filas[1:]]

    elif nombre.endswith(".docx"):
        try:
            from docx import Document
        except ImportError:
            raise ValueError("Falta agregar 'python-docx' al requirements.txt")
        doc = Document(io.BytesIO(raw))
        for t in doc.tables:
            filas = [[c.text for c in r.cells] for r in t.rows]
            if len(filas) >= 2:
                hs = [_clave(h) for h in filas[0]]
                if "nombre" in hs or "documento" in hs:
                    registros.extend(dict(zip(hs, f)) for f in filas[1:])
    else:
        raise ValueError("Formato no soportado. Usá JSON, Excel (.xlsx), CSV o Word (.docx).")

    normalizados = [
        _norm_piloto_base(r) for r in registros
        if str(r.get("nombre", "") or "").strip()
    ]
    if not normalizados:
        raise ValueError("No encontré pilotos válidos en el archivo subido.")
    return normalizados


# ==========================================
# INTERFAZ Y NAVEGACIÓN
# ==========================================
st.title("🏎️ Sistema de Caja - Enduro")
st.caption("Gestión de inscripciones, pagos, gastos, base de pilotos y reportes de la organización")

# --- APARTADO ÚNICO DE PRECIOS EN LA BARRA LATERAL ---
with st.sidebar.expander("⚙️ Precios (Seguro y Tandas)", expanded=False):
    st.caption("Actualizá acá el seguro y los precios disponibles para elegir al inscribir.")
    nuevo_seguro = st.number_input(
        "Precio del Seguro ($):",
        min_value=0.0,
        value=get_precio_seguro(),
        step=1000.0,
        key="cfg_seguro_input",
    )
    nuevos_bonificados = st.number_input(
        "Seguros bonificados / gratis (no se pagan):",
        min_value=0,
        value=get_seguros_bonificados(),
        step=1,
        help="Cantidad de seguros regalados por la aseguradora que se descuentan del total a rendir.",
        key="cfg_seguros_bonificados_input",
    )

    tarifas_act = get_tarifas()
    if "cfg_cant_tarifas" not in st.session_state:
        st.session_state.cfg_cant_tarifas = len(tarifas_act)

    col_btn_t1, col_btn_t2 = st.columns(2)
    if col_btn_t1.button("➕ Tarifa", key="btn_add_tarifa"):
        st.session_state.cfg_cant_tarifas += 1
    if col_btn_t2.button("➖ Quitar", key="btn_del_tarifa") and st.session_state.cfg_cant_tarifas > 1:
        st.session_state.cfg_cant_tarifas -= 1

    nuevas_tarifas = []
    for idx_t in range(st.session_state.cfg_cant_tarifas):
        val_def = tarifas_act[idx_t] if idx_t < len(tarifas_act) else (tarifas_act[-1] + 10000.0)
        t_val = st.number_input(
            f"Precio {idx_t + 1} ($):",
            min_value=1.0,
            value=float(val_def),
            step=5000.0,
            key=f"cfg_tarifa_{idx_t}",
        )
        if t_val not in nuevas_tarifas:
            nuevas_tarifas.append(float(t_val))

    if st.button("💾 Guardar precios", key="btn_guardar_precios", type="primary"):
        st.session_state.config = _normalizar_config({
            "precio_seguro": nuevo_seguro,
            "tarifas": nuevas_tarifas,
            "seguros_bonificados": int(nuevos_bonificados),
        })
        st.session_state.cfg_cant_tarifas = len(st.session_state.config["tarifas"])
        st.session_state.historial.append(
            f"CONFIG PRECIOS: Seguro ${nuevo_seguro:,.0f} | Seguros bonificados: {int(nuevos_bonificados)} | Tarifas: {', '.join(f'${t:,.0f}' for t in st.session_state.config['tarifas'])}"
        )
        guardar_autoguardado()
        st.success("Precios actualizados.")
        st.rerun()

st.sidebar.markdown("---")

# --- SECCIÓN EN LA BARRA LATERAL: RESPALDO Y BASE DE DATOS ---
st.sidebar.header("📂 Respaldo general")

datos_resp = _armar(
    st.session_state.pilotos,
    st.session_state.gastos,
    st.session_state.historial,
    st.session_state.config,
    st.session_state.base_pilotos,
    st.session_state.pagos_seguro,
)

formato = st.sidebar.selectbox(
    "Descargar copia completa en:",
    ["JSON", "Excel (.xlsx)", "Word (.docx)", "PDF (solo lectura)"],
    key="formato_respaldo",
)
try:
    if formato == "JSON":
        data_d = json.dumps(datos_resp, ensure_ascii=False, indent=4).encode("utf-8")
        nom_d, mime_d = "copia_de_seguridad_caja.json", "application/json"
    elif formato.startswith("Excel"):
        data_d = exportar_excel(datos_resp)
        nom_d = "copia_de_seguridad_caja.xlsx"
        mime_d = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif formato.startswith("Word"):
        data_d = exportar_word(datos_resp)
        nom_d = "copia_de_seguridad_caja.docx"
        mime_d = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        data_d = generar_pdf(
            st.session_state.pilotos,
            "Completo",
            pagos_seguro=st.session_state.pagos_seguro,
            precio_seguro=get_precio_seguro(),
            seguros_bonificados=get_seguros_bonificados(),
            gastos=st.session_state.gastos,
        )
        nom_d, mime_d = "copia_de_seguridad_caja.pdf", "application/pdf"
    st.sidebar.download_button("💾 Descargar copia de seguridad", data=data_d,
                               file_name=nom_d, mime=mime_d)
except Exception as e:
    st.sidebar.error(f"No se pudo generar la copia: {e}")

st.sidebar.markdown("---")

archivo_subido = st.sidebar.file_uploader(
    "Importar copia de seguridad",
    type=["json", "xlsx", "xlsm", "csv", "docx"],
    key="uploader_respaldo",
)
if archivo_subido is not None:
    try:
        nuevos = leer_respaldo(archivo_subido)
    except Exception as e:
        st.sidebar.error(f"No se pudo leer el archivo: {e}")
    else:
        st.sidebar.info(
            f"Archivo leído: {len(nuevos['pilotos'])} pilotos, "
            f"{len(nuevos['gastos'])} gastos, "
            f"{len(nuevos.get('pagos_seguro', []))} pagos de seguro, "
            f"{len(nuevos.get('base_pilotos', []))} en base de pilotos."
        )
        if st.sidebar.button("✅ Reemplazar datos actuales con este archivo"):
            st.session_state.pilotos = nuevos["pilotos"]
            st.session_state.gastos = nuevos["gastos"]
            st.session_state.historial = nuevos["historial"]
            st.session_state.config = nuevos["config"]
            if nuevos.get("base_pilotos"):
                st.session_state.base_pilotos = nuevos["base_pilotos"]
            if nuevos.get("pagos_seguro"):
                st.session_state.pagos_seguro = nuevos["pagos_seguro"]
            st.session_state.cfg_cant_tarifas = len(st.session_state.config["tarifas"])
            guardar_autoguardado()
            st.sidebar.success("¡Datos restaurados!")

st.sidebar.markdown("---")

opciones_menu = [
    "1. Registrar Piloto",
    "2. Vista Rápida de Inscriptos",
    "3. Modificar / Eliminar Piloto",
    "4. Balance de Caja y Seguro",
    "5. Clasificación por Montos",
    "6. Gastos Extra",
    "7. Base de Datos de Pilotos",
    "8. Historial de Cambios",
    "9. Exportar PDF",
    "10. Reporte Resumen",
]
menu = st.sidebar.radio("Menú Principal", opciones_menu)

# ------------------------------------------
# 1. REGISTRAR PILOTO
# ------------------------------------------
if menu == "1. Registrar Piloto":
    st.header("📝 Registrar Nuevo Piloto")

    # Autocompletado opcional desde la Base de Datos de Pilotos
    piloto_base_sel = None
    if st.session_state.base_pilotos:
        with st.expander(f"🔎 Autocompletar desde Base de Datos de Pilotos ({len(st.session_state.base_pilotos)} disponibles)", expanded=False):
            busq_base_reg = st.text_input(
                "Filtrar por documento, teléfono o nombre:",
                placeholder="Ej: 38456123, 3834..., o Gómez",
                key="reg_busq_base",
            )
            qb = _clave(busq_base_reg)
            qd = _solo_digitos(busq_base_reg)
            coincidencias_b = []
            for b in st.session_state.base_pilotos:
                if not qb and not qd:
                    coincidencias_b.append(b)
                else:
                    match_txt = qb and (qb in _clave(b.get("nombre", "")) or qb in _clave(b.get("documento", "")) or qb in _clave(b.get("telefono", "")))
                    match_dig = qd and (qd in _solo_digitos(b.get("documento", "")) or qd in _solo_digitos(b.get("telefono", "")))
                    if match_txt or match_dig:
                        coincidencias_b.append(b)

            if coincidencias_b:
                opciones_b = ["— Carga manual (sin seleccionar) —"] + [
                    f"{i+1}. {b['nombre']} | DNI: {b.get('documento') or '-'} | Tel: {b.get('telefono') or '-'} | Edad: {edad_texto(b.get('fecha_nacimiento',''), b.get('edad'))}"
                    for i, b in enumerate(coincidencias_b)
                ]
                idx_b = st.selectbox(
                    f"Seleccionar piloto ({len(coincidencias_b)} encontrado/s):",
                    range(len(opciones_b)),
                    format_func=lambda x: opciones_b[x],
                    key="reg_sel_base",
                )
                if idx_b > 0:
                    piloto_base_sel = coincidencias_b[idx_b - 1]
            else:
                st.caption("Sin coincidencias en la base de datos.")

    opciones_situacion = ["Pagó Tarifa", "Solo Seguro", "Monto Personalizado", "Indistinto / Nulo", "Adeuda", "Gratis"]
    situacion_op = st.selectbox("Seleccione la Situación del Piloto:", opciones_situacion, key="reg_situacion_op")

    dividir_pago = False
    if situacion_op in ["Pagó Tarifa", "Solo Seguro", "Monto Personalizado"]:
        dividir_pago = st.checkbox(
            "Dividir en dos pagos (distinto medio de pago o distinta persona)",
            value=False,
            key="reg_dividir_pago",
        )

    tipo_insc = st.radio("Tipo de inscripción:", TIPOS_INSCRIPCION, key="reg_tipo_insc")

    titular = None
    if tipo_insc == TIPOS_INSCRIPCION[2]:
        titulares_reg = [p for p in st.session_state.pilotos if not p.get("es_segunda")]
        if not titulares_reg:
            st.warning("Todavía no hay pilotos registrados para vincular esta segunda inscripción.")
        else:
            idx_tit = st.selectbox(
                f"Piloto al que pertenece (Total titulares: {len(titulares_reg)}):",
                range(len(titulares_reg)),
                format_func=lambda i: f"{i+1}. {titulares_reg[i]['nombre']} (Placa: {titulares_reg[i].get('placa', '-')})",
                key="reg_titular",
            )
            titular = titulares_reg[idx_tit]
        st.info("Esta inscripción NO cuenta como otro piloto para el seguro.")
    elif tipo_insc == TIPOS_INSCRIPCION[1]:
        st.info("La doble categoría NO cuenta como otro piloto para el seguro. "
                "Se carga un pago extra aparte por la segunda categoría.")

    precio_seguro_actual = get_precio_seguro()
    tarifas_disponibles = get_tarifas()

    prefill = titular if titular else (piloto_base_sel or {})
    cat_prefill = prefill.get("categoria") or prefill.get("categoria_habitual") or CATEGORIAS[0]
    idx_cat_reg = CATEGORIAS.index(cat_prefill) if cat_prefill in CATEGORIAS else 0
    placa_prefill = prefill.get("placa_habitual", "") if piloto_base_sel and not titular else ""
    if placa_prefill == "-":
        placa_prefill = ""
    fnac_prefill = parsear_fecha_nacimiento(prefill.get("fecha_nacimiento", ""))

    with st.form("form_registro", clear_on_submit=True):
        col_n1, col_n2, col_n3 = st.columns([2, 1, 1])
        with col_n1:
            nombre = st.text_input("Nombre y Apellido del piloto:", value=prefill.get("nombre", ""))
        with col_n2:
            placa = st.text_input("Placa / Dorsal:", value=placa_prefill)
        with col_n3:
            categoria = st.selectbox("Categoría:", CATEGORIAS, index=idx_cat_reg)

        col_d1, col_d2, col_d3 = st.columns([1.1, 1.1, 1.2])
        with col_d1:
            documento = st.text_input("Documento / DNI (opcional):", value=prefill.get("documento", ""))
        with col_d2:
            fecha_nac_reg = st.date_input(
                "Fecha de nacimiento (opcional):",
                value=fnac_prefill,
                min_value=datetime.date(1930, 1, 1),
                max_value=datetime.date.today(),
                format="DD/MM/YYYY",
            )
        with col_d3:
            telefono = st.text_input("Teléfono (opcional):", value=prefill.get("telefono", ""))

        if fecha_nac_reg:
            edad_prev = calcular_edad(fecha_nac_reg)
            if edad_prev is not None:
                st.caption(f"🎂 Edad calculada automáticamente: **{edad_prev} años**")

        descripcion_piloto = st.text_input(
            "Descripción / Observación (opcional):",
            value="",
            placeholder="Ej: Falta copia DNI, número provisorio, etc.",
        )

        col_ctrl1, col_ctrl2, col_ctrl3, col_ctrl4 = st.columns(4)
        numero_entregado = col_ctrl1.checkbox("🔢 Número entregado", value=False)
        deslinde_firmado = col_ctrl2.checkbox("✍️ Deslinde firmado", value=False)
        excluir_seguro = col_ctrl3.checkbox(
            "🛡️ Seguro bonificado (no rinde)",
            value=False,
            help="Si se tilda, el seguro de este piloto no se contabiliza en el total a rendir.",
        )
        guardar_en_base = col_ctrl4.checkbox("🗂️ Guardar en Base de Pilotos", value=True)

        tarifa_elegida = tarifas_disponibles[0]
        monto_personalizado = 0.0

        if situacion_op == "Pagó Tarifa":
            tarifa_elegida = st.selectbox(
                "Seleccionar Precio de Tarifa:",
                tarifas_disponibles,
                format_func=lambda x: f"${x:,.0f}",
            )
        elif situacion_op == "Solo Seguro":
            st.info(f"Monto retenido por seguro: **${precio_seguro_actual:,.0f}**")
        elif situacion_op == "Monto Personalizado" and not dividir_pago:
            monto_personalizado = st.number_input("Ingrese el Monto Personalizado ($):", min_value=0.0, value=0.0, step=1000.0)
        elif situacion_op == "Indistinto / Nulo":
            st.info("Monto sin especificar o nulo: **$0**")
        elif situacion_op in ["Adeuda", "Gratis"]:
            st.info("Monto asignado: **$0**")

        monto1 = 0.0
        medio1 = "Ninguno"
        dest1 = "Ninguno"
        monto2 = 0.0
        medio2 = "Ninguno"
        dest2 = "Ninguno"

        if situacion_op in ["Pagó Tarifa", "Solo Seguro", "Monto Personalizado"]:
            if not dividir_pago:
                col_p1, col_p2 = st.columns(2)
                medio1 = col_p1.selectbox("Medio de pago:", MEDIOS_BASE, key="reg_medio1")
                dest1 = col_p2.selectbox("Destinatario del pago:", DESTINATARIOS_BASE, key="reg_dest1")
            else:
                st.markdown("**Pago 1**")
                p1_c1, p1_c2, p1_c3 = st.columns(3)
                monto1 = p1_c1.number_input("Monto Pago 1 ($):", min_value=0.0, value=0.0, step=1000.0, key="reg_m1")
                medio1 = p1_c2.selectbox("Medio Pago 1:", MEDIOS_BASE, key="reg_medio1_div")
                dest1 = p1_c3.selectbox("Destinatario Pago 1:", DESTINATARIOS_BASE, key="reg_dest1_div")

                st.markdown("**Pago 2**")
                p2_c1, p2_c2, p2_c3 = st.columns(3)
                monto2 = p2_c1.number_input("Monto Pago 2 ($):", min_value=0.0, value=0.0, step=1000.0, key="reg_m2")
                medio2 = p2_c2.selectbox("Medio Pago 2:", MEDIOS_BASE, index=1, key="reg_medio2_div")
                dest2 = p2_c3.selectbox("Destinatario Pago 2:", DESTINATARIOS_BASE, key="reg_dest2_div")

        extra = datos_extra_vacios()
        if tipo_insc == TIPOS_INSCRIPCION[1]:
            st.markdown("---")
            extra.update(campos_doble_categoria(key_prefix="reg"))

        enviado = st.form_submit_button("Registrar Piloto")

        if enviado:
            error_msg = None
            if len(nombre.strip()) < 3:
                error_msg = "Error: El nombre debe tener al menos 3 caracteres."
            elif tipo_insc == TIPOS_INSCRIPCION[2] and titular is None:
                error_msg = "Error: elegí el piloto al que pertenece esta segunda inscripción."
            elif tipo_insc == TIPOS_INSCRIPCION[1] and extra["categoria2"] == categoria:
                error_msg = "Error: la segunda categoría debe ser distinta a la primera."

            if error_msg is None and situacion_op in ["Pagó Tarifa", "Solo Seguro", "Monto Personalizado"]:
                if not dividir_pago:
                    monto_final, medio_pago, dest, sit_texto = resolver_situacion(
                        situacion_op, monto_personalizado, medio1, dest1, tarifa_elegida
                    )
                    monto2_final, medio2_pago, dest2_final = 0.0, "Ninguno", "Ninguno"
                else:
                    if situacion_op == "Pagó Tarifa":
                        objetivo = float(tarifa_elegida)
                        sit_texto = "Pagado"
                    elif situacion_op == "Solo Seguro":
                        objetivo = float(precio_seguro_actual)
                        sit_texto = "Solo Seguro"
                    else:
                        objetivo = float(monto1 + monto2)
                        sit_texto = "Personalizado"

                    if situacion_op in ["Pagó Tarifa", "Solo Seguro"] and abs((monto1 + monto2) - objetivo) > 0.01:
                        error_msg = (
                            f"Error: la suma de Pago 1 (${monto1:,.0f}) y Pago 2 (${monto2:,.0f}) "
                            f"es ${monto1 + monto2:,.0f}, pero debe ser igual a ${objetivo:,.0f}."
                        )
                    elif situacion_op == "Monto Personalizado" and (monto1 + monto2) <= 0:
                        error_msg = "Error: ingresá al menos un monto mayor a $0 entre Pago 1 y Pago 2."
                    else:
                        monto_final = float(monto1)
                        medio_pago = medio1 if monto1 > 0 else "Ninguno"
                        dest = dest1 if monto1 > 0 else "Ninguno"
                        monto2_final = float(monto2)
                        medio2_pago = medio2 if monto2 > 0 else "Ninguno"
                        dest2_final = dest2 if monto2 > 0 else "Ninguno"
            elif error_msg is None:
                monto_final, medio_pago, dest, sit_texto = resolver_situacion(situacion_op)
                monto2_final, medio2_pago, dest2_final = 0.0, "Ninguno", "Ninguno"

            if error_msg:
                st.error(error_msg)
            else:
                if tipo_insc == TIPOS_INSCRIPCION[2]:
                    extra["es_segunda"] = True
                    extra["titular"] = titular["nombre"]

                fnac_iso = fecha_nac_reg.isoformat() if fecha_nac_reg else ""
                edad_reg = calcular_edad(fnac_iso)

                nuevo_piloto = {
                    "nombre": nombre.strip(),
                    "documento": documento.strip(),
                    "fecha_nacimiento": fnac_iso,
                    "edad": edad_reg if edad_reg is not None else "",
                    "placa": placa.strip() if placa.strip() else "-",
                    "telefono": telefono.strip(),
                    "categoria": categoria,
                    "monto": monto_final,
                    "medio": medio_pago,
                    "destinatario": dest,
                    "monto2": monto2_final,
                    "medio2": medio2_pago,
                    "destinatario2": dest2_final,
                    "situacion": sit_texto,
                    "numero_entregado": bool(numero_entregado),
                    "deslinde_firmado": bool(deslinde_firmado),
                    "excluir_seguro": bool(excluir_seguro),
                    "descripcion": descripcion_piloto.strip(),
                    **extra,
                }
                st.session_state.pilotos.append(nuevo_piloto)

                if guardar_en_base:
                    upsert_piloto_en_base({
                        "documento": documento.strip(),
                        "nombre": nombre.strip(),
                        "fecha_nacimiento": fnac_iso,
                        "telefono": telefono.strip(),
                        "placa_habitual": placa.strip() if placa.strip() else "-",
                        "categoria_habitual": categoria,
                    })

                log = (
                    f"ALTA PILOTO: {nombre.strip()} | DNI: {documento.strip() or '-'} | Placa: {placa} | Cat: {categoria} | "
                    f"Situación: {sit_texto} | Pagos: {resumen_pagos_piloto(nuevo_piloto)} | "
                    f"Núm: {'Sí' if numero_entregado else 'No'} | Deslinde: {'Sí' if deslinde_firmado else 'No'} | "
                    f"Seguro bonif.: {'Sí' if excluir_seguro else 'No'}"
                )
                if extra["categoria2"]:
                    log += f" | 2da Cat: {extra['categoria2']} | Extra: ${monto_extra_piloto(nuevo_piloto):,.0f}"
                if extra["es_segunda"]:
                    log += f" | SEGUNDA INSCRIPCIÓN de {extra['titular']}"
                st.session_state.historial.append(log)

                guardar_autoguardado()
                st.success(f"¡Piloto {nombre.strip()} registrado con éxito!")


# ------------------------------------------
# 2. VISTA RÁPIDA DE INSCRIPTOS
# ------------------------------------------
elif menu == "2. Vista Rápida de Inscriptos":
    st.header("👀 Vista Rápida de Inscriptos")

    if not st.session_state.pilotos:
        st.info("No hay pilotos registrados todavía.")
    else:
        total_insc_vr = len(st.session_state.pilotos)
        titulares_vr = [p for p in st.session_state.pilotos if not p.get("es_segunda")]
        total_tit_vr = len(titulares_vr)
        excl_vr = sum(1 for p in titulares_vr if p.get("excluir_seguro"))
        bonif_vr = get_seguros_bonificados()
        a_rendir_vr = max(0, total_tit_vr - (excl_vr + bonif_vr))
        total_rec_vr = sum(monto_total_piloto(p) for p in st.session_state.pilotos)
        total_num_vr = sum(1 for p in st.session_state.pilotos if p.get("numero_entregado"))
        total_desl_vr = sum(1 for p in st.session_state.pilotos if p.get("deslinde_firmado"))

        cv1, cv2, cv3, cv4, cv5 = st.columns(5)
        cv1.metric("Total Inscripciones", total_insc_vr)
        if excl_vr > 0 or bonif_vr > 0:
            cv2.metric(
                "Pilotos (Seguro)",
                a_rendir_vr,
                delta=f"{total_tit_vr} tit. ({excl_vr} excl., {bonif_vr} bonif.)",
                delta_color="off",
            )
        else:
            cv2.metric("Pilotos (Seguro)", total_tit_vr)
        cv3.metric("Total Recaudado", f"${total_rec_vr:,.0f}")
        cv4.metric("N° Entregados", f"{total_num_vr}/{total_insc_vr}")
        cv5.metric("Deslindes", f"{total_desl_vr}/{total_insc_vr}")

        st.markdown("---")

        cf1, cf2, cf3, cf4 = st.columns([2, 1.2, 1.2, 1.3])
        busqueda_vr = cf1.text_input(
            "Buscar por nombre, placa, documento o teléfono:",
            placeholder="Ej: Pérez, 45, 38456123 o 3834...",
            key="vr_buscar",
        )
        filtro_cat_vr = cf2.selectbox("Categoría:", ["Todas"] + CATEGORIAS, key="vr_cat")
        filtro_sit_vr = cf3.selectbox(
            "Situación:",
            ["Todas", "Pagado", "Solo Seguro", "Personalizado", "Indistinto/Nulo", "Adeuda", "Gratis"],
            key="vr_sit",
        )
        filtro_ctrl_vr = cf4.selectbox(
            "Control:",
            ["Todos", "Falta N°", "Falta Deslinde", "Completos (N° y Deslinde)"],
            key="vr_ctrl",
        )

        q_vr = _clave(busqueda_vr)
        qd_vr = _solo_digitos(busqueda_vr)
        filtrados_vr = []
        for p in st.session_state.pilotos:
            if q_vr or qd_vr:
                texto_busq = _clave(
                    f"{nombre_visible(p)} {p.get('placa', '')} {p.get('placa2', '')} "
                    f"{p.get('documento', '')} {p.get('telefono', '')}"
                )
                dig_busq = _solo_digitos(f"{p.get('documento', '')} {p.get('telefono', '')}")
                coincide = (q_vr and q_vr in texto_busq) or (qd_vr and qd_vr in dig_busq)
                if not coincide:
                    continue
            if filtro_cat_vr != "Todas":
                if p.get("categoria") != filtro_cat_vr and p.get("categoria2") != filtro_cat_vr:
                    continue
            if filtro_sit_vr != "Todas" and p.get("situacion") != filtro_sit_vr:
                continue
            if filtro_ctrl_vr == "Falta N°" and p.get("numero_entregado"):
                continue
            if filtro_ctrl_vr == "Falta Deslinde" and p.get("deslinde_firmado"):
                continue
            if filtro_ctrl_vr == "Completos (N° y Deslinde)" and not (
                p.get("numero_entregado") and p.get("deslinde_firmado")
            ):
                continue
            filtrados_vr.append(p)

        modo_vista_vr = st.radio(
            "Modo de visualización:",
            ["Lista general numerada", "Agrupado por categoría"],
            horizontal=True,
            key="vr_modo_vista",
        )

        suma_vr = sum(monto_total_piloto(p) for p in filtrados_vr)
        st.markdown(
            f"**Total mostrado: {len(filtrados_vr)} de {total_insc_vr} inscripción(es) — "
            f"Monto acumulado: ${suma_vr:,.0f}**"
        )

        if not filtrados_vr:
            st.warning("Ningún piloto coincide con los filtros seleccionados.")
        elif modo_vista_vr == "Lista general numerada":
            tabla_vr = [fila_tabla_piloto(idx, p) for idx, p in enumerate(filtrados_vr, 1)]
            st.dataframe(tabla_vr, hide_index=True, use_container_width=True)
        else:
            for cat in CATEGORIAS:
                en_cat = [
                    p for p in filtrados_vr
                    if p.get("categoria") == cat or p.get("categoria2") == cat
                ]
                if not en_cat:
                    continue
                st.subheader(f"{cat} — Total: {len(en_cat)} inscripto(s)")
                tabla_cat = [fila_tabla_piloto(idx, p) for idx, p in enumerate(en_cat, 1)]
                st.dataframe(tabla_cat, hide_index=True, use_container_width=True)


# ------------------------------------------
# 3. MODIFICAR / ELIMINAR PILOTO
# ------------------------------------------
elif menu == "3. Modificar / Eliminar Piloto":
    st.header("✏️ Modificar / Eliminar y Control de Pilotos")

    if not st.session_state.pilotos:
        st.info("No hay pilotos registrados.")
    else:
        tab_mod, tab_ctrl = st.tabs([
            "Modificar / Eliminar Piloto",
            "✅ Control Rápido (Número y Deslinde)",
        ])

        with tab_mod:
            nombres_lista = [
                f"{i+1}. {nombre_visible(p)} (Placa: {p.get('placa','-')}) - ${monto_total_piloto(p):,.0f}"
                for i, p in enumerate(st.session_state.pilotos)
            ]
            seleccion = st.selectbox(
                f"Seleccione el piloto (Total: {len(nombres_lista)}):",
                range(len(nombres_lista)),
                format_func=lambda x: nombres_lista[x],
            )

            piloto_actual = st.session_state.pilotos[seleccion]

            st.subheader(f"Datos actuales de: {piloto_actual['nombre']}")
            col_a, col_b = st.columns(2)
            col_a.write(f"**Documento / DNI:** {piloto_actual.get('documento') or '-'}")
            col_a.write(
                f"**Fecha Nac. / Edad:** {formatear_fecha_visible(piloto_actual.get('fecha_nacimiento', ''))} "
                f"({edad_texto(piloto_actual.get('fecha_nacimiento', ''), piloto_actual.get('edad'))})"
            )
            col_a.write(f"**Placa / Dorsal:** {piloto_actual.get('placa', '-')}")
            col_a.write(f"**Categoría:** {piloto_actual.get('categoria', '-')}")
            col_a.write(f"**Situación:** {piloto_actual['situacion']}")
            col_a.write(f"**Teléfono:** {piloto_actual.get('telefono') or '-'}")

            col_b.write(f"**Inscripción total:** ${monto_inscripcion_piloto(piloto_actual):,.0f}")
            col_b.write(f"**Detalle pagos:** {resumen_pagos_piloto(piloto_actual)}")
            col_b.write(f"**Número entregado:** {'✅ Sí' if piloto_actual.get('numero_entregado') else '❌ No'}")
            col_b.write(f"**Deslinde firmado:** {'✅ Sí' if piloto_actual.get('deslinde_firmado') else '❌ No'}")
            col_b.write(f"**Seguro bonificado (no rinde):** {'✅ Sí' if piloto_actual.get('excluir_seguro') else '❌ No'}")
            col_b.write(f"**Descripción:** {piloto_actual.get('descripcion') or '-'}")
            if piloto_actual.get("categoria2"):
                col_a.write(f"**2da categoría:** {piloto_actual['categoria2']} (Placa: {piloto_actual.get('placa2', '-')})")
                extra_txt = f"${piloto_actual.get('monto_extra', 0.0):,.0f} ({piloto_actual.get('medio_extra', 'Ninguno')} → {piloto_actual.get('destinatario_extra', 'Ninguno')})"
                if float(piloto_actual.get("monto_extra2", 0.0) or 0.0) > 0:
                    extra_txt += f" + ${piloto_actual.get('monto_extra2', 0.0):,.0f} ({piloto_actual.get('medio_extra2', 'Ninguno')} → {piloto_actual.get('destinatario_extra2', 'Ninguno')})"
                col_b.write(f"**Pago extra:** {extra_txt}")
            if piloto_actual.get("es_segunda"):
                col_a.write(f"**Segunda inscripción de:** {piloto_actual.get('titular', '-')}")

            accion = st.radio("Acción a realizar:", ["Modificar", "Eliminar"], horizontal=True)

            if accion == "Eliminar":
                if st.button("🔴 Confirmar Eliminar", type="primary"):
                    p_borrado = st.session_state.pilotos.pop(seleccion)
                    log = f"BAJA PILOTO: {p_borrado['nombre']} | Placa: {p_borrado.get('placa','-')}"
                    st.session_state.historial.append(log)

                    guardar_autoguardado()
                    st.success("Piloto eliminado correctamente.")
                    st.rerun()

            else:
                opciones_situacion = ["Pagó Tarifa", "Solo Seguro", "Monto Personalizado", "Indistinto / Nulo", "Adeuda", "Gratis"]
                mapa_sit = {
                    "Pagado": "Pagó Tarifa",
                    "Solo Seguro": "Solo Seguro",
                    "Personalizado": "Monto Personalizado",
                    "Indistinto/Nulo": "Indistinto / Nulo",
                    "Adeuda": "Adeuda",
                    "Gratis": "Gratis",
                }
                sit_default = mapa_sit.get(piloto_actual.get("situacion"), "Pagó Tarifa")
                nueva_sit = st.selectbox(
                    "Nueva situación:",
                    opciones_situacion,
                    index=opciones_situacion.index(sit_default),
                    key=f"mod_situacion_op_{seleccion}",
                )

                dividir_pago_mod = False
                if nueva_sit in ["Pagó Tarifa", "Solo Seguro", "Monto Personalizado"]:
                    tiene_p2 = float(piloto_actual.get("monto2", 0.0) or 0.0) > 0
                    dividir_pago_mod = st.checkbox(
                        "Dividir en dos pagos (distinto medio de pago o distinta persona)",
                        value=tiene_p2,
                        key=f"mod_dividir_pago_{seleccion}",
                    )

                nuevo_tipo = st.radio(
                    "Tipo de inscripción:",
                    TIPOS_INSCRIPCION,
                    index=TIPOS_INSCRIPCION.index(tipo_de_piloto(piloto_actual)),
                    key=f"mod_tipo_{seleccion}_{piloto_actual['nombre']}",
                )

                nuevo_titular = ""
                if nuevo_tipo == TIPOS_INSCRIPCION[2]:
                    otros_titulares = [
                        p for i, p in enumerate(st.session_state.pilotos)
                        if not p.get("es_segunda") and i != seleccion
                    ]
                    if not otros_titulares:
                        st.warning("No hay otros pilotos titulares a quienes vincular esta inscripción.")
                    else:
                        nombres_tit = [p["nombre"] for p in otros_titulares]
                        idx_t = nombres_tit.index(piloto_actual.get("titular")) if piloto_actual.get("titular") in nombres_tit else 0
                        nuevo_titular = st.selectbox(
                            "Piloto al que pertenece:", nombres_tit, index=idx_t,
                            key=f"mod_titular_{seleccion}_{piloto_actual['nombre']}",
                        )
                    st.info("Esta inscripción NO cuenta como otro piloto para el seguro.")
                elif nuevo_tipo == TIPOS_INSCRIPCION[1]:
                    st.info("La doble categoría NO cuenta como otro piloto para el seguro.")

                precio_seguro_actual = get_precio_seguro()
                tarifas_mod = get_tarifas()
                insc_actual = monto_inscripcion_piloto(piloto_actual)
                if nueva_sit == "Pagó Tarifa" and insc_actual > 0 and insc_actual not in tarifas_mod:
                    tarifas_mod = sorted(tarifas_mod + [insc_actual])

                with st.form("form_modificar"):
                    col_m1, col_m2, col_m3 = st.columns([2, 1, 1])
                    nuevo_nombre = col_m1.text_input(
                        "Nuevo nombre:", value=piloto_actual['nombre'], key=f"mod_nom_{seleccion}"
                    )
                    nueva_placa = col_m2.text_input(
                        "Nueva placa:", value=piloto_actual.get('placa', ''), key=f"mod_placa_{seleccion}"
                    )

                    cat_actual = piloto_actual.get('categoria', 'Sénior A')
                    idx_cat = CATEGORIAS.index(cat_actual) if cat_actual in CATEGORIAS else 0
                    nueva_cat = col_m3.selectbox(
                        "Nueva categoría:", CATEGORIAS, index=idx_cat, key=f"mod_cat_{seleccion}"
                    )

                    col_md1, col_md2, col_md3 = st.columns([1.1, 1.1, 1.2])
                    nuevo_documento = col_md1.text_input(
                        "Documento / DNI (opcional):",
                        value=piloto_actual.get("documento", ""),
                        key=f"mod_doc_{seleccion}",
                    )
                    nueva_fecha_nac = col_md2.date_input(
                        "Fecha de nacimiento (opcional):",
                        value=parsear_fecha_nacimiento(piloto_actual.get("fecha_nacimiento", "")),
                        min_value=datetime.date(1930, 1, 1),
                        max_value=datetime.date.today(),
                        format="DD/MM/YYYY",
                        key=f"mod_fnac_{seleccion}",
                    )
                    nuevo_telefono = col_md3.text_input(
                        "Teléfono (opcional):", value=piloto_actual.get("telefono", ""), key=f"mod_tel_{seleccion}"
                    )

                    nueva_descripcion = st.text_input(
                        "Descripción / Observación (opcional):",
                        value=piloto_actual.get("descripcion", ""),
                        key=f"mod_desc_{seleccion}",
                    )

                    col_mc1, col_mc2, col_mc3, col_mc4 = st.columns(4)
                    nuevo_num_entregado = col_mc1.checkbox(
                        "🔢 Número entregado",
                        value=bool(piloto_actual.get("numero_entregado", False)),
                        key=f"mod_num_ent_{seleccion}",
                    )
                    nuevo_deslinde = col_mc2.checkbox(
                        "✍️ Deslinde firmado",
                        value=bool(piloto_actual.get("deslinde_firmado", False)),
                        key=f"mod_desl_{seleccion}",
                    )
                    nuevo_excluir_seguro = col_mc3.checkbox(
                        "🛡️ Seguro bonificado (no rinde)",
                        value=bool(piloto_actual.get("excluir_seguro", False)),
                        help="Si se tilda, el seguro de este piloto no se contabiliza en el total a rendir.",
                        key=f"mod_excl_seg_{seleccion}",
                    )
                    actualizar_base_mod = col_mc4.checkbox(
                        "🗂️ Actualizar Base de Pilotos",
                        value=True,
                        key=f"mod_upd_base_{seleccion}",
                    )

                    tarifa_elegida_mod = tarifas_mod[0]
                    monto_custom = 0.0

                    if nueva_sit == "Pagó Tarifa":
                        idx_tar = tarifas_mod.index(insc_actual) if insc_actual in tarifas_mod else 0
                        tarifa_elegida_mod = st.selectbox(
                            "Seleccionar Precio de Tarifa:",
                            tarifas_mod,
                            index=idx_tar,
                            format_func=lambda x: f"${x:,.0f}",
                        )
                    elif nueva_sit == "Solo Seguro":
                        st.info(f"Monto retenido por seguro: **${precio_seguro_actual:,.0f}**")
                    elif nueva_sit == "Monto Personalizado" and not dividir_pago_mod:
                        monto_custom = st.number_input(
                            "Monto personalizado ($):", min_value=0.0, value=float(insc_actual), step=1000.0
                        )

                    monto1 = 0.0
                    medio1 = "Ninguno"
                    dest1 = "Ninguno"
                    monto2 = 0.0
                    medio2 = "Ninguno"
                    dest2 = "Ninguno"

                    m1_act = piloto_actual.get("medio")
                    d1_act = piloto_actual.get("destinatario")
                    m2_act = piloto_actual.get("medio2")
                    d2_act = piloto_actual.get("destinatario2")

                    if nueva_sit in ["Pagó Tarifa", "Solo Seguro", "Monto Personalizado"]:
                        if not dividir_pago_mod:
                            col_p1, col_p2 = st.columns(2)
                            medio1 = col_p1.selectbox(
                                "Medio de pago:", MEDIOS_BASE,
                                index=MEDIOS_BASE.index(m1_act) if m1_act in MEDIOS_BASE else 0,
                            )
                            dest1 = col_p2.selectbox(
                                "Destinatario:", DESTINATARIOS_BASE,
                                index=DESTINATARIOS_BASE.index(d1_act) if d1_act in DESTINATARIOS_BASE else 0,
                            )
                        else:
                            st.markdown("**Pago 1**")
                            p1_c1, p1_c2, p1_c3 = st.columns(3)
                            monto1 = p1_c1.number_input(
                                "Monto Pago 1 ($):", min_value=0.0, value=float(piloto_actual.get("monto", 0.0) or 0.0), step=1000.0
                            )
                            medio1 = p1_c2.selectbox(
                                "Medio Pago 1:", MEDIOS_BASE,
                                index=MEDIOS_BASE.index(m1_act) if m1_act in MEDIOS_BASE else 0,
                            )
                            dest1 = p1_c3.selectbox(
                                "Destinatario Pago 1:", DESTINATARIOS_BASE,
                                index=DESTINATARIOS_BASE.index(d1_act) if d1_act in DESTINATARIOS_BASE else 0,
                            )

                            st.markdown("**Pago 2**")
                            p2_c1, p2_c2, p2_c3 = st.columns(3)
                            monto2 = p2_c1.number_input(
                                "Monto Pago 2 ($):", min_value=0.0, value=float(piloto_actual.get("monto2", 0.0) or 0.0), step=1000.0
                            )
                            medio2 = p2_c2.selectbox(
                                "Medio Pago 2:", MEDIOS_BASE,
                                index=MEDIOS_BASE.index(m2_act) if m2_act in MEDIOS_BASE else 1,
                            )
                            dest2 = p2_c3.selectbox(
                                "Destinatario Pago 2:", DESTINATARIOS_BASE,
                                index=DESTINATARIOS_BASE.index(d2_act) if d2_act in DESTINATARIOS_BASE else 0,
                            )

                    extra_mod = datos_extra_vacios()
                    if nuevo_tipo == TIPOS_INSCRIPCION[1]:
                        st.markdown("---")
                        extra_mod.update(campos_doble_categoria(piloto_actual, key_prefix=f"mod_{seleccion}"))

                    guardar = st.form_submit_button("Guardar Cambios")

                    if guardar:
                        error_msg = None
                        if len(nuevo_nombre.strip()) < 3:
                            error_msg = "El nombre debe tener al menos 3 caracteres."
                        elif nuevo_tipo == TIPOS_INSCRIPCION[1] and extra_mod["categoria2"] == nueva_cat:
                            error_msg = "La segunda categoría debe ser distinta a la primera."
                        elif nuevo_tipo == TIPOS_INSCRIPCION[2] and not nuevo_titular:
                            error_msg = "Elegí el piloto al que pertenece esta segunda inscripción."

                        if error_msg is None and nueva_sit in ["Pagó Tarifa", "Solo Seguro", "Monto Personalizado"]:
                            if not dividir_pago_mod:
                                monto_final, medio_pago, dest, sit_texto = resolver_situacion(
                                    nueva_sit, monto_custom, medio1, dest1, tarifa_elegida_mod
                                )
                                monto2_final, medio2_pago, dest2_final = 0.0, "Ninguno", "Ninguno"
                            else:
                                if nueva_sit == "Pagó Tarifa":
                                    objetivo = float(tarifa_elegida_mod)
                                    sit_texto = "Pagado"
                                elif nueva_sit == "Solo Seguro":
                                    objetivo = float(precio_seguro_actual)
                                    sit_texto = "Solo Seguro"
                                else:
                                    objetivo = float(monto1 + monto2)
                                    sit_texto = "Personalizado"

                                if nueva_sit in ["Pagó Tarifa", "Solo Seguro"] and abs((monto1 + monto2) - objetivo) > 0.01:
                                    error_msg = (
                                        f"La suma de Pago 1 (${monto1:,.0f}) y Pago 2 (${monto2:,.0f}) "
                                        f"es ${monto1 + monto2:,.0f}, pero debe ser igual a ${objetivo:,.0f}."
                                    )
                                elif nueva_sit == "Monto Personalizado" and (monto1 + monto2) <= 0:
                                    error_msg = "Ingresá al menos un monto mayor a $0 entre Pago 1 y Pago 2."
                                else:
                                    monto_final = float(monto1)
                                    medio_pago = medio1 if monto1 > 0 else "Ninguno"
                                    dest = dest1 if monto1 > 0 else "Ninguno"
                                    monto2_final = float(monto2)
                                    medio2_pago = medio2 if monto2 > 0 else "Ninguno"
                                    dest2_final = dest2 if monto2 > 0 else "Ninguno"
                        elif error_msg is None:
                            monto_final, medio_pago, dest, sit_texto = resolver_situacion(nueva_sit)
                            monto2_final, medio2_pago, dest2_final = 0.0, "Ninguno", "Ninguno"

                        if error_msg:
                            st.error(error_msg)
                        else:
                            log = f"MODIFICACIÓN PILOTO: {piloto_actual['nombre']} -> {nuevo_nombre.strip()}"
                            st.session_state.historial.append(log)

                            if nuevo_tipo == TIPOS_INSCRIPCION[2]:
                                extra_mod["es_segunda"] = True
                                extra_mod["titular"] = nuevo_titular

                            fnac_mod_iso = nueva_fecha_nac.isoformat() if nueva_fecha_nac else ""
                            edad_mod = calcular_edad(fnac_mod_iso)

                            piloto_nuevo = dict(piloto_actual)
                            piloto_nuevo.update({
                                "nombre": nuevo_nombre.strip(),
                                "documento": nuevo_documento.strip(),
                                "fecha_nacimiento": fnac_mod_iso,
                                "edad": edad_mod if edad_mod is not None else "",
                                "placa": nueva_placa.strip() if nueva_placa.strip() else "-",
                                "telefono": nuevo_telefono.strip(),
                                "categoria": nueva_cat,
                                "monto": monto_final,
                                "medio": medio_pago,
                                "destinatario": dest,
                                "monto2": monto2_final,
                                "medio2": medio2_pago,
                                "destinatario2": dest2_final,
                                "situacion": sit_texto,
                                "numero_entregado": bool(nuevo_num_entregado),
                                "deslinde_firmado": bool(nuevo_deslinde),
                                "excluir_seguro": bool(nuevo_excluir_seguro),
                                "descripcion": nueva_descripcion.strip(),
                                **extra_mod,
                            })
                            st.session_state.pilotos[seleccion] = piloto_nuevo
                            if nuevo_nombre.strip() != piloto_actual["nombre"]:
                                for otro in st.session_state.pilotos:
                                    if otro.get("es_segunda") and otro.get("titular") == piloto_actual["nombre"]:
                                        otro["titular"] = nuevo_nombre.strip()

                            if actualizar_base_mod:
                                upsert_piloto_en_base({
                                    "documento": nuevo_documento.strip(),
                                    "nombre": nuevo_nombre.strip(),
                                    "fecha_nacimiento": fnac_mod_iso,
                                    "telefono": nuevo_telefono.strip(),
                                    "placa_habitual": nueva_placa.strip() if nueva_placa.strip() else "-",
                                    "categoria_habitual": nueva_cat,
                                })

                            guardar_autoguardado()
                            st.success("Piloto actualizado con éxito.")
                            st.rerun()

        with tab_ctrl:
            nums_ent_ctrl = sum(1 for p in st.session_state.pilotos if p.get("numero_entregado"))
            desl_fir_ctrl = sum(1 for p in st.session_state.pilotos if p.get("deslinde_firmado"))
            excl_ctrl = sum(1 for p in st.session_state.pilotos if not p.get("es_segunda") and p.get("excluir_seguro"))
            st.markdown(
                f"**Total de inscripciones: {len(st.session_state.pilotos)}** · "
                f"Números entregados: **{nums_ent_ctrl}/{len(st.session_state.pilotos)}** · "
                f"Deslindes firmados: **{desl_fir_ctrl}/{len(st.session_state.pilotos)}** · "
                f"Seguros bonificados (ind.): **{excl_ctrl}**"
            )
            st.caption("Tildá directamente los números entregados, deslindes firmados, seguros bonificados o editá observaciones y guardá todo junto.")
            filas_ctrl = [
                {
                    "#": i + 1,
                    "Nombre": nombre_visible(p),
                    "Placa": p.get("placa", "-"),
                    "Categoría": categorias_texto(p),
                    "N° Entregado": bool(p.get("numero_entregado", False)),
                    "Deslinde Firmado": bool(p.get("deslinde_firmado", False)),
                    "Seguro bonificado (no rinde)": bool(p.get("excluir_seguro", False)),
                    "Descripción": p.get("descripcion", ""),
                }
                for i, p in enumerate(st.session_state.pilotos)
            ]
            editado = st.data_editor(
                filas_ctrl,
                disabled=["#", "Nombre", "Placa", "Categoría"],
                hide_index=True,
                use_container_width=True,
                key="editor_control_pilotos",
            )
            if st.button("💾 Guardar cambios de control", type="primary", key="btn_guardar_ctrl"):
                cambios = 0
                for idx_c, fila in enumerate(editado):
                    p_obj = st.session_state.pilotos[idx_c]
                    n_ent = bool(fila.get("N° Entregado", False))
                    d_fir = bool(fila.get("Deslinde Firmado", False))
                    excl_n = bool(fila.get("Seguro bonificado (no rinde)", False))
                    desc_n = str(fila.get("Descripción", "") or "").strip()
                    if (
                        bool(p_obj.get("numero_entregado", False)) != n_ent
                        or bool(p_obj.get("deslinde_firmado", False)) != d_fir
                        or bool(p_obj.get("excluir_seguro", False)) != excl_n
                        or str(p_obj.get("descripcion", "") or "").strip() != desc_n
                    ):
                        cambios += 1
                    p_obj["numero_entregado"] = n_ent
                    p_obj["deslinde_firmado"] = d_fir
                    p_obj["excluir_seguro"] = excl_n
                    p_obj["descripcion"] = desc_n

                if cambios > 0:
                    st.session_state.historial.append(
                        f"CONTROL RÁPIDO: se actualizaron {cambios} piloto(s) (número / deslinde / seguro bonificado / descripción)."
                    )
                    guardar_autoguardado()
                    st.success(f"¡Control guardado ({cambios} piloto(s) actualizado(s))!")
                    st.rerun()
                else:
                    st.info("No hubo cambios para guardar.")


# ------------------------------------------
# 4. BALANCE DE CAJA Y SEGURO
# ------------------------------------------
elif menu == "4. Balance de Caja y Seguro":
    st.header("📊 Estadísticas y Cierre de Caja")

    # Para el seguro y los conteos solo cuentan los titulares:
    # la doble categoría y las segundas inscripciones no son otro piloto.
    titulares = [p for p in st.session_state.pilotos if not p.get("es_segunda")]
    segundas = [p for p in st.session_state.pilotos if p.get("es_segunda")]
    dobles = [p for p in titulares if p.get("categoria2")]
    total_pilotos = len(titulares)

    pilotos_excluidos = [p for p in titulares if p.get("excluir_seguro")]
    cant_excluidos = len(pilotos_excluidos)
    seguros_bonificados_global = get_seguros_bonificados()
    total_descontados_seg = cant_excluidos + seguros_bonificados_global
    seguros_a_rendir = max(0, total_pilotos - total_descontados_seg)

    precio_seg = get_precio_seguro()
    retencion_seguro = seguros_a_rendir * precio_seg
    res_seg = resumen_pago_seguro(retencion_seguro, st.session_state.pagos_seguro)

    if not st.session_state.pilotos:
        st.info("No hay pilotos registrados.")
    else:
        situaciones = [p["situacion"] for p in titulares]
        pagados = situaciones.count("Pagado")
        solo_seg = situaciones.count("Solo Seguro")
        personal = situaciones.count("Personalizado")
        indistinto = situaciones.count("Indistinto/Nulo")
        adeuda = situaciones.count("Adeuda")
        gratis = situaciones.count("Gratis")

        nums_entregados = sum(1 for p in st.session_state.pilotos if p.get("numero_entregado"))
        deslindes_firmados = sum(1 for p in st.session_state.pilotos if p.get("deslinde_firmado"))

        recaudacion_bruta = sum(monto_total_piloto(p) for p in st.session_state.pilotos)
        total_extra = sum(monto_extra_piloto(p) for p in st.session_state.pilotos)
        neto_antes_gastos = recaudacion_bruta - retencion_seguro
        gastos_servicios = sum(
            g["monto"] for g in st.session_state.gastos if g.get("categoria") == "Pago de servicios"
        )
        gastos_otros = sum(
            g["monto"] for g in st.session_state.gastos if g.get("categoria", "Otros") != "Pago de servicios"
        )
        total_gastos = gastos_servicios + gastos_otros
        gastos_efectivo = sum(g["monto"] for g in st.session_state.gastos if _medio_gasto(g) == "Efectivo")
        gastos_transf = sum(g["monto"] for g in st.session_state.gastos if _medio_gasto(g) == "Transferencia")
        neto_final = neto_antes_gastos - total_gastos

        porcentaje_seguro = (retencion_seguro / recaudacion_bruta * 100) if recaudacion_bruta > 0 else 0.0

        st.subheader("Resumen de Pilotos")
        c1, c2, c3, c4, c5, c6, c7 = st.columns(7)
        c1.metric("Tarifa Fija", pagados)
        c2.metric("Solo Seguro", solo_seg)
        c3.metric("Personalizado", personal)
        c4.metric("Indistinto/Nulo", indistinto)
        c5.metric("Adeudan", adeuda)
        c6.metric("Gratis", gratis)
        c7.metric("TOTAL PILOTOS", total_pilotos)
        st.caption(
            f"El seguro (${precio_seg:,.0f}/u) se calcula sobre {seguros_a_rendir} piloto(s) a rendir "
            f"({total_pilotos} titulares − {cant_excluidos} bonif. indiv. − {seguros_bonificados_global} bonif. globales). "
            f"Doble categoría en la misma inscripción: {len(dobles)} · "
            f"Segundas inscripciones (otra placa): {len(segundas)} · "
            f"Cobrado por categorías extra: ${total_extra:,.0f} · "
            f"Números entregados: {nums_entregados}/{len(st.session_state.pilotos)} · "
            f"Deslindes firmados: {deslindes_firmados}/{len(st.session_state.pilotos)}"
        )

        st.markdown("---")
        st.subheader("Balance Financiero")

        col_m1, col_m2, col_m3 = st.columns(3)
        col_m1.metric("Recaudación Bruta", f"${recaudacion_bruta:,.2f}")
        col_m2.metric(f"Retención Seguro (${precio_seg:,.0f}/u × {seguros_a_rendir})", f"${retencion_seguro:,.2f}")
        col_m3.metric("Neto Antes de Gastos", f"${neto_antes_gastos:,.2f}")

        col_m4, col_m5, col_m6 = st.columns(3)
        col_m4.metric("Total Gastos Extra (sin seguro)", f"${total_gastos:,.2f}")
        col_m5.metric("FONDO NETO ORGANIZACIÓN", f"${neto_final:,.2f}")
        col_m6.metric("Impacto del Seguro", f"{porcentaje_seguro:.2f}%")
        st.caption(
            f"Detalle de gastos extra (NO incluye el seguro): Pago de servicios: ${gastos_servicios:,.2f} · Otros: ${gastos_otros:,.2f} · "
            f"En efectivo: ${gastos_efectivo:,.2f} · En transferencia: ${gastos_transf:,.2f}"
        )

    # --- SECCIÓN DE CONTROL DE PAGO DEL SEGURO ---
    st.markdown("---")
    st.subheader("🛡️ Control de Pago del Seguro")

    if "flash_seguro" in st.session_state:
        st.success(st.session_state.pop("flash_seguro"))

    cs1, cs2, cs3 = st.columns(3)
    cs1.metric(
        f"Total Seguro ({seguros_a_rendir} x ${precio_seg:,.0f})",
        f"${res_seg['total_a_pagar']:,.2f}",
    )
    cs2.metric("Ya Pagado del Seguro", f"${res_seg['total_pagado']:,.2f}")
    if res_seg["excedente"] > 0:
        cs3.metric(
            "Falta por Pagar",
            "$0.00",
            delta=f"Excedente: +${res_seg['excedente']:,.2f}",
            delta_color="normal",
        )
    else:
        cs3.metric("Falta por Pagar", f"${res_seg['falta_pagar']:,.2f}")

    if total_descontados_seg > 0:
        detalle_bonif = (
            f"Cálculo seguros: {total_pilotos} titular(es) − {cant_excluidos} bonificado(s) individual(es) "
            f"− {seguros_bonificados_global} bonificado(s) global(es) = **{seguros_a_rendir} a rendir**."
        )
        if pilotos_excluidos:
            detalle_bonif += " Excluidos: " + ", ".join(p["nombre"] for p in pilotos_excluidos) + "."
        st.caption(detalle_bonif)

    if res_seg["total_a_pagar"] > 0:
        progreso_seg = min(1.0, res_seg["total_pagado"] / res_seg["total_a_pagar"])
        st.progress(progreso_seg, text=f"Progreso de pago del seguro: {progreso_seg * 100:.1f}%")
        if res_seg["falta_pagar"] <= 0.01:
            if res_seg["excedente"] > 0.01:
                st.info(f"El seguro está cubierto y se abonó un excedente de **${res_seg['excedente']:,.2f}**.")
            else:
                st.success("✅ Seguro totalmente saldado.")
        elif res_seg["total_pagado"] > 0:
            st.warning(f"Pago parcial registrado. Falta pagar **${res_seg['falta_pagar']:,.2f}** del seguro.")
        else:
            st.warning(f"Todavía no se registraron pagos del seguro. Falta pagar **${res_seg['falta_pagar']:,.2f}**.")
    elif res_seg["total_pagado"] > 0:
        st.info(f"No hay deuda de seguro calculada, pero figuran **${res_seg['total_pagado']:,.2f}** pagados.")

    if res_seg["por_medio"]:
        partes_m = " · ".join(f"**{m}:** ${v:,.2f}" for m, v in res_seg["por_medio"].items())
        st.caption(f"Pagado por forma de pago: {partes_m}")

    tab_seg_add, tab_seg_ver = st.tabs([
        "➕ Registrar Pago del Seguro",
        f"📋 Ver, Editar / Eliminar Pagos ({len(st.session_state.pagos_seguro)})",
    ])

    with tab_seg_add:
        with st.form("form_pago_seguro", clear_on_submit=True):
            ps_c1, ps_c2, ps_c3, ps_c4 = st.columns([1.2, 1.2, 1.2, 1.3])
            monto_sugerido = float(res_seg["falta_pagar"]) if res_seg["falta_pagar"] > 0 else 0.0
            ps_monto = ps_c1.number_input(
                "Cantidad pagada ($):",
                min_value=0.0,
                value=monto_sugerido,
                step=10000.0,
                key="ps_monto_new",
            )
            ps_medio = ps_c2.selectbox(
                "Forma de pago:",
                MEDIOS_PAGO_SEGURO,
                key="ps_medio_new",
            )
            ps_origen = ps_c3.selectbox(
                "Pagado por / salió de:",
                ORIGENES_PAGO_SEGURO,
                key="ps_origen_new",
            )
            ps_fecha = ps_c4.date_input(
                "Fecha del pago:",
                value=datetime.date.today(),
                format="DD/MM/YYYY",
                key="ps_fecha_new",
            )
            ps_nota = st.text_input(
                "Nota / N° comprobante (opcional):",
                placeholder="Ej: Transferencia a la aseguradora, comprobante #1234, seña inicial...",
                key="ps_nota_new",
            )
            btn_ps = st.form_submit_button("💾 Registrar pago del seguro", type="primary")

            if btn_ps:
                if ps_monto <= 0:
                    st.error("Ingresá un monto mayor a $0.")
                else:
                    nuevo_ps = {
                        "fecha": ps_fecha.isoformat(),
                        "monto": float(ps_monto),
                        "medio": ps_medio,
                        "origen": ps_origen,
                        "nota": ps_nota.strip(),
                    }
                    st.session_state.pagos_seguro.append(nuevo_ps)
                    saldo_rest = max(0.0, res_seg["total_a_pagar"] - (res_seg["total_pagado"] + float(ps_monto)))
                    st.session_state.historial.append(
                        f"PAGO SEGURO: ${ps_monto:,.2f} | Forma: {ps_medio} | Origen: {ps_origen} | "
                        f"Fecha: {formatear_fecha_visible(nuevo_ps['fecha'])} | Resta: ${saldo_rest:,.2f}"
                        + (f" | Nota: {ps_nota.strip()}" if ps_nota.strip() else "")
                    )
                    guardar_autoguardado()
                    st.session_state["flash_seguro"] = (
                        f"Pago de seguro registrado: ${ps_monto:,.2f} ({ps_medio} — {ps_origen}). "
                        f"Falta por pagar: ${saldo_rest:,.2f}."
                    )
                    st.rerun()

    with tab_seg_ver:
        if not st.session_state.pagos_seguro:
            st.info("Todavía no se registraron pagos del seguro.")
        else:
            tabla_ps = [
                {
                    "#": i,
                    "Fecha": formatear_fecha_visible(ps.get("fecha", "")),
                    "Cantidad ($)": f"${float(ps.get('monto', 0.0) or 0.0):,.2f}",
                    "Forma de pago": ps.get("medio", "-"),
                    "Pagado por / Origen": ps.get("origen", "-"),
                    "Nota / Comprobante": ps.get("nota") or "-",
                }
                for i, ps in enumerate(st.session_state.pagos_seguro, 1)
            ]
            st.dataframe(tabla_ps, hide_index=True, use_container_width=True)

            opciones_ps = [
                f"{i+1}. {formatear_fecha_visible(ps.get('fecha',''))} — ${float(ps.get('monto',0)):,.2f} ({ps.get('medio','-')} · {ps.get('origen','-')})"
                for i, ps in enumerate(st.session_state.pagos_seguro)
            ]
            sel_ps = st.selectbox(
                "Seleccione un pago para editar o eliminar:",
                range(len(opciones_ps)),
                format_func=lambda x: opciones_ps[x],
                key="sel_editar_ps",
            )
            ps_act = st.session_state.pagos_seguro[sel_ps]
            accion_ps = st.radio(
                "Acción sobre este pago:",
                ["Modificar", "Eliminar"],
                horizontal=True,
                key=f"accion_ps_{sel_ps}",
            )

            if accion_ps == "Eliminar":
                if st.button("🔴 Confirmar Eliminar Pago del Seguro", type="primary", key=f"del_ps_{sel_ps}"):
                    borrado_ps = st.session_state.pagos_seguro.pop(sel_ps)
                    st.session_state.historial.append(
                        f"BAJA PAGO SEGURO: ${float(borrado_ps.get('monto', 0)):,.2f} ({borrado_ps.get('medio', '-')})"
                    )
                    guardar_autoguardado()
                    st.session_state["flash_seguro"] = "Pago del seguro eliminado."
                    st.rerun()
            else:
                with st.form(f"form_mod_ps_{sel_ps}"):
                    pm1, pm2, pm3, pm4 = st.columns([1.2, 1.2, 1.2, 1.3])
                    ed_ps_monto = pm1.number_input(
                        "Cantidad pagada ($):",
                        min_value=0.01,
                        value=max(0.01, float(ps_act.get("monto", 0.0) or 0.0)),
                        step=10000.0,
                        key=f"mod_ps_monto_{sel_ps}",
                    )
                    idx_med_ps = MEDIOS_PAGO_SEGURO.index(ps_act.get("medio")) if ps_act.get("medio") in MEDIOS_PAGO_SEGURO else 0
                    ed_ps_medio = pm2.selectbox(
                        "Forma de pago:",
                        MEDIOS_PAGO_SEGURO,
                        index=idx_med_ps,
                        key=f"mod_ps_medio_{sel_ps}",
                    )
                    idx_ori_ps = ORIGENES_PAGO_SEGURO.index(ps_act.get("origen")) if ps_act.get("origen") in ORIGENES_PAGO_SEGURO else len(ORIGENES_PAGO_SEGURO) - 1
                    ed_ps_origen = pm3.selectbox(
                        "Pagado por / salió de:",
                        ORIGENES_PAGO_SEGURO,
                        index=idx_ori_ps,
                        key=f"mod_ps_origen_{sel_ps}",
                    )
                    ed_ps_fecha = pm4.date_input(
                        "Fecha del pago:",
                        value=parsear_fecha_nacimiento(ps_act.get("fecha", "")) or datetime.date.today(),
                        format="DD/MM/YYYY",
                        key=f"mod_ps_fecha_{sel_ps}",
                    )
                    ed_ps_nota = st.text_input(
                        "Nota / N° comprobante (opcional):",
                        value=ps_act.get("nota", ""),
                        key=f"mod_ps_nota_{sel_ps}",
                    )
                    btn_save_ps = st.form_submit_button("Guardar Cambios del Pago")

                    if btn_save_ps:
                        st.session_state.pagos_seguro[sel_ps] = {
                            "fecha": ed_ps_fecha.isoformat(),
                            "monto": float(ed_ps_monto),
                            "medio": ed_ps_medio,
                            "origen": ed_ps_origen,
                            "nota": ed_ps_nota.strip(),
                        }
                        st.session_state.historial.append(
                            f"MODIFICACIÓN PAGO SEGURO: ${float(ps_act.get('monto', 0)):,.2f} -> ${float(ed_ps_monto):,.2f} ({ed_ps_medio} · {ed_ps_origen})"
                        )
                        guardar_autoguardado()
                        st.session_state["flash_seguro"] = "Pago del seguro actualizado."
                        st.rerun()

    # --- VISTA UNIFICADA DE CAJA POR MEDIO DE PAGO ---
    if st.session_state.pilotos or st.session_state.gastos or st.session_state.pagos_seguro:
        st.markdown("---")
        st.subheader("📋 Vista Unificada de Caja por Medio de Pago (Todo a la Vista)")
        st.caption(
            "Los gastos extra se mantienen separados del seguro. Acá ves todo junto —ingresos, gastos extra, "
            "seguro ya pagado, salidas reales y saldo— para no tener que sumar datos de distintos lados."
        )
        res_fin_m4 = calcular_resumen_financiero(
            st.session_state.pilotos,
            st.session_state.gastos,
            st.session_state.pagos_seguro,
            precio_seg,
            seguros_bonificados_global,
        )
        enc_u4, filas_u4 = _armar_tabla_caja_completa(res_fin_m4, incluir_ingresos=True)
        st.dataframe(
            [{h: _fmt_celda(v) for h, v in zip(enc_u4, fila)} for fila in filas_u4],
            hide_index=True,
            use_container_width=True,
        )

    # --- DESGLOSE POR DESTINATARIO ---
    if st.session_state.pilotos:
        st.markdown("---")
        st.subheader("Desglose por Destinatario y Medio de Pago")

        pagos_todos = lista_pagos(st.session_state.pilotos)
        personas = list(DESTINATARIOS_BASE)
        for pg in pagos_todos:
            d = pg.get("destinatario", "Ninguno")
            if d not in ("Ninguno", "-", "") and d not in personas:
                personas.append(d)

        filas_resumen = []
        filas_saldo_mano = []
        tot_efectivo = 0.0
        tot_transf = 0.0

        cols_pers = st.columns(len(personas))
        hay_pagos_pers = False
        for idx_p, pers in enumerate(personas):
            ef = sum(pg["monto"] for pg in pagos_todos if pg["destinatario"] == pers and pg["medio"] == "Efectivo")
            tr = sum(pg["monto"] for pg in pagos_todos if pg["destinatario"] == pers and pg["medio"] == "Transferencia")
            tot_p = ef + tr
            tot_efectivo += ef
            tot_transf += tr
            cols_pers[idx_p].metric(
                f"{pers} (Total)",
                f"${tot_p:,.0f}",
                delta=f"Ef: ${ef:,.0f} | Tr: ${tr:,.0f}",
                delta_color="off",
            )
            filas_resumen.append({
                "#": idx_p + 1,
                "Destinatario": pers,
                "Efectivo ($)": f"${ef:,.2f}",
                "Transferencia ($)": f"${tr:,.2f}",
                "Total ($)": f"${tot_p:,.2f}",
            })

            seg_p_ef = sum(float(ps["monto"]) for ps in st.session_state.pagos_seguro if ps.get("origen") == pers and ps.get("medio") == "Efectivo")
            seg_p_tr = sum(float(ps["monto"]) for ps in st.session_state.pagos_seguro if ps.get("origen") == pers and ps.get("medio") == "Transferencia")
            seg_p_otr = sum(float(ps["monto"]) for ps in st.session_state.pagos_seguro if ps.get("origen") == pers and ps.get("medio") not in ("Efectivo", "Transferencia"))
            seg_p_tot = seg_p_ef + seg_p_tr + seg_p_otr
            if seg_p_tot > 0:
                hay_pagos_pers = True
            filas_saldo_mano.append({
                "Destinatario": pers,
                "Recaudado ($)": f"${tot_p:,.2f}",
                "Pagó Seguro ($)": f"${seg_p_tot:,.2f}",
                "Le queda Ef. ($)": f"${(ef - seg_p_ef):,.2f}",
                "Le queda Tr. ($)": f"${(tr - seg_p_tr):,.2f}",
                "Le queda Total ($)": f"${(tot_p - seg_p_tot):,.2f}",
            })

        st.markdown(
            f"**Total general recaudado ({len(personas)} destinatarios): ${(tot_efectivo + tot_transf):,.2f}** "
            f"(Efectivo: **${tot_efectivo:,.2f}** · Transferencia: **${tot_transf:,.2f}**)"
        )
        filas_resumen.append({
            "#": "-",
            "Destinatario": "TOTAL GENERAL",
            "Efectivo ($)": f"${tot_efectivo:,.2f}",
            "Transferencia ($)": f"${tot_transf:,.2f}",
            "Total ($)": f"${(tot_efectivo + tot_transf):,.2f}",
        })
        st.dataframe(filas_resumen, hide_index=True, use_container_width=True)

        if hay_pagos_pers:
            st.caption(
                "Saldo estimado en mano por destinatario (descontando solo los pagos de seguro asignados a esa persona; "
                "los gastos extra no se descuentan aquí porque no tienen destinatario asignado y se ven en la Vista Unificada de arriba):"
            )
            st.dataframe(filas_saldo_mano, hide_index=True, use_container_width=True)


# ------------------------------------------
# 5. CLASIFICACIÓN POR MONTOS
# ------------------------------------------
elif menu == "5. Clasificación por Montos":
    st.header("📋 Clasificación y Auditoría de Pilotos")

    if not st.session_state.pilotos:
        st.info("No hay pilotos registrados.")
    else:
        total_insc_cls = len(st.session_state.pilotos)
        total_monto_cls = sum(monto_total_piloto(p) for p in st.session_state.pilotos)
        st.markdown(
            f"**Total general de inscripciones: {total_insc_cls}** · "
            f"Recaudación total acumulada: **${total_monto_cls:,.2f}**"
        )

        precio_seg = get_precio_seguro()
        tarifas_grp = list(get_tarifas())
        for p in st.session_state.pilotos:
            if p.get("situacion") == "Pagado":
                m_insc = monto_inscripcion_piloto(p)
                if m_insc not in tarifas_grp:
                    tarifas_grp.append(m_insc)
        tarifas_grp.sort()

        grupos = [
            (f"Tarifa ${t:,.0f}", t, "Pagado") for t in tarifas_grp
        ] + [
            (f"Solo Seguro (${precio_seg:,.0f})", None, "Solo Seguro"),
            ("Monto Personalizado", None, "Personalizado"),
            ("Indistinto / Nulo ($0)", 0.0, "Indistinto/Nulo"),
            ("Deudores ($0)", None, "Adeuda"),
            ("Gratis ($0)", None, "Gratis"),
        ]

        for titulo, monto_grp, sit_grp in grupos:
            filtrados = [
                p for p in st.session_state.pilotos
                if p["situacion"] == sit_grp and (monto_grp is None or abs(monto_inscripcion_piloto(p) - monto_grp) < 0.01)
            ]
            with st.expander(f"Grupo: {titulo} — Total: {len(filtrados)}", expanded=False):
                if filtrados:
                    suma_grp = sum(monto_total_piloto(p) for p in filtrados)
                    st.markdown(
                        f"**Total en este grupo: {len(filtrados)} registro(s) — "
                        f"Suma: ${suma_grp:,.2f}**"
                    )
                    tabla_grp = [fila_tabla_piloto(idx, p) for idx, p in enumerate(filtrados, 1)]
                    st.dataframe(tabla_grp, hide_index=True, use_container_width=True)
                else:
                    st.write("Sin pilotos en este grupo.")


# ------------------------------------------
# 6. GASTOS EXTRA
# ------------------------------------------
elif menu == "6. Gastos Extra":
    st.header("💸 Gastos Extra de la Organización")

    tab1, tab2 = st.tabs(["Agregar Gasto", "Ver, Clasificar y Modificar Gastos"])

    with tab1:
        with st.form("form_gasto", clear_on_submit=True):
            col_g1, col_g2, col_g3 = st.columns([2, 1, 1])
            descripcion = col_g1.text_input("Descripción del gasto:")
            categoria_gasto = col_g2.selectbox("Categoría:", CATEGORIAS_GASTO)
            medio_gasto = col_g3.selectbox("Pagado en:", MEDIOS_GASTO)
            monto_gasto = st.number_input("Monto del gasto ($):", min_value=0.1, value=1000.0, step=500.0)
            btn_gasto = st.form_submit_button("Registrar Gasto")

            if btn_gasto:
                if len(descripcion.strip()) < 2:
                    st.error("La descripción debe tener al menos 2 caracteres.")
                else:
                    desc_limpia = descripcion.strip()
                    st.session_state.gastos.append({
                        "descripcion": desc_limpia,
                        "categoria": categoria_gasto,
                        "monto": float(monto_gasto),
                        "medio": medio_gasto,
                    })
                    st.session_state.historial.append(
                        f"GASTO AGREGADO: '{desc_limpia}' ({categoria_gasto}) | {medio_gasto} | ${monto_gasto:,.2f}"
                    )

                    guardar_autoguardado()
                    st.success("Gasto registrado con éxito.")

    with tab2:
        res_fin_g = calcular_resumen_financiero(
            st.session_state.pilotos,
            st.session_state.gastos,
            st.session_state.pagos_seguro,
            get_precio_seguro(),
            get_seguros_bonificados(),
        )
        if not st.session_state.gastos:
            st.info("No hay gastos extra registrados (el seguro se lleva aparte).")
        else:
            tot_servicios = res_fin_g["gastos_extra"]["servicios"]
            tot_otros = res_fin_g["gastos_extra"]["otros_cat"]
            tot_general = res_fin_g["gastos_extra"]["total"]

            cg1, cg2, cg3 = st.columns(3)
            cg1.metric("Pago de servicios", f"${tot_servicios:,.2f}")
            cg2.metric("Otros", f"${tot_otros:,.2f}")
            cg3.metric("TOTAL GASTOS EXTRA (sin seguro)", f"${tot_general:,.2f}")

            tot_g_ef = res_fin_g["gastos_extra"]["efectivo"]
            tot_g_tr = res_fin_g["gastos_extra"]["transferencia"]
            cm1, cm2 = st.columns(2)
            cm1.metric("Gastos extra en efectivo (sin seguro)", f"${tot_g_ef:,.2f}")
            cm2.metric("Gastos extra en transferencia (sin seguro)", f"${tot_g_tr:,.2f}")
            st.caption("Estos totales consideran únicamente los gastos extra. Los pagos del seguro se cargan aparte.")

        if st.session_state.gastos or st.session_state.pagos_seguro or st.session_state.pilotos:
            with st.expander("👁️ Vista completa de salidas y caja (Gastos Extra + Seguro aparte)", expanded=True):
                hay_ing_g = bool(st.session_state.pilotos)
                enc_g_uni, filas_g_uni = _armar_tabla_caja_completa(res_fin_g, incluir_ingresos=hay_ing_g)
                st.dataframe(
                    [{h: _fmt_celda(v) for h, v in zip(enc_g_uni, fila)} for fila in filas_g_uni],
                    hide_index=True,
                    use_container_width=True,
                )
                seg_g = res_fin_g["seguro"]
                estado_seg_g = (
                    f"Excedente: ${seg_g['excedente']:,.2f}"
                    if seg_g["excedente"] > 0
                    else f"Falta pagar: ${seg_g['falta_pagar']:,.2f}"
                )
                st.caption(
                    f"Seguro total ({res_fin_g['seguros_a_rendir']} × ${res_fin_g['precio_seguro']:,.0f}): "
                    f"${seg_g['total_a_pagar']:,.2f} · Ya pagado: ${seg_g['total_pagado']:,.2f} · {estado_seg_g}"
                )

        if st.session_state.gastos:
            st.markdown("---")
            filtro_cat = st.radio(
                "Filtrar listado:",
                ["Todos", "Pago de servicios", "Otros"],
                horizontal=True,
                key="filtro_cat_gastos",
            )

            filtro_medio = st.radio(
                "Filtrar por medio de pago:",
                ["Todos", "Efectivo", "Transferencia"],
                horizontal=True,
                key="filtro_medio_gastos",
            )

            gastos_filtrados = [
                (i, g) for i, g in enumerate(st.session_state.gastos)
                if (filtro_cat == "Todos" or g.get("categoria", "Otros") == filtro_cat)
                and (filtro_medio == "Todos" or _medio_gasto(g) == filtro_medio)
            ]

            suma_filtrada_g = sum(g["monto"] for _, g in gastos_filtrados)
            st.markdown(
                f"**Total listado gastos extra ({filtro_cat} · {filtro_medio}): {len(gastos_filtrados)} gasto(s) — "
                f"Suma: ${suma_filtrada_g:,.2f}**"
            )

            if gastos_filtrados:
                tabla_gastos = [
                    {
                        "#": num_fila,
                        "Descripción": g["descripcion"],
                        "Categoría": g.get("categoria", "Otros"),
                        "Medio": _medio_gasto(g),
                        "Monto ($)": f"${g['monto']:,.2f}",
                    }
                    for num_fila, (_, g) in enumerate(gastos_filtrados, 1)
                ]
                st.dataframe(tabla_gastos, hide_index=True, use_container_width=True)
            else:
                st.info(f"No hay gastos para '{filtro_cat} · {filtro_medio}'.")

            st.markdown("---")
            st.subheader("✏️ Editar o Eliminar Gasto")

            opciones_gastos = [
                f"{i+1}. {g['descripcion']} [{g.get('categoria', 'Otros')} · {g.get('medio', 'Efectivo')}] - ${g['monto']:,.2f}"
                for i, g in enumerate(st.session_state.gastos)
            ]
            sel_g = st.selectbox(
                f"Seleccione el gasto (Total: {len(opciones_gastos)}):",
                range(len(opciones_gastos)),
                format_func=lambda x: opciones_gastos[x],
                key="sel_editar_gasto",
            )
            gasto_actual = st.session_state.gastos[sel_g]

            accion_g = st.radio(
                "Acción sobre el gasto:",
                ["Modificar", "Eliminar"],
                horizontal=True,
                key=f"accion_gasto_{sel_g}",
            )

            if accion_g == "Eliminar":
                if st.button("🔴 Confirmar Eliminar Gasto", type="primary", key=f"del_gasto_{sel_g}"):
                    g_borrado = st.session_state.gastos.pop(sel_g)
                    st.session_state.historial.append(
                        f"BAJA GASTO: '{g_borrado['descripcion']}' ({g_borrado.get('categoria', 'Otros')} · {g_borrado.get('medio', 'Efectivo')}) | ${g_borrado['monto']:,.2f}"
                    )
                    guardar_autoguardado()
                    st.success("Gasto eliminado correctamente.")
                    st.rerun()
            else:
                with st.form(f"form_mod_gasto_{sel_g}"):
                    col_mg1, col_mg2, col_mg3 = st.columns([2, 1, 1])
                    nueva_desc_g = col_mg1.text_input(
                        "Nueva descripción:",
                        value=gasto_actual["descripcion"],
                        key=f"mod_g_desc_{sel_g}",
                    )
                    cat_g_act = gasto_actual.get("categoria", "Otros")
                    idx_cat_g = CATEGORIAS_GASTO.index(cat_g_act) if cat_g_act in CATEGORIAS_GASTO else 1
                    nueva_cat_g = col_mg2.selectbox(
                        "Nueva categoría:",
                        CATEGORIAS_GASTO,
                        index=idx_cat_g,
                        key=f"mod_g_cat_{sel_g}",
                    )
                    medio_g_act = gasto_actual.get("medio", "Efectivo")
                    idx_medio_g = MEDIOS_GASTO.index(medio_g_act) if medio_g_act in MEDIOS_GASTO else 0
                    nuevo_medio_g = col_mg3.selectbox(
                        "Nuevo medio de pago:",
                        MEDIOS_GASTO,
                        index=idx_medio_g,
                        key=f"mod_g_medio_{sel_g}",
                    )
                    nuevo_monto_g = st.number_input(
                        "Nuevo monto ($):",
                        min_value=0.1,
                        value=float(gasto_actual["monto"]),
                        step=500.0,
                        key=f"mod_g_monto_{sel_g}",
                    )
                    guardar_g = st.form_submit_button("Guardar Cambios del Gasto")

                    if guardar_g:
                        if len(nueva_desc_g.strip()) < 2:
                            st.error("La descripción debe tener al menos 2 caracteres.")
                        else:
                            desc_n = nueva_desc_g.strip()
                            st.session_state.gastos[sel_g] = {
                                "descripcion": desc_n,
                                "categoria": nueva_cat_g,
                                "monto": float(nuevo_monto_g),
                                "medio": nuevo_medio_g,
                            }
                            st.session_state.historial.append(
                                f"MODIFICACIÓN GASTO: '{gasto_actual['descripcion']}' -> '{desc_n}' ({nueva_cat_g} · {nuevo_medio_g}) | ${nuevo_monto_g:,.2f}"
                            )
                            guardar_autoguardado()
                            st.success("Gasto actualizado con éxito.")
                            st.rerun()


# ------------------------------------------
# 7. BASE DE DATOS DE PILOTOS
# ------------------------------------------
elif menu == "7. Base de Datos de Pilotos":
    st.header("🗂️ Base de Datos Permanente de Pilotos")
    st.caption("Guardá y recargá el padrón de pilotos con cálculo automático de edad y búsqueda rápida por documento y teléfono.")

    total_base = len(st.session_state.base_pilotos)
    con_doc = sum(1 for b in st.session_state.base_pilotos if str(b.get("documento", "")).strip())
    con_tel = sum(1 for b in st.session_state.base_pilotos if str(b.get("telefono", "")).strip())
    edades_validas = [
        calcular_edad(b.get("fecha_nacimiento", ""))
        for b in st.session_state.base_pilotos
    ]
    edades_validas = [e for e in edades_validas if e is not None]
    prom_edad = f"{(sum(edades_validas) / len(edades_validas)):.1f} años" if edades_validas else "-"

    cb1, cb2, cb3, cb4 = st.columns(4)
    cb1.metric("Total Pilotos en Base", total_base)
    cb2.metric("Con Documento", f"{con_doc}/{total_base}" if total_base else "0")
    cb3.metric("Con Teléfono", f"{con_tel}/{total_base}" if total_base else "0")
    cb4.metric("Edad Promedio", prom_edad)

    tab_bd1, tab_bd2, tab_bd3 = st.tabs([
        "🔍 Buscador (Documento / Teléfono / Nombre)",
        "➕ Cargar / Editar / Eliminar Piloto",
        "💾 Guardar y Recargar Archivo de Base",
    ])

    with tab_bd1:
        if not st.session_state.base_pilotos:
            st.info("La base de datos de pilotos está vacía. Cargá pilotos manualmente o importá un archivo en la pestaña 'Guardar y Recargar Archivo de Base'.")
        else:
            cs1, cs2, cs3, cs4 = st.columns([1.2, 1.2, 1.5, 1.1])
            busq_doc = cs1.text_input("Buscar por Documento (DNI):", placeholder="Ej: 38456123", key="bd_busq_doc")
            busq_tel = cs2.text_input("Buscar por Teléfono:", placeholder="Ej: 3834...", key="bd_busq_tel")
            busq_nom = cs3.text_input("Buscar por Nombre:", placeholder="Ej: Ramírez", key="bd_busq_nom")
            filtro_cat_bd = cs4.selectbox("Categoría habitual:", ["Todas"] + CATEGORIAS, key="bd_filtro_cat")

            q_doc_dig = _solo_digitos(busq_doc)
            q_doc_txt = _clave(busq_doc)
            q_tel_dig = _solo_digitos(busq_tel)
            q_tel_txt = _clave(busq_tel)
            q_nom_txt = _clave(busq_nom)

            filtrados_bd = []
            for b in st.session_state.base_pilotos:
                if q_doc_dig or q_doc_txt:
                    doc_b_dig = _solo_digitos(b.get("documento", ""))
                    doc_b_txt = _clave(b.get("documento", ""))
                    if not ((q_doc_dig and q_doc_dig in doc_b_dig) or (q_doc_txt and q_doc_txt in doc_b_txt)):
                        continue
                if q_tel_dig or q_tel_txt:
                    tel_b_dig = _solo_digitos(b.get("telefono", ""))
                    tel_b_txt = _clave(b.get("telefono", ""))
                    if not ((q_tel_dig and q_tel_dig in tel_b_dig) or (q_tel_txt and q_tel_txt in tel_b_txt)):
                        continue
                if q_nom_txt and q_nom_txt not in _clave(b.get("nombre", "")):
                    continue
                if filtro_cat_bd != "Todas" and b.get("categoria_habitual") != filtro_cat_bd:
                    continue
                filtrados_bd.append(b)

            st.markdown(f"**Total encontrado: {len(filtrados_bd)} de {total_base} piloto(s)**")
            if filtrados_bd:
                tabla_bd = [
                    {
                        "#": i,
                        "Documento": b.get("documento") or "-",
                        "Nombre y Apellido": b["nombre"],
                        "Fecha Nacimiento": formatear_fecha_visible(b.get("fecha_nacimiento", "")),
                        "Edad (Auto)": edad_texto(b.get("fecha_nacimiento", ""), b.get("edad")),
                        "Teléfono": b.get("telefono") or "-",
                        "Placa Habitual": b.get("placa_habitual") or "-",
                        "Categoría Habitual": b.get("categoria_habitual") or "-",
                        "Notas": b.get("notas") or "-",
                    }
                    for i, b in enumerate(filtrados_bd, 1)
                ]
                st.dataframe(tabla_bd, hide_index=True, use_container_width=True)
            else:
                st.warning("No se encontraron pilotos con esos criterios de búsqueda.")

    with tab_bd2:
        modo_bd = st.radio(
            "Acción:",
            ["Agregar nuevo piloto a la base", "Editar o eliminar piloto existente"],
            horizontal=True,
            key="bd_modo_edicion",
        )

        if modo_bd == "Agregar nuevo piloto a la base":
            with st.form("form_bd_nuevo", clear_on_submit=True):
                cn1, cn2, cn3 = st.columns([2, 1.2, 1.2])
                bd_nombre = cn1.text_input("Nombre y Apellido:")
                bd_doc = cn2.text_input("Documento / DNI:")
                bd_tel = cn3.text_input("Teléfono:")

                cn4, cn5, cn6 = st.columns([1.2, 1, 1.3])
                bd_fnac = cn4.date_input(
                    "Fecha de nacimiento:",
                    value=None,
                    min_value=datetime.date(1930, 1, 1),
                    max_value=datetime.date.today(),
                    format="DD/MM/YYYY",
                )
                bd_placa = cn5.text_input("Placa habitual (opcional):", value="")
                bd_cat = cn6.selectbox("Categoría habitual:", CATEGORIAS)

                bd_notas = st.text_input("Notas / Observaciones (opcional):", placeholder="Ej: Grupo sanguíneo, obra social, club...")
                btn_bd_add = st.form_submit_button("💾 Guardar piloto en la base", type="primary")

                if btn_bd_add:
                    if len(bd_nombre.strip()) < 3:
                        st.error("El nombre debe tener al menos 3 caracteres.")
                    else:
                        fnac_str = bd_fnac.isoformat() if bd_fnac else ""
                        upsert_piloto_en_base({
                            "documento": bd_doc.strip(),
                            "nombre": bd_nombre.strip(),
                            "fecha_nacimiento": fnac_str,
                            "telefono": bd_tel.strip(),
                            "placa_habitual": bd_placa.strip() if bd_placa.strip() else "-",
                            "categoria_habitual": bd_cat,
                            "notas": bd_notas.strip(),
                        })
                        edad_msg = edad_texto(fnac_str)
                        st.session_state.historial.append(
                            f"BASE PILOTOS: Guardado '{bd_nombre.strip()}' (DNI: {bd_doc.strip() or '-'}, Edad: {edad_msg})"
                        )
                        guardar_autoguardado()
                        st.success(f"Piloto '{bd_nombre.strip()}' guardado en la base (Edad: {edad_msg}).")
                        st.rerun()
        else:
            if not st.session_state.base_pilotos:
                st.info("Todavía no hay pilotos cargados en la base para editar.")
            else:
                opciones_bd_edit = [
                    f"{i+1}. {b['nombre']} | DNI: {b.get('documento') or '-'} | Tel: {b.get('telefono') or '-'} | Edad: {edad_texto(b.get('fecha_nacimiento',''), b.get('edad'))}"
                    for i, b in enumerate(st.session_state.base_pilotos)
                ]
                sel_bd = st.selectbox(
                    f"Seleccione el piloto (Total: {len(opciones_bd_edit)}):",
                    range(len(opciones_bd_edit)),
                    format_func=lambda x: opciones_bd_edit[x],
                    key="bd_sel_edit",
                )
                b_actual = st.session_state.base_pilotos[sel_bd]

                accion_bd_item = st.radio(
                    "Operación:",
                    ["Modificar datos", "Eliminar de la base"],
                    horizontal=True,
                    key=f"bd_op_item_{sel_bd}",
                )

                if accion_bd_item == "Eliminar de la base":
                    if st.button("🔴 Confirmar Eliminar de la Base", type="primary", key=f"bd_del_{sel_bd}"):
                        borrado_b = st.session_state.base_pilotos.pop(sel_bd)
                        st.session_state.historial.append(
                            f"BASE PILOTOS BAJA: '{borrado_b['nombre']}' (DNI: {borrado_b.get('documento') or '-'})"
                        )
                        guardar_autoguardado()
                        st.success("Piloto eliminado de la base.")
                        st.rerun()
                else:
                    with st.form(f"form_bd_edit_{sel_bd}"):
                        ce1, ce2, ce3 = st.columns([2, 1.2, 1.2])
                        ed_nombre = ce1.text_input("Nombre y Apellido:", value=b_actual["nombre"])
                        ed_doc = ce2.text_input("Documento / DNI:", value=b_actual.get("documento", ""))
                        ed_tel = ce3.text_input("Teléfono:", value=b_actual.get("telefono", ""))

                        ce4, ce5, ce6 = st.columns([1.2, 1, 1.3])
                        ed_fnac = ce4.date_input(
                            "Fecha de nacimiento:",
                            value=parsear_fecha_nacimiento(b_actual.get("fecha_nacimiento", "")),
                            min_value=datetime.date(1930, 1, 1),
                            max_value=datetime.date.today(),
                            format="DD/MM/YYYY",
                        )
                        ed_placa = ce5.text_input("Placa habitual:", value=b_actual.get("placa_habitual", "-"))
                        cat_b_act = b_actual.get("categoria_habitual", "Sénior A")
                        idx_cb = CATEGORIAS.index(cat_b_act) if cat_b_act in CATEGORIAS else 0
                        ed_cat = ce6.selectbox("Categoría habitual:", CATEGORIAS, index=idx_cb)

                        ed_notas = st.text_input("Notas / Observaciones:", value=b_actual.get("notas", ""))
                        btn_bd_save = st.form_submit_button("💾 Actualizar piloto en la base", type="primary")

                        if btn_bd_save:
                            if len(ed_nombre.strip()) < 3:
                                st.error("El nombre debe tener al menos 3 caracteres.")
                            else:
                                fnac_ed_str = ed_fnac.isoformat() if ed_fnac else ""
                                edad_ed = calcular_edad(fnac_ed_str)
                                st.session_state.base_pilotos[sel_bd] = {
                                    "documento": ed_doc.strip(),
                                    "nombre": ed_nombre.strip(),
                                    "fecha_nacimiento": fnac_ed_str,
                                    "edad": edad_ed if edad_ed is not None else "",
                                    "telefono": ed_tel.strip(),
                                    "placa_habitual": ed_placa.strip() if ed_placa.strip() else "-",
                                    "categoria_habitual": ed_cat,
                                    "notas": ed_notas.strip(),
                                }
                                st.session_state.historial.append(
                                    f"BASE PILOTOS MODIFICACIÓN: '{b_actual['nombre']}' -> '{ed_nombre.strip()}'"
                                )
                                guardar_autoguardado()
                                st.success("Datos del piloto actualizados en la base.")
                                st.rerun()

    with tab_bd3:
        st.subheader("📤 Guardar / Descargar Base de Pilotos")
        if not st.session_state.base_pilotos:
            st.info("No hay pilotos en la base para descargar todavía.")
        else:
            col_exp1, col_exp2, col_exp3 = st.columns(3)
            col_exp1.download_button(
                "💾 Descargar Base (.json)",
                data=exportar_base_pilotos_json(st.session_state.base_pilotos),
                file_name="base_datos_pilotos.json",
                mime="application/json",
            )
            col_exp2.download_button(
                "📊 Descargar Base Excel (.xlsx)",
                data=exportar_base_pilotos_excel(st.session_state.base_pilotos),
                file_name="base_datos_pilotos.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            col_exp3.download_button(
                "📄 Descargar Base CSV (.csv)",
                data=exportar_base_pilotos_csv(st.session_state.base_pilotos),
                file_name="base_datos_pilotos.csv",
                mime="text/csv",
            )

        if st.session_state.pilotos:
            st.markdown("---")
            if st.button("🔄 Incorporar a la base todos los pilotos inscritos en esta fecha", key="btn_sync_inscriptos_base"):
                cont_sync = 0
                for p in st.session_state.pilotos:
                    if upsert_piloto_en_base({
                        "documento": p.get("documento", ""),
                        "nombre": p.get("nombre", ""),
                        "fecha_nacimiento": p.get("fecha_nacimiento", ""),
                        "telefono": p.get("telefono", ""),
                        "placa_habitual": p.get("placa", "-"),
                        "categoria_habitual": p.get("categoria", "Otra"),
                    }):
                        cont_sync += 1
                st.session_state.historial.append(
                    f"BASE PILOTOS: Sincronizados {cont_sync} inscripto(s) de la fecha actual."
                )
                guardar_autoguardado()
                st.success(f"¡Se sincronizaron {cont_sync} piloto(s) con la base de datos!")
                st.rerun()

        st.markdown("---")
        st.subheader("📥 Recargar / Importar Base de Pilotos desde Archivo")
        archivo_base = st.file_uploader(
            "Seleccioná el archivo guardado de la Base de Pilotos:",
            type=["json", "xlsx", "xlsm", "csv", "docx"],
            key="uploader_base_pilotos",
        )
        if archivo_base is not None:
            try:
                lista_imp = leer_base_pilotos(archivo_base)
            except Exception as e:
                st.error(f"No se pudo leer el archivo: {e}")
            else:
                st.info(f"Archivo leído correctamente: **{len(lista_imp)} piloto(s)** encontrados.")
                modo_imp_bd = st.radio(
                    "¿Cómo querés cargar los datos?",
                    [
                        "Combinar con la base actual (actualiza existentes y agrega nuevos)",
                        "Reemplazar toda la base actual",
                    ],
                    key="modo_importar_bd",
                )
                if st.button("✅ Confirmar carga de Base de Pilotos", type="primary", key="btn_confirmar_imp_bd"):
                    if modo_imp_bd.startswith("Reemplazar"):
                        st.session_state.base_pilotos = lista_imp
                    else:
                        for reg_b in lista_imp:
                            upsert_piloto_en_base(reg_b)
                    st.session_state.historial.append(
                        f"BASE PILOTOS IMPORTADA: {len(lista_imp)} registro(s) desde '{archivo_base.name}'."
                    )
                    guardar_autoguardado()
                    st.success(f"¡Base de pilotos actualizada ({len(st.session_state.base_pilotos)} piloto(s) en total)!")
                    st.rerun()


# ------------------------------------------
# 8. HISTORIAL DE CAMBIOS
# ------------------------------------------
elif menu == "8. Historial de Cambios":
    st.header("📜 Historial de Cambios en la Sesión")

    if not st.session_state.historial:
        st.info("No se registraron cambios en esta sesión.")
    else:
        st.markdown(f"**Total de cambios registrados: {len(st.session_state.historial)}**")
        for idx, item in enumerate(reversed(st.session_state.historial), 1):
            st.text(f"{idx}. {item}")


# ------------------------------------------
# 9. EXPORTAR PDF
# ------------------------------------------
elif menu == "9. Exportar PDF":
    st.header("📄 Exportar Reporte PDF")

    if not st.session_state.pilotos:
        st.info("No hay pilotos registrados para generar el PDF.")
    else:
        st.write("Selecciona el tipo de informe que deseas generar:")

        opciones_pdf = [
            "Completo",
            "Nombre completo con placa y categoría",
            "Nombre y datos de pago"
        ]
        opcion_pdf = st.radio("Opciones de Información del Reporte:", opciones_pdf)

        st.markdown("---")

        try:
            pdf_bytes = generar_pdf(
                st.session_state.pilotos,
                opcion_pdf,
                pagos_seguro=st.session_state.pagos_seguro,
                precio_seguro=get_precio_seguro(),
                seguros_bonificados=get_seguros_bonificados(),
                gastos=st.session_state.gastos,
            )

            st.download_button(
                label="📥 Descargar Reporte PDF",
                data=pdf_bytes,
                file_name=f"reporte_pilotos_{opcion_pdf.lower().replace(' ', '_')}.pdf",
                mime="application/pdf"
            )
        except Exception as e:
            st.error(f"Error al generar el PDF: {e}")


# ------------------------------------------
# 10. REPORTE RESUMEN
# ------------------------------------------
elif menu == "10. Reporte Resumen":
    st.header("📑 Reporte Resumen")
    st.caption(
        "Resumen general a la vista (ingresos, gastos extra sin seguro, seguro aparte, salidas reales y fondo neto), "
        "pilotos, deudores, gratis, montos y desglose por persona. Elegí el formato y descargalo."
    )

    if not st.session_state.pilotos and not st.session_state.gastos and not st.session_state.pagos_seguro:
        st.info("No hay datos registrados para generar el reporte.")
    else:
        reporte_res = calcular_reporte(
            st.session_state.pilotos,
            st.session_state.gastos,
            st.session_state.pagos_seguro,
            get_precio_seguro(),
            get_seguros_bonificados(),
        )

        rc = reporte_res["datos"]["resumen_caja_por_medio"]
        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric(
            "Recaudado",
            f"${rc['ingresos']['total']:,.0f}",
            delta=f"Ef: ${rc['ingresos']['efectivo']:,.0f} | Tr: ${rc['ingresos']['transferencia']:,.0f}",
            delta_color="off",
        )
        k2.metric(
            "Gastos Extra (sin seguro)",
            f"${rc['gastos_extra']['total']:,.0f}",
            delta=f"Ef: ${rc['gastos_extra']['efectivo']:,.0f} | Tr: ${rc['gastos_extra']['transferencia']:,.0f}",
            delta_color="off",
        )
        delta_seg = (
            f"Exc: ${rc['seguro_excedente']:,.0f}"
            if rc["seguro_excedente"] > 0
            else f"Falta: ${rc['seguro_falta_pagar']:,.0f}"
        )
        k3.metric(
            "Seguro Pagado",
            f"${rc['seguro_pagado']['total']:,.0f}",
            delta=delta_seg,
            delta_color="off",
        )
        k4.metric(
            "Total Salidas Reales",
            f"${rc['total_salidas_reales']['total']:,.0f}",
            delta=f"Ef: ${rc['total_salidas_reales']['efectivo']:,.0f} | Tr: ${rc['total_salidas_reales']['transferencia']:,.0f}",
            delta_color="off",
        )
        k5.metric(
            "Fondo Neto Org.",
            f"${rc['fondo_neto_organizacion']:,.0f}",
            delta=f"En caja hoy: ${rc['saldo_real_caja']['total']:,.0f}",
            delta_color="off",
        )

        col_rf1, col_rf2 = st.columns([2, 1])
        formato_reporte = col_rf1.selectbox("Formato del archivo:", FORMATOS_REPORTE, key="formato_reporte_resumen")
        try:
            data_rep, nombre_rep, mime_rep = generar_archivo_reporte(reporte_res, formato_reporte)
            col_rf2.download_button(
                "📥 Descargar reporte",
                data=data_rep,
                file_name=nombre_rep,
                mime=mime_rep,
                key="descarga_reporte_resumen",
            )
        except Exception as e:
            st.error(f"No se pudo generar el reporte: {e}")

        with st.expander("📄 Resumen Sencillo (solo datos - PDF)", expanded=False):
            incluir_exentos_sencillo = st.checkbox(
                "Incluir pilotos con seguro bonificado individual en el conteo del seguro",
                value=False,
                key="chk_exentos_resumen_sencillo",
            )
            texto_sencillo = generar_resumen_sencillo(
                pilotos=st.session_state.pilotos,
                gastos=st.session_state.gastos,
                pagos_seguro=st.session_state.pagos_seguro,
                precio_seguro=get_precio_seguro(),
                seguros_bonificados=get_seguros_bonificados(),
                contar_exentos_en_seguro=incluir_exentos_sencillo,
            )
            st.text_area("Vista previa de los datos:", texto_sencillo, height=340, key="ta_resumen_sencillo")
            try:
                pdf_sencillo_bytes = resumen_sencillo_a_pdf(texto_sencillo)
                st.download_button(
                    label="📥 Descargar Resumen Sencillo (.pdf)",
                    data=pdf_sencillo_bytes,
                    file_name=f"resumen_sencillo_{datetime.date.today().isoformat()}.pdf",
                    mime="application/pdf",
                    key="descarga_resumen_sencillo_pdf",
                )
            except Exception as e:
                st.error(f"No se pudo generar el PDF del Resumen Sencillo: {e}")

        st.markdown("---")
        for sec_rep in reporte_res["secciones"]:
            st.subheader(sec_rep["titulo"])
            for linea_rep in sec_rep["lineas"]:
                st.write(linea_rep)
            if sec_rep["tabla"]:
                enc_rep, filas_rep = sec_rep["tabla"]
                st.dataframe(
                    [{h: _fmt_celda(v) for h, v in zip(enc_rep, fila)} for fila in filas_rep],
                    hide_index=True,
                    use_container_width=True,
                )