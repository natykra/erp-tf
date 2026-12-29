import os
import django
from dotenv import load_dotenv

load_dotenv()

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import (
    ApplicationBuilder,
    ContextTypes,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters
)

from asgiref.sync import sync_to_async

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'erp_og.settings')
django.setup()

from django.db import models, transaction
from django.db.models import Max, IntegerField, Q
from django.db.models.functions import Cast
from django.contrib.auth import get_user_model
from django.utils import timezone
from core.models import Currency
from materials.models import Material
from inventory.models import Stock, InventoryStatus
from accounting.models import Payment, PaymentDetail, AccountAccount, Journal
from customers.models import Customer
from suppliers.models import Supplier

User = get_user_model()

TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')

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

def get_next_id(model_class, field_name):
    result = model_class.objects.annotate(
        id_int = Cast(field_name, IntegerField())
    ).aggregate(max_val=Max('id_int'))
    last_id = result.get('max_val')
    next_number = (last_id + 1) if last_id is not None else 1
    return str(next_number).zfill(10)

@sync_to_async
def buscar_usuario_por_telegram_id(tid):
    return User.objects.filter(telegram_id=tid).first()

@sync_to_async
def vincular_usuario_por_telefono(phone, tid):
    clean_phone = phone.replace('+', '')
    user = User.objects.filter(phone__icontains=clean_phone).first()
    if user:
        user.telegram_id = tid
        user.save()
    return user

@sync_to_async
def buscar_entidades_reales(tipo, termino):
    if tipo == 'cliente':
        return list(Customer.objects.filter(name__icontains=termino)[:5])
    else:
        return list(Supplier.objects.filter(name__icontains=termino)[:5])

@sync_to_async
def moneda_de_cuenta(tipo, entidad_id):
    if tipo == 'cliente':
        return Customer.objects.get(id_customer=entidad_id).currency.symbol
    return Supplier.objects.get(id_supplier=entidad_id).currency.symbol

@sync_to_async
def buscar_stock_material(termino_busqueda):
    """Busca stock actual de materiales"""
    materiales = Material.objects.filter(
        Q(name__icontains=termino_busqueda) |
        Q(id_material__icontains=termino_busqueda)
    )

    resultados = []
    for m in materiales:
        # último saldo de CADA estado (las fotos de Stock solo existen los días con movimiento)
        detalle_stock = ""
        total_qty = 0
        hay = False
        for st in InventoryStatus.objects.order_by('pk'):
            s = Stock.objects.filter(id_material=m, inventory_status=st).order_by('-date').first()
            if not s:
                continue
            hay = True
            detalle_stock += f"  - {st.name}: {s.quantity}\n"
            if st.code == 'ON_HAND':
                total_qty = s.quantity
        if not hay:
            continue

        resultados.append({
            'id': m.id_material,
            'nombre': m.name,
            'total': total_qty,
            'detalle': detalle_stock
        })
    return resultados

@sync_to_async
def registrar_pago_db(datos, user):
    try:
        with transaction.atomic():
            next_id = get_next_id(Payment, 'id_payment')
            es_cliente = datos['tipo_entidad'] == 'cliente'
            monto = float(datos['monto'])
            metodo = datos['metodo']
            exchange_rate = float(datos.get('exchange_rate', 1.0))

            moneda_obj = Currency.objects.get(symbol=datos['moneda'])
            entidad_obj = Customer.objects.get(id_customer=datos['entidad_id']) if es_cliente else Supplier.objects.get(id_supplier=datos['entidad_id'])

            monto = convert_amount(monto, moneda_obj.symbol, entidad_obj.currency.symbol, exchange_rate)
            moneda_obj = entidad_obj.currency

            payment = Payment.objects.create(
                id_payment=next_id,
                payment_type='Customer' if es_cliente else 'Supplier',
                payment_date=timezone.now().date(),
                id_customer=entidad_obj if es_cliente else None,
                id_supplier=entidad_obj if not es_cliente else None,
                currency=moneda_obj,
                exchange_rate=exchange_rate,
                total_amount=monto,
                created_by=user
            )

            # Cuentas según views.py
            if es_cliente:
                acc_credit = AccountAccount.objects.get(code='1100')
                acc_debit_code = {'efectivo': '1000', 'transferencia': '1001', 'cheque': '1002'}.get(metodo, '1000')
                acc_debit = AccountAccount.objects.get(code=acc_debit_code)
            else:
                acc_debit = AccountAccount.objects.get(code='2000')
                acc_credit_code = {'efectivo': '1000', 'transferencia': '1001', 'cheque': '1002'}.get(metodo, '1000')
                acc_credit = AccountAccount.objects.get(code=acc_credit_code)

            PaymentDetail.objects.create(
                payment=payment, method=metodo.capitalize(), amount=monto,
                bank=datos.get('check_bank') or datos.get('transfer_bank'),
                serial_number=datos.get('check_number'), due_date=datos.get('check_date')
            )

            ref = f"PAY - {payment.payment_type} - {metodo.upper()} - {next_id}"
            Journal.objects.create(id_journal=f"PAY-{next_id}-D1", group_journal=next_id, reference=ref, id_account=acc_debit, debit=monto, credit=0, currency=moneda_obj, created_by=user)
            Journal.objects.create(id_journal=f"PAY-{next_id}-C1", group_journal=next_id, reference=ref, id_account=acc_credit, debit=0, credit=monto, currency=moneda_obj, created_by=user)
            return True, next_id
    except Exception as e:
        return False, str(e)

