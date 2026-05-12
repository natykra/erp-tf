from django.shortcuts import render
from django.db.models import Sum, F, ExpressionWrapper, DecimalField
from django.db.models.functions import ExtractMonth, ExtractYear, Coalesce, Cast
from sales.models import SaleInvoice, LinesSaleInovice, SaleOrder, LinesSaleOrder
from customers.models import Customer
from materials.models import Material
from datetime import datetime, timedelta

def dashboard_reporting(request):
    D_FIELD = DecimalField(max_digits=15, decimal_places=2)

    reporte_anual_qs = SaleInvoice.objects.annotate(
        year=ExtractYear('invoice_date')
    ).values('year').annotate(
        ingresos_usd=Sum(
            ExpressionWrapper(
                Cast(F('total_amount'), D_FIELD) / Cast(F('id_sale_order__exchange_rate'), D_FIELD),
                output_field=D_FIELD
            )
        ),
        costos_usd=Coalesce(Sum(
            ExpressionWrapper(
                Cast(F('lines__id_sale_order_line__id_material__material_purchase_lines__price'), D_FIELD) * 
                Cast(F('lines__quantity'), D_FIELD) / 
                Cast(F('id_sale_order__exchange_rate'), D_FIELD),
                output_field=D_FIELD
            )
        ), Cast(0, D_FIELD))
    ).annotate(
        ganancia=ExpressionWrapper(
            F('ingresos_usd') - F('costos_usd'), 
            output_field=D_FIELD
        )
    ).order_by('-year')

    reporte_anual_list = list(reporte_anual_qs)
    for r in reporte_anual_list:
        ingreso = float(r['ingresos_usd'] or 0)
        ganancia = float(r['ganancia'] or 0)
        r['margen'] = (ganancia / ingreso * 100) if ingreso > 0 else 0
    
    raw_vendedores = SaleInvoice.objects.annotate(
        mes=ExtractMonth('invoice_date'),
        vendedor_nombre=F('id_sale_order__id_seller__name')
    ).values('mes', 'vendedor_nombre').annotate(
        ganancia_usd=Coalesce(Sum(
            ExpressionWrapper(
                (Cast(F('lines__price'), D_FIELD) - 
                 Coalesce(Cast(F('lines__id_sale_order_line__id_material__material_purchase_lines__price'), D_FIELD), Cast(0, D_FIELD))) * 
                Cast(F('lines__quantity'), D_FIELD) / 
                Cast(F('id_sale_order__exchange_rate'), D_FIELD),
                output_field=D_FIELD
            )
        ), Cast(0, D_FIELD)),
        venta_bruta_usd=Coalesce(Sum( 
            ExpressionWrapper(
                Cast(F('lines__price'), D_FIELD) * Cast(F('lines__quantity'), D_FIELD) / Cast(F('id_sale_order__exchange_rate'), D_FIELD),
                output_field=D_FIELD
            )
        ), Cast(0, D_FIELD))
    ).order_by('mes')

    MESES_NOM = {
        1: 'Enero', 2: 'Febrero', 3: 'Marzo', 4: 'Abril', 5: 'Mayo', 6: 'Junio',
        7: 'Julio', 8: 'Agosto', 9: 'Septiembre', 10: 'Octubre', 11: 'Noviembre', 12: 'Diciembre'
    }

    vendedores_unicos = sorted(list(set(item['vendedor_nombre'] for item in raw_vendedores if item['vendedor_nombre'])))
    meses_indices = sorted(list(set(item['mes'] for item in raw_vendedores)))
    
    tabla_vendedores = []
    for m_idx in meses_indices:
        fila = {
            'mes_nombre': MESES_NOM[m_idx], 
            'vendedores': [] 
        }
        for v_nom in vendedores_unicos:
            data = next((item for item in raw_vendedores if item['mes'] == m_idx and item['vendedor_nombre'] == v_nom), None)
            fila['vendedores'].append({
                'ganancia': data['ganancia_usd'] if data else 0,
                'venta': data['venta_bruta_usd'] if data else 0
            })
        tabla_vendedores.append(fila)

    hace_12_meses = datetime.now() - timedelta(days=365)
    evolucion_qs = SaleInvoice.objects.filter(
        invoice_date__gte=hace_12_meses
    ).annotate(
        mes_num=ExtractMonth('invoice_date'),
        year_num=ExtractYear('invoice_date')
    ).values('year_num', 'mes_num').annotate(
        ganancia=Coalesce(Sum(
            ExpressionWrapper(
                (Cast(F('lines__price'), D_FIELD) - 
                 Coalesce(Cast(F('lines__id_sale_order_line__id_material__material_purchase_lines__price'), D_FIELD), Cast(0, D_FIELD))) * 
                Cast(F('lines__quantity'), D_FIELD) / 
                Cast(F('id_sale_order__exchange_rate'), D_FIELD),
                output_field=D_FIELD
            )
        ), Cast(0, D_FIELD))
    ).order_by('year_num', 'mes_num')

    ranking_clientes = Customer.objects.annotate(
        ganancia_total_usd=Coalesce(Sum(
            ExpressionWrapper(
                (Cast(F('saleorder__lines__price'), D_FIELD) - 
                 Coalesce(Cast(F('saleorder__lines__id_material__material_purchase_lines__price'), D_FIELD), Cast(0, D_FIELD))) * 
                Cast(F('saleorder__lines__quantity'), D_FIELD) / 
                Cast(F('saleorder__exchange_rate'), D_FIELD),
                output_field=D_FIELD
            )
        ), Cast(0, D_FIELD)),
        vendedor_asignado=F('seller__name')
    ).order_by('-ganancia_total_usd')[:10]

    ranking_materiales = Material.objects.annotate(
        ganancia_total_usd=Coalesce(Sum(
            ExpressionWrapper(
                (Cast(F('material_sale_lines__price'), D_FIELD) - 
                 Coalesce(Cast(F('material_purchase_lines__price'), D_FIELD), Cast(0, D_FIELD))) * 
                Cast(F('material_sale_lines__quantity'), D_FIELD) / 
                Cast(F('material_sale_lines__id_sale_order__exchange_rate'), D_FIELD),
                output_field=D_FIELD
            )
        ), Cast(0, D_FIELD))
    ).order_by('-ganancia_total_usd')[:10]

    labels = [f"{m['mes_num']}/{m['year_num']}" for m in evolucion_qs]
    data_values = [float(m['ganancia']) for m in evolucion_qs]

    context = {
            'reporte_anual_list': reporte_anual_list,
            'vendedores_cabecera': vendedores_unicos,  
            'tabla_vendedores': tabla_vendedores,     
            'ranking_clientes': ranking_clientes,
            'ranking_materiales': ranking_materiales,
            'evolucion_mensual_labels': labels,
            'evolucion_mensual_data': data_values,
        }
    
    return render(request, 'reporting/dashboard_reporting.html', context)