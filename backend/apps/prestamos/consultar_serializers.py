"""Serializadores de lectura del módulo de préstamos."""
from django.urls import reverse
from rest_framework import serializers

from apps.inventario.models import Material
from apps.inventario.serializers import FotoMaterial, InstanciaMaterialSerializer
from apps.prestamos.models import Devolucion, Garantia, Prestamo
from apps.prestamos.serializers import url_reporte_publica


def _serializar_actor_prestamo(usuario):
    """Serializa el actor responsable (entrega o recepción) con Nombre, DNI y Rol."""
    if usuario is None:
        return None
    rol = getattr(usuario, "rol", None)
    return {
        "nombre": f"{usuario.nombre} {usuario.apellido}".strip(),
        "dni": usuario.dni,
        "rol": rol.nombre if rol else "",
        "rol_display": rol.get_nombre_display() if rol else "",
    }


def serializar_checklist_inicial(prestamo):
    """Devuelve el checklist sin condición inicial y con URL privada de la foto."""
    fotos = {
        foto.indice: foto
        for foto in prestamo.fotos_checklist.filter(fase="inicial")
    }
    checklist = []
    for indice, item in enumerate(prestamo.checklist_inicial or []):
        if not isinstance(item, dict):
            continue
        foto = fotos.get(indice)
        checklist.append({
            "elemento": str(item.get("elemento", "")),
            "observacion": str(item.get("observacion", "")),
            "foto_url": (
                reverse(
                    "foto-checklist",
                    kwargs={
                        "prestamo_id": prestamo.pk,
                        "fase": "inicial",
                        "indice": indice,
                    },
                )
                if foto and foto.imagen
                else ""
            ),
        })
    return checklist


def serializar_checklist_devolucion(prestamo):
    """Devuelve el checklist final de la devolución con URL privada de la foto."""
    try:
        devolucion = prestamo.devolucion
    except Devolucion.DoesNotExist:
        return []

    fotos = {
        foto.indice: foto
        for foto in prestamo.fotos_checklist.filter(fase="final")
    }
    checklist = []
    for indice, item in enumerate(devolucion.checklist_devolucion or []):
        if not isinstance(item, dict):
            continue
        foto = fotos.get(indice)
        checklist.append({
            "elemento": str(item.get("elemento", "")),
            "estado": str(item.get("estado", "")),
            "observacion": str(item.get("observacion", "")),
            "foto_url": (
                reverse(
                    "foto-checklist",
                    kwargs={
                        "prestamo_id": prestamo.pk,
                        "fase": "final",
                        "indice": indice,
                    },
                )
                if foto and foto.imagen
                else ""
            ),
        })
    return checklist


class SugerenciaPrestatarioSerializer(serializers.Serializer):
    """Datos mínimos para identificar un prestatario durante la entrega."""

    dni = serializers.CharField(read_only=True)
    nombre_completo = serializers.SerializerMethodField()

    def get_nombre_completo(self, obj):
        return f"{obj.nombre} {obj.apellido}".strip()


def _extraer_balance_puntos(prestamo):
    """Devuelve el balance neto de puntos de la devolución (int) o None si no ha finalizado (PRTCAD-255)."""
    try:
        devolucion = prestamo.devolucion
    except Devolucion.DoesNotExist:
        return None
    resultado = devolucion.resultado or {}
    valor = resultado.get("puntos_delta")
    if valor is None:
        valor = resultado.get("delta_reputacion")
    if valor is None or isinstance(valor, bool):
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _serializar_resumen_devolucion(prestamo):
    """Devuelve el desglose de puntos e impacto de la devolución para el detalle histórico."""
    try:
        devolucion = prestamo.devolucion
    except Devolucion.DoesNotExist:
        return None
    resultado = devolucion.resultado or {}
    return {
        "balance_puntos": _extraer_balance_puntos(prestamo),
        "a_tiempo": resultado.get("a_tiempo"),
        "en_tiempo_gracia": bool(resultado.get("en_tiempo_gracia", False)),
        "dias_tardanza": int(resultado.get("dias_tardanza") or 0),
        "bonificacion": int(resultado.get("bonificacion") or 0),
        "tope_semanal_alcanzado": bool(resultado.get("tope_semanal_alcanzado", False)),
        "deduccion_tardanza_base": int(
            resultado.get("deduccion_tardanza_base", resultado.get("deduccion_tardanza") or 0) or 0
        ),
        "deduccion_tardanza": int(resultado.get("deduccion_tardanza") or 0),
        "tardanza_justificada": bool(
            devolucion.tardanza_justificada or resultado.get("tardanza_justificada", False)
        ),
        "justificacion_tardanza": devolucion.justificacion_tardanza
        or str(resultado.get("justificacion_tardanza", "") or ""),
        "dano": resultado.get("dano") or "sin_cambios",
        "hay_dano": bool(resultado.get("hay_dano", False)),
        "deduccion_dano": int(resultado.get("deduccion_dano") or 0),
        "cobro_economico": resultado.get("cobro_economico"),
        "reputacion_antes": resultado.get("reputacion_antes"),
        "reputacion_despues": resultado.get("reputacion_despues"),
        "tier_antes": resultado.get("tier_antes"),
        "tier_despues": resultado.get("tier_despues"),
    }


