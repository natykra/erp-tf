from django.contrib import admin
from .models import Status, Country, Currency, ExchangeRate

@admin.register(Status)
class StatusAdmin(admin.ModelAdmin):
   list_display = ('name', )

@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
   list_display = ('name', )

@admin.register(Currency)
class CurrencyAdmin(admin.ModelAdmin):
   list_display = ('name', )

@admin.register(ExchangeRate)
class ExchangeRateAdmin(admin.ModelAdmin):
   list_display = ('currency','date', 'rate' )