# --- BOT LOGIC ---

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == 'stock':
        context.user_data['esperando_busqueda'] = 'stock'
        await query.edit_message_text("🔍 Escribe el nombre o código del material:")
    elif data == 'pago':
        kbd = [[InlineKeyboardButton("👤 Cliente", callback_data='pago_cliente')], [InlineKeyboardButton("🚚 Proveedor", callback_data='pago_proveedor')]]
        await query.edit_message_text("¿Tipo de pago?", reply_markup=InlineKeyboardMarkup(kbd))
    elif data in ['pago_cliente', 'pago_proveedor']:
        context.user_data['tipo_entidad'] = 'cliente' if data == 'pago_cliente' else 'proveedor'
        context.user_data['esperando_busqueda'] = 'entidad_pago'
        await query.edit_message_text(f"🔎 Nombre del {context.user_data['tipo_entidad']}:")
    elif data.startswith('sel_ent_'):
        partes = data.split('_')
        context.user_data['entidad_id'] = partes[3]
        context.user_data['nombre_entidad'] = partes[4]
        context.user_data['moneda_cuenta'] = await moneda_de_cuenta(context.user_data['tipo_entidad'], partes[3])
        context.user_data['esperando_busqueda'] = 'monto_pago'
        await query.edit_message_text(f"✅ {partes[4]}\n💸 Monto:")
    elif data.startswith('curr_'):
        moneda = data.split('_')[-1]
        context.user_data['moneda'] = moneda

        if moneda != context.user_data.get('moneda_cuenta'):
        #if moneda == 'USD':
            context.user_data['esperando_busqueda'] = 'cotizacion_pago'
            await query.edit_message_text(f"💱 **Moneda {moneda} seleccionada** (la cuenta está en {context.user_data.get('moneda_cuenta')}).\nIngresa la cotización (pesos por dólar, ej: 1050.50):")
            #await query.edit_message_text("💱 **Moneda USD seleccionada.**\nIngresa la cotización (ej: 1050.50):")
        else:

            context.user_data['exchange_rate'] = 1.0
            context.user_data['esperando_busqueda'] = None # Limpiamos por las dudas
            kbd = [[InlineKeyboardButton("💵 Efectivo", callback_data='meth_efectivo')],
                   [InlineKeyboardButton("🏦 Transferencia", callback_data='meth_transferencia')],
                   [InlineKeyboardButton("✍️ Cheque", callback_data='meth_cheque')]]
            await query.edit_message_text("Selecciona el método de pago:", reply_markup=InlineKeyboardMarkup(kbd))
    elif data.startswith('meth_'):
        context.user_data['metodo'] = data.split('_')[-1]
        if context.user_data['metodo'] == 'efectivo': await mostrar_resumen(query, context)
        elif context.user_data['metodo'] == 'transferencia':
            context.user_data['esperando_busqueda'] = 'datos_transferencia'
            await query.edit_message_text("🏦 Banco:")
        else:
            context.user_data['esperando_busqueda'] = 'datos_cheque'
            context.user_data['paso_cheque'] = 1
            await query.edit_message_text("🏦 Banco del Cheque:")
    elif data == 'conf_pago_si':
        await query.edit_message_text("⏳ Registrando...")
        user = await buscar_usuario_por_telegram_id(update.effective_user.id)
        exito, res = await registrar_pago_db(context.user_data, user)
        await query.message.reply_text(f"✅ ¡Éxito! ID: {res}" if exito else f"❌ Error: {res}")
        context.user_data.clear()

