"""Detección por regex de PII española que el modelo no cubre, con validación de dígitos de control."""
import re
import unicodedata

DNI_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"


def valid_dni(s):
    s = s.upper().replace("-", "").replace(" ", "")
    num = s[:-1].replace("X", "0", 1).replace("Y", "1", 1).replace("Z", "2", 1) if s[0] in "XYZ" else s[:-1]
    return num.isdigit() and DNI_LETTERS[int(num) % 23] == s[-1]


def valid_iban(s):
    s = re.sub(r"\s|-", "", s).upper()
    n = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(n) % 97 == 1


def valid_luhn(s):
    d = [int(c) for c in re.sub(r"\D", "", s)][::-1]
    return sum(x if i % 2 == 0 else (x * 2 - 9 if x > 4 else x * 2) for i, x in enumerate(d)) % 10 == 0


def valid_nss(s):
    d = re.sub(r"\D", "", s)
    return len(d) == 12 and int(d[:10]) % 97 == int(d[10:])


# (tipo, patrón, validador)
RULES = [
    ("DNI_NIE", r"\b[XYZxyz]?-?\d{7,8}[ -]?[A-Za-z]\b", valid_dni),
    ("IBAN", r"\b[A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]{4}){3,7}(?:[ -]?[A-Z0-9]{1,4})?\b", valid_iban),
    ("TARJETA", r"\b(?:\d{4}[ -]?){3}\d{1,4}\b", valid_luhn),
    ("NSS", r"\b\d{2}[ /-]?\d{8}[ /-]?\d{2}\b", valid_nss),
    ("CIF", r"\b[ABCDEFGHJNPQRSUVW]-?\d{7}-?[0-9A-J]\b", None),
    ("TELEFONO", r"(?<![\w+])(?:\+34[ -]?)?[6789](?:[ -]?\d){8}\b", None),
    ("EMAIL", r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b", None),
    ("MATRICULA", r"\b\d{4}[ -]?[BCDFGHJKLMNPRSTVWXYZ]{3}\b", None),
]
RULES = [(t, re.compile(p), v) for t, p, v in RULES]


# Respaldo para nombres sueltos que el modelo no ve ("Inés", "Lucía"). Sin tildes y en minúscula.
# Fuera los que también son palabras comunes (rosa, pilar, mercedes, luz, sol, paz, victoria, angel, domingo...).
NAMES = set("""
antonio jose manuel francisco david juan javier daniel carlos jesus alejandro miguel rafael pablo pedro sergio
fernando jorge alberto luis alvaro adrian diego raul ivan ruben enrique oscar ramon andres vicente joaquin mario
marcos hugo santiago eduardo victor roberto jaime ignacio alfonso ricardo emilio julian mateo martin nicolas
gonzalo lucas guillermo rodrigo agustin tomas gabriel cristian samuel joel aitor inigo unai asier jon xabier
jordi josep marc pau oriol xavier albert gerard arnau pol eric iker gorka mikel borja hector ismael felipe lorenzo
julio cesar gregorio rafa paco pepe nacho manolo txema chema quique
maria carmen ana isabel laura cristina marta lucia paula elena sara raquel beatriz patricia silvia nuria monica
andrea irene rocio julia alicia susana sonia yolanda natalia claudia ines eva noelia veronica lorena carla miriam
marina sandra nerea alba angela emma valeria daniela sofia martina olga montserrat montse begona ainhoa amaia
leire maite idoia itziar nekane miren arantxa garbine teresa josefa francisca antonia juana manuela inmaculada
margarita rosario encarna lidia diana adriana ruth ester esther celia aurora nieves ariadna judith gemma anna
merce neus nuria lourdes macarena virginia almudena araceli belen carolina eugenia fatima irene jimena lola
""".split()) - {"alba", "aurora", "nieves", "cesar"}


def strip_accents(s):
    return "".join(unicodedata.normalize("NFD", ch)[0] for ch in s)


# Apellidos tras el nombre: palabras con mayúscula inicial, con partículas de/del/la/los entre medias
SURNAMES = re.compile(r"(?:[ \t]+(?:(?:de|del|la|los)[ \t]+)*[A-ZÁÉÍÓÚÑÜ]\w+)*")


def names(text):
    out = []
    for m in re.finditer(r"\w+", text):
        w = m.group()
        if w[0].isupper() and strip_accents(w).lower() in NAMES:
            end = m.end() + len(SURNAMES.match(text, m.end()).group())
            out.append({"start": m.start(), "end": end, "type": "PERSONA", "text": text[m.start():end], "score": 1.0, "source": "lista"})
    return out


def detect(text):
    out = names(text)
    for typ, rx, check in RULES:
        for m in rx.finditer(text):
            if check is None or check(m.group()):
                out.append({"start": m.start(), "end": m.end(), "type": typ, "text": m.group(), "score": 1.0, "source": "regex"})
    return out


if __name__ == "__main__":
    assert valid_dni("12345678Z") and not valid_dni("12345678A")
    assert valid_dni("X1234567L")
    assert valid_iban("ES91 2100 0418 4502 0005 1332") and not valid_iban("ES91 2100 0418 4502 0005 1333")
    assert valid_luhn("4111 1111 1111 1111") and not valid_luhn("4111 1111 1111 1112")
    found = {e["type"] for e in detect("DNI 12345678Z, IBAN ES9121000418450200051332, tel 612 345 678, mail a@b.es, coche 1234 BCD")}
    assert found == {"DNI_NIE", "IBAN", "TELEFONO", "EMAIL", "MATRICULA"}, found
    assert not detect("pedido 12345678A")  # DNI con letra incorrecta no cuenta
    assert [e["text"] for e in names("Gracias, Inés. Firma: Lucía de la Fuente Ruiz, y Pedro")] == ["Inés", "Lucía de la Fuente Ruiz", "Pedro"]
    assert not names("color rosa, una victoria, el ángel")
    print("ok")