class PrestamoConsultaSerializer(serializers.ModelSerializer):
    material_id = serializers.UUIDField(source="material.id", read_only=True)
    material_nombre = serializers.CharField(source="material.nombre", read_only=True)
    material_codigo = serializers.CharField(
        source="material.codigo_material",
        read_only=True,
    )
    codigo_ejemplar = serializers.SerializerMethodField()
    estado = serializers.CharField(source="estado_consulta", read_only=True)
    fecha_devolucion = serializers.SerializerMethodField()
    balance_puntos = serializers.SerializerMethodField()

    class Meta:
        model = Prestamo
        fields = (
            "id",
            "material_id",
            "material_nombre",
            "material_codigo",
            "codigo_ejemplar",
            "fecha_entrega",
            "fecha_limite",
            "fecha_devolucion",
            "tiempo_prestamo_minutos",
            "tiempo_prestamo_dias",
            "estado",
            "es_excepcion",
            "balance_puntos",
        )
        read_only_fields = fields

    def get_codigo_ejemplar(self, prestamo):
        return prestamo.instancia.codigo_ejemplar if prestamo.instancia_id else None

    def get_fecha_devolucion(self, prestamo):
        try:
            return prestamo.devolucion.fecha_devolucion
        except Devolucion.DoesNotExist:
            return None

    def get_balance_puntos(self, prestamo):
        return _extraer_balance_puntos(prestamo)


class PrestamoHistorialSerializer(serializers.ModelSerializer):
    prestatario_nombre = serializers.SerializerMethodField()
    entregado_por = serializers.SerializerMethodField()
    recibido_por = serializers.SerializerMethodField()
    material_id = serializers.UUIDField(source="material.id", read_only=True)
    material_nombre = serializers.SerializerMethodField()
    material_codigo = serializers.SerializerMethodField()
    codigo_ejemplar = serializers.SerializerMethodField()
    estado = serializers.CharField(source="estado_consulta", read_only=True)
    fecha_devolucion = serializers.SerializerMethodField()
    balance_puntos = serializers.SerializerMethodField()
    material_snapshot = serializers.SerializerMethodField()
    instancia_snapshot = serializers.SerializerMethodField()

    class Meta:
        model = Prestamo
        fields = (
            "id",
            "prestatario_nombre",
            "entregado_por",
            "recibido_por",
            "material_id",
            "material_nombre",
            "material_codigo",
            "codigo_ejemplar",
            "fecha_entrega",
            "fecha_limite",
            "fecha_devolucion",
            "tiempo_prestamo_minutos",
            "tiempo_prestamo_dias",
            "estado",
            "es_excepcion",
            "balance_puntos",
            "material_snapshot",
            "instancia_snapshot",
        )
        read_only_fields = fields

    def get_prestatario_nombre(self, obj):
        return f"{obj.usuario.nombre} {obj.usuario.apellido}".strip()

    def get_fecha_devolucion(self, obj):
        try:
            return obj.devolucion.fecha_devolucion
        except Devolucion.DoesNotExist:
            return None

    def get_balance_puntos(self, obj):
        return _extraer_balance_puntos(obj)

    def get_entregado_por(self, obj):
        return _serializar_actor_prestamo(getattr(obj, "registrado_por", None))

    def get_recibido_por(self, obj):
        try:
            devolucion = obj.devolucion
        except Devolucion.DoesNotExist:
            return None
        return _serializar_actor_prestamo(getattr(devolucion, "realizado_por", None))

    def get_material_nombre(self, obj):
        snapshot = obj.material_snapshot or {}
        return snapshot.get("nombre") or (obj.material.nombre if obj.material else "")

    def get_material_codigo(self, obj):
        snapshot = obj.material_snapshot or {}
        return snapshot.get("codigo_material") or (obj.material.codigo_material if obj.material else "")

    def get_codigo_ejemplar(self, prestamo):
        snapshot = prestamo.instancia_snapshot or {}
        if snapshot.get("codigo_ejemplar"):
            return snapshot["codigo_ejemplar"]
        return prestamo.instancia.codigo_ejemplar if prestamo.instancia_id else None

    def get_material_snapshot(self, obj):
        return obj.material_snapshot or {}

    def get_instancia_snapshot(self, obj):
        return obj.instancia_snapshot or {}