async def manejar_texto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    estado = context.user_data.get('esperando_busqueda')
    texto = update.message.text

    if estado == 'stock':
        resultados = await buscar_stock_material(texto)
        if resultados:
            for r in resultados:
                await update.message.reply_text(f"📦 *{r['nombre']}* ({r['id']})\nTotal: {r['total']}\n{r['detalle']}", parse_mode='Markdown')
        else: await update.message.reply_text("❌ No encontrado.")
        context.user_data['esperando_busqueda'] = None
    elif estado == 'entidad_pago':
        tipo = context.user_data['tipo_entidad']
        ents = await buscar_entidades_reales(tipo, texto)
        if ents:
            kbd = [[InlineKeyboardButton(e.name, callback_data=f"sel_ent_{tipo}_{e.id_customer if tipo=='cliente' else e.id_supplier}_{e.name}")] for e in ents]
            await update.message.reply_text("Resultados:", reply_markup=InlineKeyboardMarkup(kbd))
        else: await update.message.reply_text("❌ No encontrado.")
    elif estado == 'cotizacion_pago':
        try:
            cotizacion = texto.replace(',', '.')
            context.user_data['exchange_rate'] = float(cotizacion)
            context.user_data['esperando_busqueda'] = None

            # Una vez recibida la cotización, mostramos los métodos de pago
            kbd = [[InlineKeyboardButton("💵 Efectivo", callback_data='meth_efectivo')],
                   [InlineKeyboardButton("🏦 Transferencia", callback_data='meth_transferencia')],
                   [InlineKeyboardButton("✍️ Cheque", callback_data='meth_cheque')]]
            await update.message.reply_text(f"✅ Cotización establecida en: {cotizacion}\nSelecciona el método de pago:",
                                            reply_markup=InlineKeyboardMarkup(kbd))
        except ValueError:
            await update.message.reply_text("⚠️ Por favor, ingresa un número válido para la cotización.")
    elif estado == 'monto_pago':
        context.user_data['monto'] = texto
        kbd = [[InlineKeyboardButton("ARS", callback_data='curr_ARS')], [InlineKeyboardButton("USD", callback_data='curr_USD')]]
        await update.message.reply_text("Moneda:", reply_markup=InlineKeyboardMarkup(kbd))
        context.user_data['esperando_busqueda'] = None
    elif estado in ['datos_transferencia', 'datos_cheque']:
        # Lógica de captura de datos de pago (banco, serie, fecha) igual que antes...
        if estado == 'datos_transferencia':
            context.user_data['transfer_bank'] = texto
            context.user_data['esperando_busqueda'] = None
            await mostrar_resumen(update, context)
        else:
            p = context.user_data.get('paso_cheque', 1)
            if p == 1:
                context.user_data['check_bank'] = texto
                context.user_data['paso_cheque'] = 2
                await update.message.reply_text("🔢 Nº Serie:")
            elif p == 2:
                context.user_data['check_number'] = texto
                context.user_data['paso_cheque'] = 3
                await update.message.reply_text("📅 Fecha (DD/MM/AAAA):")
            elif p == 3:
                context.user_data['check_date'] = texto
                context.user_data['esperando_busqueda'] = None
                await mostrar_resumen(update, context)
    else: await start(update, context)

async def mostrar_resumen(u_q, context):
    d = context.user_data
    res = (f"📝 **RESUMEN**\n"
           f"👤 {d['nombre_entidad']}\n"
           f"💰 {d['monto']} {d['moneda']}\n"
           f"💱 FX: {d.get('exchange_rate', 1.0)}\n"
           f"💳 {d['metodo'].capitalize()}")

    kbd = [[InlineKeyboardButton("✅ Confirmar", callback_data='conf_pago_si')],
           [InlineKeyboardButton("❌ Cancelar", callback_data='pago')]]

    if hasattr(u_q, 'edit_message_text'):
        await u_q.edit_message_text(res, reply_markup=InlineKeyboardMarkup(kbd))
    else:
        await u_q.message.reply_text(res, reply_markup=InlineKeyboardMarkup(kbd))

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = await buscar_usuario_por_telegram_id(update.effective_user.id)
    if user:
        kbd = [[InlineKeyboardButton("💰 Registrar Pago", callback_data='pago')], [InlineKeyboardButton("📦 Stock", callback_data='stock')]]
        await update.message.reply_text("✅ ERP Online", reply_markup=InlineKeyboardMarkup(kbd))
    else:
        btn = [[KeyboardButton("📲 Compartir Contacto", request_contact=True)]]
        await update.message.reply_text("🔒 Identifícate:", reply_markup=ReplyKeyboardMarkup(btn, resize_keyboard=True))

async def handle_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await vincular_usuario_por_telefono(update.message.contact.phone_number, update.effective_user.id)
    if u: await start(update, context)

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(MessageHandler(filters.CONTACT, handle_contact))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), manejar_texto))
    print("Bot 🚀")
    app.run_polling()