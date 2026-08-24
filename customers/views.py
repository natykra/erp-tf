import csv
import re
import io
import os
from decimal import Decimal
from datetime import timedelta

from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.db import models
from django.contrib import messages
from django.db.models import Sum, Q, Count
from django.utils import timezone

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader

from .models import Customer, Seller
from core.models import Country, Currency, Status
from accounting.models import Journal, Payment, PaymentDetail
from sales.models import SaleInvoice, SaleOrder, LinesSaleOrder
from .forms import CustomerForm, CsvUploadForm

from users.models import UserRole

def convert_currency(amount, from_currency, to_currency, exchange_rate):
    amount = Decimal(str(amount))
    exchange_rate = Decimal(str(exchange_rate))

    if from_currency == to_currency:
        return amount

    # USD -> ARS
    if from_currency.symbol == 'USD' and to_currency.symbol == 'ARS':
        return amount * exchange_rate

    # ARS -> USD
    if from_currency.symbol == 'ARS' and to_currency.symbol == 'USD':
        return amount / exchange_rate

    return amount

@login_required
def customers_list(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__customers'))['max_permission'] or 0

    if max_permission == 0:
        return redirect('dashboard')

    customers_list = Customer.objects.all()

    id_customer = request.GET.get('id_customer')
    name = request.GET.get('name')
    seller = request.GET.get('seller')
    status = request.GET.get('status')

    if id_customer:
        customers_list = customers_list.filter(id_customer__icontains=id_customer)
    if name:
        customers_list = customers_list.filter(name__icontains=name)
    if seller:
        try:
            seller_obj = Seller.objects.get(name__iexact=seller)
            customers_list = customers_list.filter(seller=seller_obj)
        except Seller.DoesNotExist:
            customers_list = customers_list.none()
    if status:
        try:
            status_obj = Status.objects.get(name__iexact=status)
            customers_list = customers_list.filter(status=status_obj)
        except Status.DoesNotExist:
            customers_list = customers_list.none()

    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="clientes.csv"'

        response.write('\ufeff'.encode('utf-8'))
        writer = csv.writer(response)

        writer.writerow(['ID Customer','Name','Legal Name','Tax_ID','Country','State/Province','Zip Code',
                         'Contact name', 'Contact role', 'Category', 'Currency', 'Seller', 'Status',
                        'Initial_Balance', 'Created_By','Created_At','Udpated_At'])

        for customer in customers_list:
            writer.writerow([
                customer.id_customer,
                customer.name,
                customer.legal_name,
                customer.tax_id,
                customer.country,
                customer.state_province,
                customer.zip_code,
                customer.contact_name,
                customer.contact_role,
                customer.category,
                customer.currency,
                customer.seller,
                customer.status,
                customer.initial_balance,
                customer.created_by.username if customer.created_by else 'N/A',
                customer.created_at.strftime('%Y-%m-%d %H:%M:%S'),
                customer.updated_at.strftime('%Y-%m-%d %H:%M:%S'),
            ])
        return response


    paginator = Paginator(customers_list,10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    try:
        all_statuses = Status.objects.all().order_by('name')
    except NameError:
        all_statuses = []

    try:
        all_seller = Seller.objects.all().order_by('name')
    except NameError:
        all_seller = []

    context = {
        'page_obj': page_obj,
        'all_statuses': all_statuses,
        'all_seller': all_seller,
        'permissions': {'customers': max_permission},
    }

    return render(request, 'customers/customers_list.html', context)


@login_required
def customer_create(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__customers'))['max_permission'] or 0

    if max_permission == 1:
        return redirect('customers')
    if max_permission == 0:
        return redirect('dashboard')

    if request.method == 'POST':
        data = request.POST.copy()

        if not data.get('id_customer'):
            last_customer = Customer.objects.all().order_by('id_customer').last()
            match = re.search(r'\d+', last_customer.id_customer) if last_customer else None
            data['id_customer'] = f"CR-{int(match.group()) + 1:03d}" if match else "CR-001"

        if not data.get('initial_balance'):
            data['initial_balance'] = '0.00'

        form = CustomerForm(data)
        if form.is_valid():

            customer = form.save(commit=False)
            customer.created_by = request.user
            customer.save()

            return redirect('customers:customers_list')

        else:
            print(f"DEBUG ERRORES: {form.errors}")
            return render(request, 'customers/customer_form.html', {'form': form})

    else:

        last_customer = Customer.objects.all().order_by('id_customer').last()

        if last_customer and last_customer.id_customer:
            match = re.search(r'\d+', last_customer.id_customer)
            if match:
                next_number = int(match.group()) + 1
                suggested_id = f"CR-{next_number:03d}"
            else:
                suggested_id = "CR-001"
        else:
            suggested_id = "CR-001"

        form = CustomerForm(initial={'id_customer': suggested_id})

    return render (request, 'customers/customer_form.html', {'form': form})

@login_required
def customer_edit(request, pk):

    customer = get_object_or_404(Customer, pk=pk)

    max_permission = UserRole.objects.filter(
        user_id=request.user
    ).aggregate(
        max_permission=models.Max('role__customers')
    )['max_permission'] or 0

    if max_permission == 1:
        return redirect('customers:customers_list')

    if max_permission == 0:
        return redirect('dashboard')

    if request.method == 'POST':
        data = request.POST.copy()

        if not data.get('id_customer'):
            data['id_customer'] = customer.id_customer

        form = CustomerForm(data, instance=customer)

        if form.is_valid():
            form.save()
            messages.success(request, 'Cliente actualizado correctamente.')
            return redirect('customers:customers_list')

    else:
        form = CustomerForm(instance=customer)

    context = {
        'form': form,
        'customer': customer,
    }

    return render(request, 'customers/customer_form.html', context)

@login_required
def customer_delete(request,pk):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__customers'))['max_permission'] or 0

    if max_permission > 2:
        return redirect('customers:customers_list')

    customer = get_object_or_404(Customer,pk=pk)

    if request.method == 'POST':
        customer.delete()
        return redirect('customers:customers_list')

    return redirect('customers:customers_list')


@login_required
def customer_bulk_create(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__customers'))['max_permission'] or 0

    if max_permission < 2:
        return redirect('customers:customer_list')

    if request.method == 'POST':
        form = CsvUploadForm(request.POST,request.FILES)

        if form.is_valid():
            csv_file = request.FILES['csv_file']

            status_map = {s.name.strip().lower(): s for s in Status.objects.all()}
            country_map = {c.symbol.strip().lower(): c for c in Country.objects.all()}
            country_map.update({c.name.strip().lower(): c for c in Country.objects.all()})
            currency_map = {curr.symbol.strip().lower(): curr for curr in Currency.objects.all()}
            currency_map.update({curr.name.strip().lower(): curr for curr in Currency.objects.all()})
            seller_map = {sl.symbol.strip().lower(): sl for sl in Seller.objects.all()}
            seller_map.update({sl.name.strip().lower(): sl for sl in Seller.objects.all()})

            try:
                data_set = csv_file.read().decode('UTF-8')
            except UnicodeDecodeError:
                try:
                    csv_file.seek(0)
                    data_set = csv_file.read().decode('ISO-8859-1')
                except Exception as e:
                    return render(request, 'customers/customer_bulk_upload.html', {'form':form})

            io_string = io.StringIO(data_set)
            first_line = io_string.readline()
            dialect = ';' if ';' in first_line else ','
            io_string.seek(0)

            reader = csv.DictReader(io_string, delimiter=dialect)

            if reader.fieldnames:
                reader.fieldnames = [fn.strip().lower().replace('\ufeff', '').replace('"', '') for fn in reader.fieldnames]

                cleaned_fieldnames = [key.strip().lower() for key in reader.fieldnames]
                reader.fieldnames = cleaned_fieldnames

            last_customer = Customer.objects.all().order_by('id_customer').last()
            next_num = 1
            if last_customer and last_customer.id_customer:
                import re
                match = re.search(r'\d+', last_customer.id_customer)
                if match:
                    next_num = int(match.group()) + 1

            successful_records = []
            error_records = []
            customers_to_create = []

            for i, row in enumerate(reader):

                row_number = i + 2
                form_data = {k: v.strip() if v else '' for k, v in row.items()}

                suggested_id = f"CR-{next_num:03d}"
                form_data['id_customer'] = suggested_id

                country_value = form_data.get('country','').strip().lower()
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

                currency_value = form_data.get('currency','').strip().lower()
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

                seller_value = form_data.get('seller','').strip().lower()
                seller_obj = seller_map.get(seller_value)

                if seller_obj:
                    form_data['seller'] =  seller_obj.pk
                else:
                    error_records.append({
                        'row':row_number,
                        'data': row,
                        'errors': {'seller':f'Vendedor "{seller_value}" no encontrado.'}
                    })
                    continue

                status_value = form_data.get('status','').strip().lower()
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

                balance_value = form_data.get('initial_balance', '0.00').strip()
                try:
                    form_data['initial_balance'] = Decimal(balance_value)
                except:
                    form_data['initial_balance'] = Decimal('0.00')

                form = CustomerForm(form_data)

                if form.is_valid():
                    customer = form.save(commit=False)
                    customer.created_by = request.user
                    customers_to_create.append(customer)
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

            if customers_to_create:
                Customer.objects.bulk_create(customers_to_create)

            messages.success(request, f'Process finished. {len(successful_records)} customers created successfully.')

            context = {
                'form': form,
                'successful_count': len(successful_records),
                'error_count': len(error_records),
                'total_rows': len(successful_records) + len(error_records),
                'error_records': error_records,
                'successfull_records': successful_records,
                'report_generated': True
            }

            return render(request, 'customers/customer_bulk_upload.html', context)

        return render(request, 'customers/customer_bulk_upload.html', {'form':form})

    else:

        form = CsvUploadForm()
        return render(request, 'customers/customer_bulk_upload.html', {'form':form})

@login_required
def download_template_customers(request):

    header_fields = ['name', 'legal_name', 'tax_id', 'country', 'state_province', 'zip_code',
                     'contact_name', 'contact_role', 'category', 'currency',
                    'seller', 'status', 'initial_balance']

    response = HttpResponse(content_type = 'text/csv')
    response['Content-Disposition'] = 'attachment; filename="clientes_template.csv"'

    writer = csv.writer(response)
    writer.writerow(header_fields)

    return response

@login_required
def customer_account_detail(request, customer_id):
    customer = get_object_or_404(Customer, pk=customer_id)
    target_currency = customer.currency
    months_filter = request.GET.get('months', '24')
    today = timezone.now()

    try:
        filter_limit = (today - timedelta(days=int(months_filter) * 30)).date()
    except ValueError:
        filter_limit = (today - timedelta(days=24 * 30)).date()
        months_filter = '24'

    old_invoices = SaleInvoice.objects.filter(id_sale_order__id_customer=customer, invoice_date__lt=filter_limit)
    old_payments = Payment.objects.filter(id_customer=customer, payment_type='Customer', payment_date__lt=filter_limit)

    initial_balance_value = customer.initial_balance
    for inv in old_invoices:
        rate = Decimal(str(inv.id_sale_order.exchange_rate)) if inv.currency_invoice != target_currency else Decimal('1.0')
        initial_balance_value += Decimal(str(inv.total_amount)) * rate
    for pay in old_payments:
        rate = Decimal(str(pay.exchange_rate)) if pay.currency != target_currency else Decimal('1.0')
        initial_balance_value -= Decimal(str(pay.total_amount)) * rate

    invoices = SaleInvoice.objects.filter(id_sale_order__id_customer=customer, invoice_date__gte=filter_limit)
    payments = Payment.objects.filter(id_customer=customer, payment_type='Customer', payment_date__gte=filter_limit)
    movements = []

    for inv in invoices:
#        rate = Decimal(str(inv.id_sale_order.exchange_rate)) if inv.currency_invoice != target_currency else Decimal('1.0')
        converted_invoice = convert_currency(
            inv.total_amount,
            inv.currency_invoice,
            target_currency,
            inv.id_sale_order.exchange_rate
        )
        movements.append({
            'date': inv.invoice_date,
            'label': f"Orden de Venta: {inv.id_sale_order.id_sale_order}",
#            'debit': Decimal(str(inv.total_amount)) * rate,
            'debit': converted_invoice,
            'credit': Decimal('0.00'),
            'pk': inv.id_sale_order.pk,
            'type': 'invoice'
        })

    for pay in payments:
        details = PaymentDetail.objects.filter(payment=pay)
        methods_list = list(set(detail.method for detail in details))
        methods_str = ", ".join(methods_list) if methods_list else "No especificado"
#        rate = Decimal(str(pay.exchange_rate)) if pay.currency != target_currency else Decimal('1.0')
        converted_payment = convert_currency(
            pay.total_amount,
            pay.currency,
            target_currency,
            pay.exchange_rate
        )
        movements.append({
            'date': pay.payment_date,
            'label': f"Pago ({methods_str})",
            'debit': Decimal('0.00'),
#            'credit': Decimal(str(pay.total_amount)) * rate,
            'credit': converted_payment,
            'pk': pay.pk,
            'type': 'payment'
        })

    movements.sort(key=lambda x: x['date'])

    current_balance = initial_balance_value
    final_movements = []

    final_movements.append({
        'date': None,
        'so_id_display': 'Saldo Anterior',
        'debit': 0,
        'credit':0,
        'balance': current_balance,
        'is_anchor': True
    })

    for m in movements:
        current_balance += (m['debit'] - m['credit'])
        m['balance'] = current_balance
        final_movements.append(m)

    actual_balance = current_balance

    last_month_start = today - timedelta(days=30)
    last_year_start = today - timedelta(days=365)
    order_status = SaleOrder.objects.filter(id_customer=customer).aggregate(
        yearly_count=Count('id_sale_order', filter=Q(created_at__date__gte=last_year_start)),
        monthly_new_count=Count('id_sale_order', filter=Q(created_at__date__gte=last_month_start)),
    )

    top_materials = LinesSaleOrder.objects.filter(
            id_sale_order__id_customer=customer
        ).values('id_material__name' ).annotate(
            total_qty=Sum('quantity')
        ).order_by('-total_qty')[:5]

    chart_labels = [item['id_material__name'] for item in top_materials]
    chart_values = [float(item['total_qty']) for item in top_materials]

    context = {
        'customer': customer,
        'movements': final_movements,
        'actual_balance': actual_balance,
        'yearly_orders': order_status['yearly_count'],
        'monthly_orders': order_status['monthly_new_count'],
        'chart_labels': chart_labels,
        'chart_values': chart_values,
        'current_filter': months_filter,
    }

    return render(request, 'customers/customer_account_detail.html', context)

@login_required
def export_customer_account_pdf(request, customer_pk):
    customer = get_object_or_404(Customer, pk=customer_pk)
    target_currency = customer.currency
    months_filter = request.GET.get('months', '24')
    today = timezone.now()

    try:
        filter_limit = (today - timedelta(days=int(months_filter) * 30)).date()
    except:
        filter_limit = (today - timedelta(days=24 * 30)).date()

    old_invoices = SaleInvoice.objects.filter(
       id_sale_order__id_customer=customer,
       invoice_date__lt=filter_limit
    ).select_related('id_sale_order', 'currency_invoice')

    old_payments = Payment.objects.filter(
        id_customer=customer,
        payment_type='Customer',
        payment_date__lt=filter_limit
    )

    initial_balance = customer.initial_balance
    for inv in old_invoices:
        rate = Decimal(str(inv.id_sale_order.exchange_rate)) if inv.currency_invoice != target_currency else Decimal('1.0')
        initial_balance += Decimal(str(inv.total_amount)) * rate

    for pay in old_payments:
        rate = Decimal(str(pay.exchange_rate)) if pay.currency != target_currency else Decimal('1.0')
        initial_balance -= Decimal(str(pay.total_amount)) * rate

    # --- 2. MOVIMIENTOS DEL PERIODO ---
    invoices = SaleInvoice.objects.filter(
        id_sale_order__id_customer=customer,
        invoice_date__gte=filter_limit
    ).select_related('id_sale_order', 'currency_invoice')

    payments = Payment.objects.filter(
        id_customer=customer,
        payment_type='Customer',
        payment_date__gte=filter_limit
    )

    movements = []
    for inv in invoices:
        rate = Decimal(str(inv.id_sale_order.exchange_rate)) if inv.currency_invoice != target_currency else Decimal('1.0')
        movements.append({
            'date': inv.invoice_date,
            'label': f"SO: {inv.id_sale_order.id_sale_order}",
            'debit': Decimal(str(inv.total_amount)) * rate,
            'credit': Decimal('0.00'),
        })

    from accounting.models import PaymentDetail
    for pay in payments:
        details = PaymentDetail.objects.filter(payment=pay)
        methods_list = list(set(detail.method for detail in details))
        methods_str = ", ".join(methods_list) if methods_list else "No especificado"

        rate = Decimal(str(pay.exchange_rate)) if pay.currency != target_currency else Decimal('1.0')
        movements.append({
            'date': pay.payment_date,
            'label': f"Pago ({methods_str})",
            'debit': Decimal('0.00'),
            'credit': Decimal(str(pay.total_amount)) * rate,
        })

    movements.sort(key=lambda x: x['date'])

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="Resumen_{customer.id_customer}.pdf"'

    p = canvas.Canvas(response, pagesize=A4)
    width, height = A4

    BASE_CORE_PATH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    logo_path = os.path.join(BASE_CORE_PATH, 'core', 'static', 'img', 'optica_global.png')

    def draw_structure(p, page_num):
        p.setFillColor(colors.whitesmoke)
        p.rect(1 * cm, height - 4 * cm, width - 2 * cm, 3 * cm, fill=1, stroke=0)
        if os.path.exists(logo_path):
            img = ImageReader(logo_path)
            p.drawImage(img, 1.5 * cm, height - 3.5 * cm, width=4 * cm, preserveAspectRatio=True, mask='auto')
        p.setFillColor(colors.black)
        p.setFont("Helvetica-Bold", 16)
        p.drawString(6 * cm, height - 2 * cm, "ESTADO DE CUENTA CORRIENTE")
        p.setFont("Helvetica", 10)
        p.drawString(6 * cm, height - 2.6 * cm, f"CLIENTE: {customer.legal_name}")
        p.drawString(6 * cm, height - 3.1 * cm, f"MONEDA BASE: {target_currency.name} ({target_currency.symbol})")
        p.drawRightString(width - 1.5 * cm, height - 2 * cm, f"Página {page_num}")
        p.drawRightString(width - 1.5 * cm, height - 2.6 * cm, f"Fecha: {today.strftime('%d/%m/%Y')}")

    page_num = 1
    draw_structure(p, page_num)

    y = height - 5 * cm
    p.setFont("Helvetica-Bold", 10)
    p.drawString(1.5 * cm, y, "Fecha")
    p.drawString(4 * cm, y, "Referencia / Concepto")
    p.drawRightString(11 * cm, y, "Débito")
    p.drawRightString(14.5 * cm, y, "Crédito")
    p.drawRightString(18.5 * cm, y, "Saldo Acum.")
    p.line(1.5 * cm, y - 0.2 * cm, width - 1.5 * cm, y - 0.2 * cm)

    y -= 0.8 * cm
    p.setFont("Helvetica", 10)
    p.setFillColor(colors.darkgrey)
    p.drawString(4 * cm, y, "Saldo anterior (apertura de periodo)")
    p.drawRightString(18.5 * cm, y, f"{initial_balance:,.2f}")
    p.setFillColor(colors.black)

    accumulated = initial_balance
    y -= 0.6 * cm

    for mov in movements:
        if y < 3 * cm:
            p.showPage()
            page_num += 1
            draw_structure(p, page_num)
            y = height - 5 * cm
            p.setFont("Helvetica", 10)

        accumulated += (mov['debit'] - mov['credit'])

        p.drawString(1.5 * cm, y, mov['date'].strftime('%d/%m/%Y'))
        p.drawString(4 * cm, y, mov['label'])
        p.drawRightString(11 * cm, y, f"{mov['debit']:,.2f}" if mov['debit'] > 0 else "0.00")
        p.drawRightString(14.5 * cm, y, f"{mov['credit']:,.2f}" if mov['credit'] > 0 else "0.00")
        p.setFont("Helvetica-Bold", 10)
        p.drawRightString(18.5 * cm, y, f"{accumulated:,.2f}")
        p.setFont("Helvetica", 10)
        y -= 0.6 * cm

    y -= 1 * cm
    p.line(11 * cm, y + 0.3 * cm, width - 1.5 * cm, y + 0.3 * cm)
    p.setFont("Helvetica-Bold", 12)
    p.drawString(11 * cm, y - 0.2 * cm, "SALDO FINAL:")
    p.drawRightString(18.5 * cm, y - 0.2 * cm, f"{target_currency.symbol} {accumulated:,.2f}")

    p.showPage()
    p.save()
    return response