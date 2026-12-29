import re


def get_next_id(model_class, field_name, prefix=None, width=4):
    """
    Próximo número de documento.

    Con `prefix` (ej. 'OC-') mantiene el formato histórico del ERP: OC-0075, VTA-0478, REC-0067.
    Sin `prefix` conserva el comportamiento anterior (número de 10 dígitos).

    Toma el número del FINAL del id existente, así que convive con ids viejos
    (antes Cast(..., Integer) devolvía 0 para 'OC-0061' y reiniciaba la numeración).
    """
    qs = model_class.objects.values_list(field_name, flat=True)
    if prefix:
        qs = qs.filter(**{f"{field_name}__startswith": prefix})
    last = 0
    for value in qs:
        m = re.search(r"(\d+)$", str(value))
        if m:
            last = max(last, int(m.group(1)))
    n = last + 1
    if prefix:
        return f"{prefix}{str(n).zfill(width)}"
    return str(n).zfill(10)


_LINE_PREFIX = {"VTA": "VT"}


def line_id(doc_id, position):
    """
    Id de línea que entra en max_length=10 y respeta el formato histórico:
    OC-0061 -> OC0061-01 ; VTA-0001 -> VT0001-01 ; REC-0001 -> REC0001-01 ; REM-0001 -> REM0001-01
    """
    letters = re.sub(r"[^A-Za-z]", "", str(doc_id))
    digits = re.search(r"(\d+)$", str(doc_id))
    num = digits.group(1) if digits else ""
    return f"{_LINE_PREFIX.get(letters, letters)}{num}-{str(position).zfill(2)}"


def mark_rollback():
    """Marca la transacción actual para rollback (los except que devuelven JsonResponse la 'tragaban')."""
    from django.db import connection, transaction

    if connection.in_atomic_block:
        transaction.set_rollback(True)
