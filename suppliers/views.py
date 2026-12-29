import csv
import io
import re
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import models
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.models import Country, Currency, Status
from purchases.models import PurchaseInvoice, PurchaseOrder, LinesPurchaseOrder
from accounting.models import Payment
from customers.views import convert_currency
from users.models import UserRole
from .forms import CsvUploadForm, SupplierForm
from .models import Supplier


@login_required
def suppliers_list(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__suppliers'))['max_permission'] or 0

    if max_permission == 0:
        return redirect('core:dashboard')

    suppliers_list = Supplier.objects.all()

    id_supplier = request.GET.get('id_supplier')
    name = request.GET.get('name')
    country = request.GET.get('country')
    status = request.GET.get('status')

    if id_supplier:
        suppliers_list = suppliers_list.filter(id_supplier__icontains=id_supplier)
    if name:
        suppliers_list = suppliers_list.filter(name__icontains=name)
    if country:
        try:
            country_obj = Country.objects.get(name__iexact=country)
            suppliers_list = suppliers_list.filter(country=country_obj)
        except Country.DoesNotExist:
            suppliers_list = suppliers_list.none()
    if status:
        try:
            status_obj = Status.objects.get(name__iexact=status)
            suppliers_list = suppliers_list.filter(status=status_obj)
        except Status.DoesNotExist:
            suppliers_list = suppliers_list.none()

    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="proveedores.csv"'

        response.write('\ufeff'.encode('utf-8'))
        writer = csv.writer(response)

        writer.writerow(['ID Supplier','Name','Legal Name','Tax_ID','Country','State/Province','Zip Code',
                         'Contact name', 'Contact role', 'Category', 'Payment terms', 'Currency', 'Status',
                        'Created_By','Created_At','Udpated_At'])

        for supplier in suppliers_list:
            writer.writerow([
                supplier.id_supplier,
                supplier.name,
                supplier.legal_name,
                supplier.tax_id,
                supplier.country,
                supplier.state_province,
                supplier.zip_code,
                supplier.contact_name,
                supplier.contact_role,
                supplier.category,
                supplier.payment_terms,
                supplier.currency,
                supplier.status,
                supplier.created_by.username if supplier.created_by else 'N/A',
                supplier.created_at.strftime('%Y-%m-%d %H:%M:%S'),
                supplier.updated_at.strftime('%Y-%m-%d %H:%M:%S'),
            ])
        return response


    paginator = Paginator(suppliers_list,10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    try:
        all_statuses = Status.objects.all().order_by('name')
    except NameError:
        all_statuses = []

    try:
        all_country = Country.objects.all().order_by('name')
    except NameError:
        all_country = []

    context = {
        'page_obj': page_obj,
        'all_statuses': all_statuses,
        'all_country': all_country,
        #'permissions': {'suppliers': max_permission},
    }

    return render(request, 'suppliers/suppliers_list.html', context)


@login_required
def supplier_create(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__suppliers'))['max_permission'] or 0

    if max_permission == 1:
        return redirect('suppliers:suppliers_list')
    if max_permission == 0:
        return redirect('core:dashboard')

    if request.method == 'POST':
        form = SupplierForm(request.POST)
        if form.is_valid():

            supplier = form.save(commit=False)
            supplier.created_by = request.user
            supplier.save()

            return redirect('suppliers:suppliers_list')
    else:

        last_supplier = Supplier.objects.all().order_by('id_supplier').last()

        if last_supplier and last_supplier.id_supplier:
            match = re.search(r'\d+', last_supplier.id_supplier)
            if match:
                next_number = int(match.group()) + 1
                suggested_id = f"SUPP-{next_number:03d}"
            else:
                suggested_id = "SUPP-001"
        else:
            suggested_id = "SUPP-001"

        form = SupplierForm(initial={'id_supplier': suggested_id})

    return render (request, 'suppliers/supplier_form.html', {'form': form})

@login_required
def supplier_edit(request,pk):

    supplier = get_object_or_404(Supplier,pk=pk)

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__suppliers'))['max_permission'] or 0

    if max_permission == 1:
        return redirect('suppliers:suppliers_list')
    if max_permission == 0:
        return redirect('core:dashboard')

    if request.method == 'POST':
        form = SupplierForm(request.POST, instance=supplier)
        if form.is_valid():
            form.save()
            return redirect('suppliers:suppliers_list')
    else:
        form = SupplierForm(instance=supplier)

    context = {
        'form':form,
        'supplier': supplier,
    }

    return render(request, 'suppliers/supplier_form.html', context)

@login_required
def supplier_delete(request,pk):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__suppliers'))['max_permission'] or 0

    if max_permission > 2:
        return redirect('suppliers:suppliers_list')

    supplier = get_object_or_404(Supplier,pk=pk)

    if request.method == 'POST':
        supplier.delete()
        return redirect('suppliers:suppliers_list')

    return redirect('suppliers:suppliers_list')


@login_required
def supplier_bulk_create(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__suppliers'))['max_permission'] or 0

    if max_permission < 2:
        return redirect('suppliers:suppliers_list')

    if request.method == 'POST':
        form = CsvUploadForm(request.POST,request.FILES)

        if form.is_valid():
            csv_file = request.FILES['csv_file']

            status_map = {s.name.strip().lower(): s for s in Status.objects.all()}
            country_map = {c.symbol.strip().lower(): c for c in Country.objects.all()}
            country_map.update({c.name.strip().lower(): c for c in Country.objects.all()})
            currency_map = {curr.symbol.strip().lower(): curr for curr in Currency.objects.all()}
            currency_map.update({curr.name.strip().lower(): curr for curr in Currency.objects.all()})

            try:
                data_set = csv_file.read().decode('UTF-8')
            except UnicodeDecodeError:
                try:
                    csv_file.seek(0)
                    data_set = csv_file.read().decode('ISO-8859-1')
                except Exception as e:
                    return render(request, 'suppliers/supplier_bulk_upload.html', {'form':form})

            io_string = io.StringIO(data_set)
            first_line = io_string.readline()
            dialect = ';' if ';' in first_line else ','
            io_string.seek(0)

            reader = csv.DictReader(io_string, delimiter=dialect)

            if reader.fieldnames:
                reader.fieldnames = [fn.strip().lower().replace('\ufeff','').replace('"','') for fn in reader.fieldnames]

                cleaned_fieldnames = [key.strip().lower() for key in reader.fieldnames]
                reader.fieldnames = cleaned_fieldnames

            last_supplier = Supplier.objects.all().order_by('id_supplier').last()
            next_num = 1
            if last_supplier and last_supplier.id_supplier:
                import re
                match = re.search(r'\d+', last_supplier.id_supplier)
                if match:
                    next_num = int(match.group()) + 1

            successful_records = []
            error_records = []
            suppliers_to_create = []

            for i, row in enumerate(reader):

                row_number = i + 2
                form_data = {k: v.strip() if v else '' for k, v in row.items()}

                suggested_id = f"SUPP-{next_num:03d}"
                form_data['id_supplier'] = suggested_id

                country_value = form_data.get('country', '').lower()
                country_obj = country_map.get(country_value)

                if country_obj:
                    form_data['country'] = country_obj.pk
                else:
                    error_records.append({
                        'row':row_number,
                        'data': row,
                        'errors': {'country':f'Pais "{country_value}" no encontrado.'}
                    })
                    continue

                currency_value = form_data.get('currency','').lower()
                currency_obj = currency_map.get(currency_value)

                if currency_obj:
                    form_data['currency'] = currency_obj.pk
                else:
                    error_records.append({
                        'row':row_number,
                        'data': row,
                        'errors': {'currency':f'Moneda "{currency_value}" no encontrada.'}
                    })
                    continue

                status_value = form_data.get('status','').lower()
                status_obj = status_map.get(status_value)

                if status_obj:
                    form_data['status'] = status_obj.pk
                else:
                    error_records.append({
                        'row':row_number,
                        'data': row,
                        'errors': {'status':f'Status "{status_value}" not found or invalid.'}
                    })
                    continue


                s_form = SupplierForm(form_data)

                if 'id_supplier' in s_form.fields:
                    s_form.fields['id_supplier'].required = False

                if s_form.is_valid():
                    supplier = s_form.save(commit=False)
                    supplier.created_by = request.user
                    suppliers_to_create.append(supplier)
                    successful_records.append({'row':row_number, 'data':form_data})

                    next_num += 1
                else:
                    errors = {
                        field:', '.join(err)
                        for field, err in form.errors.items()
                    }
                    error_records.append({
                        'row': row_number,
                        'data': form_data,
                        'errors': errors
                    })

            if suppliers_to_create:
                Supplier.objects.bulk_create(suppliers_to_create)

                messages.success(request, f'Process finished. {len(successful_records)} suppliers created successfully.')

            context = {
                'form': form,
                'successful_count': len(successful_records),
                'error_count': len(error_records),
                'total_rows': len(successful_records) + len(error_records),
                'error_records': error_records,
                'successfull_records': successful_records,
                'report_generated': True
            }

            return render(request, 'suppliers/supplier_bulk_upload.html', context)

        return render(request, 'suppliers/supplier_bulk_upload.html', {'form':form})

    else:

        form = CsvUploadForm()
        return render(request, 'suppliers/supplier_bulk_upload.html', {'form':form})

@login_required
def download_template_suppliers(request):

    header_fields = ['name', 'legal_name', 'tax_id', 'country', 'state_province',
                     'zip_code', 'contact_name', 'contact_role', 'category', 'payment_terms', 'currency',
                    'status']

    response = HttpResponse(content_type = 'text/csv')
    response['Content-Disposition'] = 'attachment; filename="proveedores_template.csv"'

    writer = csv.writer(response)
    writer.writerow(header_fields)

    return response

@login_required
def supplier_account_detail(request, supplier_id):
    supplier = get_object_or_404(Supplier, id_supplier=supplier_id)
    target_currency = supplier.currency
    today = timezone.now().date()

    invoices = PurchaseInvoice.objects.filter(
        id_purchase_order__id_supplier=supplier
    ).select_related('id_purchase_order', 'currency_invoice')

    payments = Payment.objects.filter(
        id_supplier=supplier,
        payment_type='Supplier'
    ).select_related('currency')

    movements = []

    for inv in invoices:
        #debit = Decimal(str(inv.total_amount))
        debit = convert_currency(
            inv.total_amount,
            inv.currency_invoice,
            target_currency,
            inv.id_purchase_order.exchange_rate
        )
        movements.append({
            'date': inv.invoice_date,
            'label': f"Orden de Compra: {inv.id_purchase_order.id_purchase_order}",
            'debit': debit,
            'credit': Decimal('0.00'),
            'type': 'invoice',
            'po_pk': inv.id_purchase_order.pk
        })

    from accounting.models import PaymentDetail
    for pay in payments:
        details = PaymentDetail.objects.filter(payment=pay)
        methods_list = list(set(detail.method for detail in details))
        methods_str = ", ".join(methods_list) if methods_list else "No especificado"

        #credit = Decimal(str(pay.total_amount))
        credit = convert_currency(
            pay.total_amount,
            pay.currency,
            target_currency,
            pay.exchange_rate
        )
        movements.append({
            'date': pay.payment_date,
            'label': f"Pago ({methods_str})",
            'debit': Decimal('0.00'),
            'credit': credit,
            'type': 'payment',
            'po_pk': None
        })

    movements.sort(key=lambda x: x['date'])

    current_accumulated = Decimal('0.00')
    final_movements = []

    for m in movements:
        current_accumulated += (m['debit'] - m['credit'])
        m['balance'] = current_accumulated
        final_movements.append(m)

    last_month_start = today - timedelta(days=30)
    last_year_start = today - timedelta(days=365)

    order_status = PurchaseOrder.objects.filter(id_supplier=supplier).aggregate(
        yearly_count=Count('id_purchase_order', filter=Q(created_at__date__gte=last_year_start)),
        monthly_new_count=Count('id_purchase_order', filter=Q(created_at__date__gte=last_month_start)),
    )

    frames_stats = LinesPurchaseOrder.objects.filter(
        id_purchase_order__id_supplier=supplier,
        id_purchase_order__created_at__date__gte=last_month_start
    ).values('id_material__name').annotate(total_qty=Sum('quantity')).order_by('-total_qty')[:5]

    context = {
        'supplier': supplier,
        'movements': final_movements,
        'total_balance': current_accumulated,
        'yearly_orders': order_status['yearly_count'],
        'monthly_orders': order_status['monthly_new_count'],
        'chart_labels': [item['id_material__name'] for item in frames_stats],
        'chart_values': [float(item['total_qty']) for item in frames_stats],
    }

    return render(request, 'suppliers/supplier_account_detail.html', context)