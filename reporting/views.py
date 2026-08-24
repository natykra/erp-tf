from django.shortcuts import render
from django.db.models import Sum, F, ExpressionWrapper, DecimalField, Case, When, Value, FloatField
from django.db.models.functions import ExtractMonth, ExtractYear, Coalesce, Cast
from sales.models import LinesSaleOrder
from customers.models import Customer
from materials.models import Material
from datetime import datetime, timedelta


def dashboard_reporting(request):
    D_FIELD = DecimalField(max_digits=15, decimal_places=2)

    # -----------------------------
    # Expresiones reutilizables
    # -----------------------------

    # Precio de LinesSaleOrder expresado en USD
    precio_usd = Case(
        When(
            currency__symbol='USD',
            then=Cast(F('price'), FloatField())
        ),
        default=ExpressionWrapper(
            F('price') * 1.0 / F('id_sale_order__exchange_rate'),
            output_field=FloatField()
            #Cast(F('price'), D_FIELD) /
            #Cast(F('id_sale_order__exchange_rate'), D_FIELD),
            #output_field=D_FIELD
        ),
        output_field=FloatField()
        #output_field=D_FIELD
    )

    # Precio visto desde Customer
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

    # Precio visto desde Material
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

    #costo_unitario_usd = Cast(F('cost_usd'), D_FIELD)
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

    # -----------------------------
    # Reporte anual
    # -----------------------------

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
        ingreso = float(r['ingresos_usd'] or 0)
        ganancia = float(r['ganancia'] or 0)
        r['margen'] = (ganancia / ingreso * 100) if ingreso > 0 else 0

    # -----------------------------
    # Tabla vendedores
    # -----------------------------

    raw_vendedores_qs = (
        LinesSaleOrder.objects
        .annotate(
            mes=ExtractMonth('id_sale_order__issue_date'),
            vendedor_nombre=F('id_sale_order__id_seller__name'),

            venta_linea=ExpressionWrapper(
                #precio_usd * Cast(F('quantity'), D_FIELD),
                #output_field=D_FIELD
                precio_usd * F('quantity'),
                output_field=FloatField()
            ),

            ganancia_linea=ExpressionWrapper(
                (precio_usd - costo_unitario_usd)
                #* Cast(F('quantity'), D_FIELD),
                * F('quantity'),
                output_field=FloatField()
                #output_field=D_FIELD
            ),
        )
        .values('mes', 'vendedor_nombre')
        .annotate(
            venta_bruta_usd=Coalesce(
                Sum('venta_linea'),
                #Value(0, output_field=D_FIELD)
                Value(0.0, output_field=FloatField())
            ),
            ganancia_usd=Coalesce(
                Sum('ganancia_linea'),
                #Value(0, output_field=D_FIELD)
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

    # -----------------------------
    # Evolución mensual
    # -----------------------------

    hace_12_meses = datetime.now() - timedelta(days=365)

    evolucion_qs = (
        LinesSaleOrder.objects
        .filter(id_sale_order__issue_date__gte=hace_12_meses)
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

    labels = [
        f"{r['mes_num']}/{r['year_num']}"
        for r in evolucion_qs
    ]

    data_values = [
        float(r["ganancia"] or 0)
        for r in evolucion_qs
    ]

    # -----------------------------
    # Ranking clientes
    # -----------------------------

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
    # -----------------------------
    # Ranking materiales
    # -----------------------------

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
        'evolucion_mensual_labels': labels,
        'evolucion_mensual_data': data_values,
    }

    return render(
        request,
        'reporting/dashboard_reporting.html',
        context
    )