class MaterialPrestamoHistorialSerializer(serializers.ModelSerializer):
    """Ficha técnica del material asociada al detalle histórico del préstamo."""

    foto = FotoMaterial(read_only=True)

    class Meta:
        model = Material
        fields = (
            "nombre",
            "descripcion",
            "codigo_material",
            "tipo",
            "estado",
            "es_alto_valor",
            "marca",
            "modelo",
            "numero_serie",
            "color",
            "foto",
            "tier_minimo_requerido",
            "tiempo_maximo_prestamo",
            "bonificacion_tiempo",
            "deduccion_tardanza",
            "deduccion_dano_parcial",
            "deduccion_dano_total",
            "costo_reparacion",
            "costo_reposicion",
        )
        read_only_fields = fields


class DocumentosGarantiaHistorialSerializer(serializers.Serializer):
    documento_identidad_disponible = serializers.SerializerMethodField()
    compromiso_responsabilidad_disponible = serializers.SerializerMethodField()

    def _obtener_garantia(self, prestamo):
        try:
            return prestamo.garantia
        except Garantia.DoesNotExist:
            return None

    def get_documento_identidad_disponible(self, prestamo):
        garantia = self._obtener_garantia(prestamo)
        return bool(garantia and garantia.documento_identidad)

    def get_compromiso_responsabilidad_disponible(self, prestamo):
        garantia = self._obtener_garantia(prestamo)
        return bool(garantia and garantia.compromiso_responsabilidad)


