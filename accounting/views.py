import json

from django.contrib.auth.decorators import login_required
from django.shortcuts import render, get_object_or_404
from django.db.models import IntegerField, Max, Sum
from django.db.models.functions import Cast
from django.db import transaction
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from datetime import timedelta
from django.utils import timezone

from .models import Payment, PaymentDetail, AccountAccount, Journal
from sales.models import SaleInvoice
from purchases.models import PurchaseInvoice
from core.models import Currency
from customers.models import Customer
from suppliers.models import Supplier

def get_next_id(model_class, field_name):
    result = model_class.objects.annotate(
        id_int = Cast(field_name, IntegerField())
    ).aggregate(max_val=Max('id_int'))

    last_id = result.get('max_val')
    next_number = (last_id + 1) if last_id is not None else 1
    return str(next_number).zfill(10)

@login_required
def payment_create_view(request):
    customers = Customer.objects.all().order_by('name')
    suppliers = Supplier.objects.all().order_by('name')
    currencies = Currency.objects.all()

    context = {
        'customers': customers,
        'suppliers': suppliers,
        'currencies': currencies,
    }

    return render(request, 'accounting/payment_form.html', context)

@csrf_exempt
@require_POST
@transaction.atomic
def save_payment(request):

    try:
        data = json.loads(request.body)
        payment_type = data.get('payment_type')
        details_data = data.get('details', [])

        cust_id = data.get('id_customer')
        supp_id = data.get('id_supplier')

        id_customer = cust_id if cust_id and cust_id.strip() != "" else None
        id_supplier = supp_id if supp_id and supp_id.strip() != "" else None

        exchange_rate = data.get('exchange_rate', 1.0)

        recent_payment = Payment.objects.filter(
            payment_type=payment_type,
            payment_date=data.get("date"),
            id_customer_id=id_customer,
            id_supplier_id=id_supplier,
            currency_id=data.get("currency_id"),
            total_amount=data.get("total_amount"),
            created_by=request.user,
            created_at__gte=timezone.now() - timedelta(seconds=10),
        ).exists()

        if recent_payment:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Este pago ya fue registrado recientemente. Si no aparece en pantalla, actualizá la página antes de volver a intentar."
                },
                status=400,
            )

        next_id = get_next_id(Payment, 'id_payment')

        payment = Payment.objects.create(
            id_payment=next_id,
            payment_type=payment_type,
            payment_date=data.get('date'),
            id_customer_id=id_customer,
            id_supplier_id=id_supplier,
            currency_id=data.get('currency_id'),
            exchange_rate=exchange_rate,
            total_amount=data.get('total_amount'),
            created_by=request.user
        )

        for index, detail in enumerate(details_data):
            method=detail.get('method')
            amount=float(detail.get('amount'))

            PaymentDetail.objects.create(
                payment=payment,
                method=method,
                amount=amount,
                bank=detail.get('bank'),
                serial_number=detail.get('serial_number'),
                due_date=detail.get('due_date'),
            )

            if payment_type == 'Customer':
                acc_credit = get_object_or_404(AccountAccount, code='1100')
                if method == 'Cash':
                     acc_debit = get_object_or_404(AccountAccount, code='1000')
                elif method == 'Transfer':
                     acc_debit = get_object_or_404(AccountAccount, code='1001')
                elif method == 'Check':
                     acc_debit = get_object_or_404(AccountAccount, code='1002')
            elif payment_type == 'Supplier':
                acc_debit = get_object_or_404(AccountAccount, code='2000')
                if method == 'Cash':
                     acc_credit = get_object_or_404(AccountAccount, code='1000')
                elif method == 'Transfer':
                     acc_credit = get_object_or_404(AccountAccount, code='1001')
                elif method == 'Check':
                     acc_credit = get_object_or_404(AccountAccount, code='1002')

            Journal.objects.create(
                 id_journal=f"PAY-{next_id}-D{index}",
                 group_journal=next_id,
                 reference=f"PAY - {payment.payment_type} - {method} - {next_id}",
                 id_account=acc_debit,
                 debit=amount,
                 credit=0,
                 currency=payment.currency,
                 created_by=request.user
            )

            Journal.objects.create(
                 id_journal=f"PAY-{next_id}-C{index}",
                 group_journal=next_id,
                 reference=f"PAY - {payment.payment_type} - {method} - {next_id}",
                 id_account=acc_credit,
                 debit=0,
                 credit=amount,
                 currency=payment.currency,
                 created_by=request.user
            )

        return JsonResponse({'success': True, 'id_payment': next_id})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

def get_customer_supplier_balance(request, entity_type, entity_id):
    account_code = '1100' if entity_type == 'customer' else '2000'
    account = get_object_or_404(AccountAccount, code=account_code)

    filtros = {'id_account': account}
    if entity_type == 'customer':
        obj = get_object_or_404(Customer, id_customer=entity_id)
        initial = obj.initial_balance or 0
        balance = float(obj.current_balance) + float(initial)
    else:
        obj = get_object_or_404(Supplier, id_supplier=entity_id)
        debits = PurchaseInvoice.objects.filter(id_purchase_order__id_supplier=obj).aggregate(total=Sum('total_amount'))['total'] or 0
        credits = Payment.objects.filter(id_supplier=obj, payment_type='Supplier').aggregate(total=Sum('total_amount'))['total'] or 0
        balance = float(debits) - float(credits)

    return JsonResponse({
        'success': True,
        'balance': balance,
        'currency_id': obj.currency.id if obj.currency else 1,
        'currency_symbol': obj.currency.symbol if obj.currency else "$"
    })