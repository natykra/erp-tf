import csv
import io
import re
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import models
from django.db.models import Case, IntegerField, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.models import Status
from inventory.models import Stock
from users.models import UserRole
from .forms import CsvUploadForm, MaterialForm
from .models import Linea, Material, MaterialType


# Create your views here.
@login_required
def materials_list(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__materials'))['max_permission'] or 0

    if max_permission == 0:
        return redirect('dashboard')
    
    latest_stock = Stock.objects.filter(
        id_material = OuterRef('pk')
    ).order_by('-date')

    materials_list = Material.objects.annotate(
        current_stock = Coalesce(Subquery(latest_stock.values('quantity')[:1]),0)
    ).select_related('linea', 'status').all()

    id_material = request.GET.get('id_material')
    linea = request.GET.get('linea')
    name = request.GET.get('name')
    
    status_filter = request.GET.get('status')
    if status_filter is None and not request.GET:
        status_filter = 'Activo'
    if status_filter:
        one_month_ago = timezone.now() - timedelta(days=30)
        if status_filter == 'Activo':
            materials_list = materials_list.filter(
                status__name= 'Activo'
            ).filter(
                Q(current_stock__gt=0) | Q(created_at__gte=one_month_ago)
            )
        elif status_filter == 'Inactivo':
            materials_list = materials_list.filter(
                Q(status__name='Inactivo') |
                (Q(status__name='Activo') & Q(current_stock__lte=0) & Q(created_at__lt=one_month_ago))
            )

    if id_material:
        materials_list = materials_list.filter(id_material__icontains=id_material)
    if linea:
        try:
            linea_obj = Linea.objects.get(name__iexact=linea)
            materials_list = materials_list.filter(linea=linea_obj)
        except Linea.DoesNotExist:
            materials_list = materials_list.none()
    if name:
        materials_list = materials_list.filter(name__icontains=name)
    
    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="materials.csv"'

        response.write('\ufeff'.encode('utf-8'))
        writer = csv.writer(response)

        writer.writerow(['ID Material','Linea', 'Name','Description','Type','Status','Created_By','Created_At','Udpated_At'])

        for material in materials_list:
            writer.writerow([
                material.id_material,
                material.linea,
                material.name,
                material.description,
                material.material_type,
                material.status,
                material.created_by.username if material.created_by else 'N/A',
                material.created_at.strftime('%Y-%m-%d %H:%M:%S'),
                material.updated_at.strftime('%Y-%m-%d %H:%M:%S'),
            ])
        return response
            

    paginator = Paginator(materials_list,10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    try:
        all_statuses = Status.objects.all().order_by('name')
    except NameError:
        all_statuses = []

    try:
        all_lineas = Linea.objects.all().order_by('name')
    except NameError:
        all_lineas = []

    context = {
        'page_obj': page_obj,
        'all_statuses': all_statuses,
        'all_lineas': all_lineas,
        'permissions': {'materials': max_permission},
        'current_status' : status_filter
    }  

    return render(request, 'materials/materials_list.html', context)

@login_required
def material_create(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__materials'))['max_permission'] or 0

    if max_permission == 1:
        return redirect('materials')
    if max_permission == 0:
        return redirect('dashboard')
    
    if request.method == 'POST':
        form = MaterialForm(request.POST)
        if form.is_valid():

            material = form.save(commit=False)
            material.created_by = request.user
            material.save()

            messages.success(request, f'¡Producto creado con éxito! ID asignado: {material.id_material}')

            return redirect('materials:material_create')
    else:
        form = MaterialForm()

    return render (request, 'materials/material_form.html', {'form': form})
    
@login_required
def material_edit(request,pk):

    material = get_object_or_404(Material,pk=pk)

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__materials'))['max_permission'] or 0

    if max_permission == 1:
        return redirect('materials')
    if max_permission == 0:
        return redirect('dashboard')
    
    if request.method == 'POST':
        form = MaterialForm(request.POST, instance=material)
        if form.is_valid():
            form.save()
            return redirect('materials:materials_list')
    else:
        form = MaterialForm(instance=material)

    context = {
        'form':form,
        'material': material, 
    }

    return render(request, 'materials/material_form.html', context)

@login_required
def material_delete(request,pk):
    
    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__materials'))['max_permission'] or 0

    if max_permission > 2:
        return redirect('materials:materials_list')
    
    material = get_object_or_404(Material,pk=pk)

    if request.method == 'POST':
        material.delete()
        return redirect('materials:materials_list')
    
    return redirect('materials:materials_list')

@login_required
def material_bulk_create(request):

    max_permission = UserRole.objects.filter(user_id=request.user).aggregate(max_permission=models.Max('role__materials'))['max_permission'] or 0

    if max_permission < 2:
        return redirect('materials:material_list')

    if request.method == 'POST':
        form = CsvUploadForm(request.POST, request.FILES)
        if form.is_valid():
            csv_file = request.FILES['csv_file']

            status_map = {s.name.strip().lower(): s for s in Status.objects.all()}
            linea_map = {l.name.strip().lower(): l for l in Linea.objects.all()}
            mt_map = {mt.name.strip().lower(): mt for mt in MaterialType.objects.all()}
            
            try:
                data_set = csv_file.read().decode('UTF-8')
            except UnicodeDecodeError:
                csv_file.seek(0)
                data_set = csv_file.read().decode('ISO-8859-1')
                
            io_string = io.StringIO(data_set)

            first_line = io_string.readline()
            dialect = ';' if ';' in first_line else ','
            io_string.seek(0)

            reader = csv.DictReader(io_string, delimiter=dialect)

            if reader.fieldnames:
                reader.fieldnames = [fn.strip().lower().replace('\ufeff', '') for fn in reader.fieldnames]

            materials_to_create = []
            successful_records = []
            error_records = []
            last_numbers_by_prefix = {}

            for i, row in enumerate(reader):
                row_number = i + 2
                form_data = {k: v.strip() if v else '' for k, v in row.items()}

                l_val = form_data.get('linea', '').lower()
                linea_obj = linea_map.get(l_val)

                if linea_obj:
                    form_data['linea'] = linea_obj.pk 
                else:
                    error_records.append({
                        'row': row_number,
                        'data': row,
                        'errors': {'linea': f'La Linea "{l_val}" NO encontrada.'}
                    })
                    continue

                mt_val = form_data.get('material_type', '').lower()
                mt_obj = mt_map.get(mt_val) 
                if mt_obj:
                    form_data['material_type'] = mt_obj.pk
                else:
                    form_data['material_type'] = ''
                
                notify_val = form_data.get('notify_low_stock', '').lower()
                form_data['notify_low_stock'] = notify_val in ['si','yes','true','1','s','y']

                threshold_val = form_data.get('min_stock_threshold', '0')
                try:
                    form_data['min_stock_threshold'] = int(threshold_val) if threshold_val else 0
                except ValueError:
                    form_data['min_stock_threshold'] = 0

                s_val = form_data.get('status', '').lower()
                status_obj = status_map.get(s_val)
                if status_obj:
                    form_data['status'] = status_obj.pk
                else:
                    error_records.append({'row': row_number, 'data': row, 'errors': {'status': f'Estado "{s_val}" no válido.'}})
                    continue

                m_form = MaterialForm(form_data)
                if m_form.is_valid():
                    material = m_form.save(commit=False)
                    material.created_by = request.user
                    material.linea = linea_obj
                    material.status = status_obj
                    material.material_type = mt_obj
                    material.notify_low_stock = m_form.cleaned_data['notify_low_stock']
                    material.min_stock_threshold = m_form.cleaned_data['min_stock_threshold']

                    prefix_str = linea_obj.symbol.strip().upper() 
                    prefix = f"{prefix_str}-"
                    
                    if prefix not in last_numbers_by_prefix:
                        last_mat = Material.objects.filter(id_material__startswith=prefix).order_by('id_material').last()
                        if last_mat:
                            try:
                                last_numbers_by_prefix[prefix] = int(last_mat.id_material.split('-')[-1])
                            except (ValueError, IndexError):
                                last_numbers_by_prefix[prefix] = 0
                        else:
                            last_numbers_by_prefix[prefix] = 0
                    
                    last_numbers_by_prefix[prefix] += 1
                    material.id_material = f"{prefix}{last_numbers_by_prefix[prefix]:03d}"
                    
                    materials_to_create.append(material)
                    successful_records.append({'row': row_number, 'data': form_data})
                else:
                    error_records.append({
                        'row': row_number,
                        'data': form_data,
                        'errors': {f: ', '.join(e) for f, e in m_form.errors.items()}
                    })

            if materials_to_create:
                Material.objects.bulk_create(materials_to_create)
                messages.success(request, f'Se crearon {len(materials_to_create)} productos exitosamente.')

            return render(request, 'materials/material_bulk_upload.html', {
                'form': form,
                'report_generated': True,
                'successful_count': len(successful_records),
                'error_count': len(error_records),
                'error_records': error_records
            })

    else:
        form = CsvUploadForm()
    
    return render(request, 'materials/material_bulk_upload.html', {'form': form})

@login_required
def download_template_materials(request):

    header_fields = ['linea', 'name', 'description', 'material_type', 'notify_low_stock', 'min_stock_threshold','status']
    
    response = HttpResponse(content_type = 'text/csv')
    response['Content-Disposition'] = 'attachment; filename="producto_template.csv"'

    response.write('\ufeff'.encode('utf-8'))

    writer = csv.writer(response, delimiter=';')
    writer.writerow(header_fields)
    writer.writerow([
        'Inyectado Eco',
        'Inyectado Economico',
        'Descripcion Prubea',
        'Inyectado',
        'Si',
        '200',
        'Activo'
    ])

    return response
