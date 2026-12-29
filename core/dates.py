from datetime import date


def parse_date(value, label="La fecha"):
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip())
    except (ValueError, TypeError):
        raise ValueError(f"{label} es obligatoria o tiene un formato inválido.")


def fmt(d):
    return d.strftime("%d/%m/%Y")