class PrestamoHistorialDetalleSerializer(serializers.ModelSerializer):
    """Detalle completo de préstamo para el titular y el historial de gestión."""

    prestatario_nombre = serializers.SerializerMethodField()
    prestatario_dni = serializers.CharField(source="usuario.dni", read_only=True)
    entregado_por = serializers.SerializerMethodField()
    recibido_por = serializers.SerializerMethodField()
    material = MaterialPrestamoHistorialSerializer(read_only=True)
    instancia = InstanciaMaterialSerializer(read_only=True, allow_null=True)
    material_snapshot = serializers.SerializerMethodField()
    instancia_snapshot = serializers.SerializerMethodField()
    documentos_garantia = DocumentosGarantiaHistorialSerializer(
        source="*",
        read_only=True,
    )
    estado = serializers.CharField(source="estado_consulta", read_only=True)
    checklist_inicial = serializers.SerializerMethodField()
    checklist_final = serializers.SerializerMethodField()
    fecha_devolucion = serializers.SerializerMethodField()
    justificacion_tardanza = serializers.SerializerMethodField()
    tardanza_justificada = serializers.SerializerMethodField()
    balance_puntos = serializers.SerializerMethodField()
    resultado_devolucion = serializers.SerializerMethodField()
    hay_dano = serializers.SerializerMethodField()
    reporte_url = serializers.SerializerMethodField()

    class Meta:
        model = Prestamo
        fields = (
            "id",
            "prestatario_nombre",
            "prestatario_dni",
            "entregado_por",
            "recibido_por",
            "material",
            "instancia",
            "material_snapshot",
            "instancia_snapshot",
            "fecha_entrega",
            "fecha_limite",
            "tiempo_prestamo_minutos",
            "tiempo_prestamo_dias",
            "estado",
            "es_excepcion",
            "checklist_inicial",
            "checklist_final",
            "fecha_devolucion",
            "justificacion_tardanza",
            "tardanza_justificada",
            "balance_puntos",
            "resultado_devolucion",
            "hay_dano",
            "reporte_url",
            "documentos_garantia",
        )
        read_only_fields = fields

    def get_prestatario_nombre(self, obj):
        return f"{obj.usuario.nombre} {obj.usuario.apellido}".strip()

    def get_entregado_por(self, obj):
        return _serializar_actor_prestamo(getattr(obj, "registrado_por", None))

    def get_recibido_por(self, obj):
        try:
            devolucion = obj.devolucion
        except Devolucion.DoesNotExist:
            return None
        return _serializar_actor_prestamo(getattr(devolucion, "realizado_por", None))

    def get_checklist_inicial(self, obj):
        return serializar_checklist_inicial(obj)

    def get_checklist_final(self, obj):
        return serializar_checklist_devolucion(obj)

    def get_fecha_devolucion(self, obj):
        try:
            return obj.devolucion.fecha_devolucion
        except Devolucion.DoesNotExist:
            return None

    def get_justificacion_tardanza(self, obj):
        try:
            devolucion = obj.devolucion
        except Devolucion.DoesNotExist:
            return ""
        return devolucion.justificacion_tardanza or str(
            (devolucion.resultado or {}).get("justificacion_tardanza", "") or ""
        )

    def get_tardanza_justificada(self, obj):
        try:
            devolucion = obj.devolucion
        except Devolucion.DoesNotExist:
            return False
        return bool(
            devolucion.tardanza_justificada
            or (devolucion.resultado or {}).get("tardanza_justificada", False)
        )

    def get_balance_puntos(self, obj):
        return _extraer_balance_puntos(obj)

    def get_resultado_devolucion(self, obj):
        return _serializar_resumen_devolucion(obj)

    def get_hay_dano(self, obj):
        try:
            devolucion = obj.devolucion
            resultado = devolucion.resultado or {}
            return bool(resultado.get("hay_dano", False))
        except Devolucion.DoesNotExist:
            return None

    def get_reporte_url(self, obj):
        try:
            devolucion = obj.devolucion
            return url_reporte_publica(devolucion) or None
        except Devolucion.DoesNotExist:
            return None

    def get_material_snapshot(self, obj):
        return obj.material_snapshot or {}

    def get_instancia_snapshot(self, obj):
        return obj.instancia_snapshot or {}

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        # Priorizar datos inmutables congelados en los snapshots históricos
        mat_snap = instance.material_snapshot or {}
        if mat_snap and ret.get("material"):
            for campo in (
                "nombre",
                "descripcion",
                "codigo_material",
                "tipo",
                "marca",
                "modelo",
                "numero_serie",
                "color",
                "tier_minimo_requerido",
                "tiempo_maximo_prestamo",
                "bonificacion_tiempo",
                "deduccion_tardanza",
                "deduccion_dano_parcial",
                "deduccion_dano_total",
                "costo_reparacion",
                "costo_reposicion",
            ):
                if campo in mat_snap and mat_snap[campo] is not None:
                    ret["material"][campo] = mat_snap[campo]

        inst_snap = instance.instancia_snapshot or {}
        if inst_snap and ret.get("instancia"):
            for campo in ("codigo_ejemplar", "numero_serie", "color", "observaciones", "ubicacion"):
                if campo in inst_snap and inst_snap[campo] is not None:
                    ret["instancia"][campo] = inst_snap[campo]
        elif inst_snap and not ret.get("instancia"):
            ret["instancia"] = inst_snap

        return ret


