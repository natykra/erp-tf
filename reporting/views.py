from django.shortcuts import render, redirect
from django.db import models
from django.db.models import Sum, F, ExpressionWrapper, DecimalField, Case, When, Value, FloatField
from django.db.models.functions import ExtractMonth, ExtractYear, Coalesce, Cast
from sales.models import LinesSaleOrder
from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from users.models import UserRole

@login_required
def dashboard_reporting(request):
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__reporting'))['max_permission'] or 0

    if max_permission < 1:
        return redirect('core:dashboard')

    D_FIELD = DecimalField(max_digits=15, decimal_places=2)

    precio_usd = Case(
        When(
            currency__symbol='USD',
            then=Cast(F('price'), FloatField())
        ),
        default=ExpressionWrapper(
            F('price') * 1.0 / F('id_sale_order__exchange_rate'),
            output_field=FloatField()
        ),
        output_field=FloatField()
    )

    precio_cliente_usd = Case(
        When(
            saleorder__lines__currency__symbol='USD',
            then=Cast(F('saleorder__lines__price'), D_FIELD)
        ),
        default=ExpressionWrapper(
            Cast(F('saleorder__lines__price'), D_FIELD) /
            Cast(F('saleorder__exchange_rate'), D_FIELD),
            output_field=D_FIELD
        ),
        output_field=D_FIELD
    )

    precio_material_usd = Case(
        When(
            material_sale_lines__currency__symbol='USD',
            then=Cast(F('material_sale_lines__price'), D_FIELD)
        ),
        default=ExpressionWrapper(
            Cast(F('material_sale_lines__price'), D_FIELD) /
            Cast(F('material_sale_lines__id_sale_order__exchange_rate'), D_FIELD),
            output_field=D_FIELD
        ),
        output_field=D_FIELD
    )


    vendedor_filtro = request.GET.get('vendedor', '')
    material_filtro = request.GET.get('material', '')

    anios_filtro = request.GET.getlist('anios')

    anios_disponibles_qs = (
        LinesSaleOrder.objects
        .annotate(
            year=ExtractYear('id_sale_order__issue_date')
        )
        .values_list('year', flat=True)
        .distinct()
        .order_by('-year')
    )

    anios_disponibles = list(anios_disponibles_qs)

    if not anios_filtro:
        anios_seleccionados = anios_disponibles[:3]
    else:
        anios_seleccionados = [
            int(a)
            for a in anios_filtro
            if a.isdigit()
        ]

    vendedores_disponibles = (
        LinesSaleOrder.objects
        .values(
            'id_sale_order__id_seller',
            'id_sale_order__id_seller__name'
        )
        .distinct()
        .order_by('id_sale_order__id_seller__name')
    )


    materiales_disponibles = (
        LinesSaleOrder.objects
        .values(
            'id_material',
            'id_material__id_material',
            'id_material__name'
        )
        .distinct()
        .order_by('id_material__id_material')
    )



    costo_unitario_usd = Cast(
        F("cost_usd"),
        FloatField()
    )

    ingresos_usd = Sum(
        ExpressionWrapper(
            precio_usd * Cast(F('quantity'), D_FIELD),
            output_field=D_FIELD
        )
    )


    reporte_anual_qs = (
        LinesSaleOrder.objects
        .annotate(
            year=ExtractYear('id_sale_order__issue_date')
        )
        .values('year')
        .annotate(
            ingresos_usd=ingresos_usd,
            costos_usd=Sum(
                ExpressionWrapper(
                    costo_unitario_usd * Cast(F('quantity'), D_FIELD),
                    output_field=D_FIELD
                )
            )
        )
        .annotate(
            ganancia=ExpressionWrapper(
                F('ingresos_usd') - F('costos_usd'),
                output_field=D_FIELD
            )
        )
        .order_by('-year')
    )

    reporte_anual_list = list(reporte_anual_qs)

    for r in reporte_anual_list:
        costo = float(r['costos_usd'] or 0)
        ganancia = float(r['ganancia'] or 0)
        r['margen'] = (ganancia / costo * 100) if costo > 0 else 0


    raw_vendedores_qs = (
        LinesSaleOrder.objects
        .annotate(
            mes=ExtractMonth('id_sale_order__issue_date'),
            vendedor_nombre=F('id_sale_order__id_seller__name'),

            venta_linea=ExpressionWrapper(
                precio_usd * F('quantity'),
                output_field=FloatField()
            ),

            ganancia_linea=ExpressionWrapper(
                (precio_usd - costo_unitario_usd)
                * F('quantity'),
                output_field=FloatField()
            ),
        )
        .values('mes', 'vendedor_nombre')
        .annotate(
            venta_bruta_usd=Coalesce(
                Sum('venta_linea'),
                Value(0.0, output_field=FloatField())
            ),
            ganancia_usd=Coalesce(
                Sum('ganancia_linea'),
                Value(0.0, output_field=FloatField())
            ),
        )
        .order_by('mes', 'vendedor_nombre')
    )

    raw_vendedores = list(raw_vendedores_qs)

    MESES_NOM = {
        1: 'Enero',
        2: 'Febrero',
        3: 'Marzo',
        4: 'Abril',
        5: 'Mayo',
        6: 'Junio',
        7: 'Julio',
        8: 'Agosto',
        9: 'Septiembre',
        10: 'Octubre',
        11: 'Noviembre',
        12: 'Diciembre',
    }

    vendedores_unicos = sorted(
        list(
            set(
                item['vendedor_nombre']
                for item in raw_vendedores
                if item['vendedor_nombre']
            )
        )
    )

    meses_indices = sorted(list(set(item['mes'] for item in raw_vendedores)))

    tabla_vendedores = []

    for m_idx in meses_indices:
        fila = {
            'mes_nombre': MESES_NOM[m_idx],
            'vendedores': []
        }

        for v_nom in vendedores_unicos:
            data = next(
                (
                    item
                    for item in raw_vendedores
                    if item['mes'] == m_idx
                    and item['vendedor_nombre'] == v_nom
                ),
                None
            )

            fila['vendedores'].append({
                'ganancia': data['ganancia_usd'] if data else 0,
                'venta': data['venta_bruta_usd'] if data else 0,
            })

        tabla_vendedores.append(fila)



    evolucion_base = LinesSaleOrder.objects.all()

    if vendedor_filtro:
        evolucion_base = evolucion_base.filter(
            id_sale_order__id_seller_id=vendedor_filtro
        )

    if material_filtro:
        evolucion_base = evolucion_base.filter(
            id_material_id=material_filtro
        )

    if anios_seleccionados:
        evolucion_base = evolucion_base.filter(
            id_sale_order__issue_date__year__in=anios_seleccionados
        )

    evolucion_qs = (
        evolucion_base
        .annotate(
            mes_num=ExtractMonth('id_sale_order__issue_date'),
            year_num=ExtractYear('id_sale_order__issue_date')
        )
        .values(
            'year_num',
            'mes_num'
        )
        .annotate(
            ganancia=Coalesce(
                Sum(
                    ExpressionWrapper(
                        (precio_usd - costo_unitario_usd)
                        * Cast(F('quantity'), D_FIELD),
                        output_field=D_FIELD
                    )
                ),
                Value(0, output_field=D_FIELD)
            )
        )
        .order_by(
            'year_num',
            'mes_num'
        )
    )

