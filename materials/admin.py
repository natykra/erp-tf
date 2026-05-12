from django.contrib import admin
from .models import Linea, MaterialType

@admin.register(Linea)
class LineaAdmin(admin.ModelAdmin):
   list_display = ('name', )

@admin.register(MaterialType)
class MaterialTypeAdmin(admin.ModelAdmin):
  list_display = ('name', )
