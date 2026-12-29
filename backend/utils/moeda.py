"""Formatação de valores monetários no padrão brasileiro (R$)."""

from decimal import Decimal, InvalidOperation


def formatar_moeda_br(valor, *, vazio: str = "-") -> str:
    """Formata em R$ com separadores brasileiros (ex.: R$ 1.234,56; -R$ 1.234,56)."""
    if valor is None or valor == "":
        return vazio
    if isinstance(valor, str):
        texto = valor.strip().replace("R$", "").replace(" ", "")
        if not texto:
            return vazio
        if "," in texto:
            texto = texto.replace(".", "").replace(",", ".")
        try:
            numero = Decimal(texto)
        except InvalidOperation:
            return valor
    else:
        try:
            numero = Decimal(str(valor))
        except (InvalidOperation, TypeError, ValueError):
            return str(valor)
    if not numero.is_finite():
        return str(valor)
    sinal = "-" if numero < 0 else ""
    texto = f"{abs(numero):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{sinal}R$ {texto}"
