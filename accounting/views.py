import json

from django.contrib.auth.decorators import login_required
from django.shortcuts import render, get_object_or_404, redirect
from django.db.models import IntegerField, Max, Sum
from django.db.models.functions import Cast
from django.db import transaction, models
from django.http import JsonResponse
#from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from datetime import timedelta
from django.utils import timezone

from .models import Payment, PaymentDetail, AccountAccount, Journal
from purchases.models import PurchaseInvoice
from core.models import Currency
from customers.models import Customer
from suppliers.models import Supplier
from users.models import UserRole

def get_next_id(model_class, field_name):
    result = model_class.objects.annotate(
        id_int = Cast(field_name, IntegerField())
    ).aggregate(max_val=Max('id_int'))

    last_id = result.get('max_val')
    next_number = (last_id + 1) if last_id is not None else 1
    return str(next_number).zfill(10)

# funcion nueva:
def convert_amount(amount, from_symbol, to_symbol, rate):
    amount = float(amount)
    if from_symbol == to_symbol:
        return round(amount, 2)

    rate = float(rate or 0)
    if rate <= 0 or rate == 1:
        raise ValueError(
            "El pago esta en una moneda distinta a la de la cuenta: "
            "ingresa el tipo de cambio de la operacion."
        )
    if from_symbol == "ARS" and to_symbol == "USD":
        return round(amount / rate, 2)
    if from_symbol == "USD" and to_symbol == "ARS":
        return round(amount * rate, 2)
    raise ValueError(f"No hay conversion definida de {from_symbol} a {to_symbol}.")

@login_required
def payment_create_view(request):
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__accounting'))['max_permission'] or 0

    if max_permission < 2:
        return redirect('core:dashboard')

    customers = Customer.objects.all().order_by('name')
    suppliers = Supplier.objects.all().order_by('name')
    currencies = Currency.objects.all()

    context = {
        'customers': customers,
        'suppliers': suppliers,
        'currencies': currencies,
    }

    return render(request, 'accounting/payment_form.html', context)

#@csrf_exempt
@require_POST
@transaction.atomic
@login_required
def save_payment(request):
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__accounting'))['max_permission'] or 0

    if max_permission < 2:
        return JsonResponse({'success': False, 'error': 'No tiene permisos para esta accion.'}, status=403)

    try:
        data = json.loads(request.body)
        payment_type = data.get('payment_type')
        details_data = data.get('details', [])

        cust_id = data.get('id_customer')
        supp_id = data.get('id_supplier')

        id_customer = cust_id if cust_id and cust_id.strip() != "" else None
        id_supplier = supp_id if supp_id and supp_id.strip() != "" else None

        exchange_rate = data.get('exchange_rate', 1.0)
        #nuevo:
        entity = (
            Customer.objects.select_related('currency').get(id_customer=id_customer)
            if id_customer else
            Supplier.objects.select_related('currency').get(id_supplier=id_supplier)
        )
        paid_currency = Currency.objects.get(id=data.get('currency_id'))
        account_currency = entity.currency
        try:
            converted_details = [
                convert_amount(d.get('amount'), paid_currency.symbol, account_currency.symbol, exchange_rate)
                for d in details_data
            ]
            if converted_details:
                total_amount = round(sum(converted_details), 2)
            else:
                total_amount = convert_amount(data.get('total_amount'), paid_currency.symbol,
                                              account_currency.symbol, exchange_rate)
        except ValueError as exc:
            return JsonResponse({"success": False, "error": str(exc)}, status=400)

        recent_payment = Payment.objects.filter(
            payment_type=payment_type,
            payment_date=data.get("date"),
            id_customer_id=id_customer,
            id_supplier_id=id_supplier,
            #currency_id=data.get("currency_id"),
            currency_id=account_currency.id,
            #total_amount=data.get("total_amount"),
            total_amount=total_amount,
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
            #currency_id=data.get('currency_id'),
            currency_id=account_currency.id,
            exchange_rate=exchange_rate,
            #total_amount=data.get('total_amount'),
            total_amount=total_amount,
            created_by=request.user
        )

        for index, detail in enumerate(details_data):
            method=detail.get('method')
            #amount=float(detail.get('amount'))
            amount=converted_details[index]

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

@login_required
def get_customer_supplier_balance(request, entity_type, entity_id):
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__accounting'))['max_permission'] or 0

    if max_permission < 1:
        return JsonResponse({'success': False, 'error': 'No tiene permisos para esta accion.'}, status=403)

    account_code = '1100' if entity_type == 'customer' else '2000'
    account = get_object_or_404(AccountAccount, code=account_code)

    filtros = {'id_account': account}
    if entity_type == 'customer':
        obj = get_object_or_404(Customer, id_customer=entity_id)
        # initial = obj.initial_balance or 0
        balance = float(obj.current_balance) #+ float(initial)
    else:
        obj = get_object_or_404(Supplier, id_supplier=entity_id)
        def to_account(amount, from_currency, rate):
            amount = float(amount or 0)
            rate = float(rate or 0)
            if from_currency.pk == obj.currency_id or rate <= 0:
                return amount
            if from_currency.symbol == 'USD' and obj.currency.symbol == 'ARS':
                return amount * rate
            if from_currency.symbol == 'ARS' and obj.currency.symbol == 'USD':
                return amount / rate
            return amount

        balance = 0.0
        for inv in PurchaseInvoice.objects.filter(id_purchase_order__id_supplier=obj).select_related(
                'currency_invoice', 'id_purchase_order'):
            balance += to_account(inv.total_amount, inv.currency_invoice, inv.id_purchase_order.exchange_rate)
        for pay in Payment.objects.filter(id_supplier=obj, payment_type='Supplier').select_related('currency'):
            balance -= to_account(pay.total_amount, pay.currency, pay.exchange_rate)

        #debits = PurchaseInvoice.objects.filter(id_purchase_order__id_supplier=obj).aggregate(total=Sum('total_amount'))['total'] or 0
        #credits = Payment.objects.filter(id_supplier=obj, payment_type='Supplier').aggregate(total=Sum('total_amount'))['total'] or 0
        #balance = float(debits) - float(credits)

    return JsonResponse({
        'success': True,
        'balance': balance,
        'currency_id': obj.currency.id if obj.currency else 1,
        'currency_symbol': obj.currency.symbol if obj.currency else "$"
    })