class PrestamoMaterialHistorialSerializer(serializers.ModelSerializer):
    """Fila resumida del historial de préstamos de un material."""

    prestatario = serializers.SerializerMethodField()
    codigo_ejemplar = serializers.SerializerMethodField()
    fecha_devolucion = serializers.SerializerMethodField()
    resultado = serializers.SerializerMethodField()

    class Meta:
        model = Prestamo
        fields = (
            "id",
            "prestatario",
            "codigo_ejemplar",
            "fecha_entrega",
            "fecha_limite",
            "fecha_devolucion",
            "resultado",
        )
        read_only_fields = fields

    def get_prestatario(self, obj):
        return f"{obj.usuario.nombre} {obj.usuario.apellido}".strip()

    def get_codigo_ejemplar(self, obj):
        if obj.instancia_id is None:
            return None
        return obj.instancia.codigo_ejemplar

    def get_fecha_devolucion(self, obj):
        try:
            return obj.devolucion.fecha_devolucion
        except Devolucion.DoesNotExist:
            return None

    def get_resultado(self, obj):
        try:
            devolucion = obj.devolucion
        except Devolucion.DoesNotExist:
            return "pendiente"

        if (devolucion.resultado or {}).get("hay_dano"):
            return "danado"
        if devolucion.fecha_devolucion <= obj.fecha_limite:
            return "a_tiempo"
        return "tardio"


class PrestamoDevolucionDetalleSerializer(serializers.ModelSerializer):
    """Datos para el formulario de devolución: estado visible, actores,
    checklist inicial y parámetros de sanción del material (RN06)."""

    material_id = serializers.UUIDField(source="material.id", read_only=True)
    material_nombre = serializers.SerializerMethodField()
    material_codigo = serializers.SerializerMethodField()
    codigo_ejemplar = serializers.SerializerMethodField()
    estado = serializers.CharField(source="estado_consulta", read_only=True)
    checklist_inicial = serializers.SerializerMethodField()
    prestatario_nombre = serializers.SerializerMethodField()
    prestatario_dni = serializers.CharField(source="usuario.dni", read_only=True)
    bonificacion_tiempo = serializers.IntegerField(
        source="material.bonificacion_tiempo",
        read_only=True,
    )
    deduccion_tardanza = serializers.IntegerField(
        source="material.deduccion_tardanza",
        read_only=True,
    )
    deduccion_dano_parcial = serializers.IntegerField(
        source="material.deduccion_dano_parcial",
        read_only=True,
    )
    deduccion_dano_total = serializers.IntegerField(
        source="material.deduccion_dano_total",
        read_only=True,
    )
    costo_reparacion = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        source="material.costo_reparacion",
        read_only=True,
        allow_null=True,
    )
    costo_reposicion = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        source="material.costo_reposicion",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = Prestamo
        fields = (
            "id",
            "material_id",
            "material_nombre",
            "material_codigo",
            "codigo_ejemplar",
            "fecha_entrega",
            "fecha_limite",
            "tiempo_prestamo_minutos",
            "tiempo_prestamo_dias",
            "estado",
            "es_excepcion",
            "prestatario_nombre",
            "prestatario_dni",
            "checklist_inicial",
            "bonificacion_tiempo",
            "deduccion_tardanza",
            "deduccion_dano_parcial",
            "deduccion_dano_total",
            "costo_reparacion",
            "costo_reposicion",
        )
        read_only_fields = fields

    def get_prestatario_nombre(self, obj):
        return f"{obj.usuario.nombre} {obj.usuario.apellido}".strip()

    def get_material_nombre(self, obj):
        snapshot = obj.material_snapshot or {}
        return snapshot.get("nombre") or (obj.material.nombre if obj.material else "")

    def get_material_codigo(self, obj):
        snapshot = obj.material_snapshot or {}
        return snapshot.get("codigo_material") or (obj.material.codigo_material if obj.material else "")

    def get_codigo_ejemplar(self, prestamo):
        snapshot = prestamo.instancia_snapshot or {}
        if snapshot.get("codigo_ejemplar"):
            return snapshot["codigo_ejemplar"]
        return prestamo.instancia.codigo_ejemplar if prestamo.instancia_id else None

    def get_checklist_inicial(self, obj):
        return serializar_checklist_inicial(obj)

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        # Priorizar parámetros y datos inmutables congelados al momento del préstamo
        mat_snap = instance.material_snapshot or {}
        for campo in (
            "bonificacion_tiempo",
            "deduccion_tardanza",
            "deduccion_dano_parcial",
            "deduccion_dano_total",
            "costo_reparacion",
            "costo_reposicion",
        ):
            if campo in mat_snap and mat_snap[campo] is not None:
                ret[campo] = mat_snap[campo]
        return ret