#    evolucion_qs = (
#        LinesSaleOrder.objects
#        .filter(id_sale_order__issue_date__gte=hace_12_meses)
#        .annotate(
#            mes_num=ExtractMonth('id_sale_order__issue_date'),
#            year_num=ExtractYear('id_sale_order__issue_date')
#        )
#        .values(
#            'year_num',
#            'mes_num'
#        )
#        .annotate(
#            ganancia=Coalesce(
#                Sum(
#                    ExpressionWrapper(
#                        (precio_usd - costo_unitario_usd)
#                        * Cast(F('quantity'), D_FIELD),
#                        output_field=D_FIELD
#                    )
#                ),
#                Value(0, output_field=D_FIELD)
#            )
#        )
#        .order_by(
#            'year_num',
#            'mes_num'
#        )
#    )

#    labels = [
#        f"{r['mes_num']}/{r['year_num']}"
#        for r in evolucion_qs
#    ]

#    data_values = [
#        float(r["ganancia"] or 0)
#        for r in evolucion_qs
#    ]

    MESES_CORTOS = {
        1: 'Ene',
        2: 'Feb',
        3: 'Mar',
        4: 'Abr',
        5: 'May',
        6: 'Jun',
        7: 'Jul',
        8: 'Ago',
        9: 'Sep',
        10: 'Oct',
        11: 'Nov',
        12: 'Dic',
    }


    evolucion_por_anio = {}

    for r in evolucion_qs:
        anio = r['year_num']
        mes = r['mes_num']

        if anio not in evolucion_por_anio:
            evolucion_por_anio[anio] = {}

        evolucion_por_anio[anio][mes] = float(
            r['ganancia'] or 0
        )

    evolucion_labels = [
        MESES_CORTOS[i]
        for i in range(1, 13)
    ]

    evolucion_series = []

    for anio in sorted(anios_seleccionados):
        evolucion_series.append({
            'year': anio,
            'data': [
                evolucion_por_anio.get(anio, {}).get(mes, 0)
                for mes in range(1, 13)
            ]
        })



    ranking_clientes = (
        LinesSaleOrder.objects
        .annotate(
            cliente_nombre=F("id_sale_order__id_customer__name"),
            vendedor_asignado=F("id_sale_order__id_customer__seller__name"),
            ganancia_linea=ExpressionWrapper(
                (precio_usd - costo_unitario_usd) * F("quantity"),
                output_field=FloatField(),
            ),
        )
        .values(
            "id_sale_order__id_customer",
            "cliente_nombre",
            "vendedor_asignado",
        )
        .annotate(
            ganancia_total_usd=Coalesce(
                Sum("ganancia_linea"),
                Value(0.0),
            )
        )
        .order_by("-ganancia_total_usd")[:10]
    )

    ranking_materiales = (
        LinesSaleOrder.objects
        .annotate(
            material_codigo=F("id_material__id_material"),
            material_nombre=F("id_material__name"),
            ganancia_linea=ExpressionWrapper(
                (precio_usd - costo_unitario_usd) * F("quantity"),
                output_field=FloatField(),
            ),
        )
        .values(
            "id_material",
            "material_codigo",
            "material_nombre",
        )
        .annotate(
            ganancia_total_usd=Coalesce(
                Sum("ganancia_linea"),
                Value(0.0),
            )
        )
        .order_by("-ganancia_total_usd")[:10]
    )


    context = {
        'reporte_anual_list': reporte_anual_list,

        'vendedores_cabecera': vendedores_unicos,
        'tabla_vendedores': tabla_vendedores,

        'ranking_clientes': ranking_clientes,
        'ranking_materiales': ranking_materiales,

        'evolucion_labels': evolucion_labels,
        'evolucion_series': evolucion_series,

        'vendedores_disponibles': vendedores_disponibles,
        'materiales_disponibles': materiales_disponibles,
        'anios_disponibles': anios_disponibles,

        'vendedor_filtro': vendedor_filtro,
        'material_filtro': material_filtro,
        'anios_seleccionados': anios_seleccionados,
    }

    return render(
        request,
        'reporting/dashboard_reporting.html',
        context
    )