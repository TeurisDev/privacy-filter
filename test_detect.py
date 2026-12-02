"""Batería de pruebas de detección contra el servidor en marcha (python test_detect.py [url]).

Cada caso: texto, lo que debe marcarse (valor, tipo) y lo que NO debe marcarse.
"""
import json
import sys
import urllib.request

URL = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000") + "/api/detect"

CASES = [
    ("Llamar a Javier Romero al 91 234 56 78 o al +34 655 12 34 56.",
     [("Javier Romero", "PERSONA"), ("91 234 56 78", "TELEFONO"), ("+34 655 12 34 56", "TELEFONO")], []),
    ("DNI: 12345678-Z. NIE Y-1234567-X. Pedido 87654321A.",
     [("12345678-Z", "DNI_NIE"), ("Y-1234567-X", "DNI_NIE")], ["87654321A"]),
    ("Transferir a ES91-2100-0418-4502-0005-1332 o es9121000418450200051332.",
     [("ES91-2100-0418-4502-0005-1332", "IBAN")], []),
    ("Tarjeta 4111-1111-1111-1111, caduca 12/27. Factura FAC-2026-00341 por 1.234,56 €.",
     [("4111-1111-1111-1111", "TARJETA")], ["FAC-2026-00341", "1.234,56"]),
    ("Vive en C/ Alcalá 120, 4º izq., 28009 Madrid.",
     [("Alcalá 120", "DIRECCION")], []),
    ("ENVIAR A: ROSA MARÍA DELGADO PEÑA, mail rosa.delgado@ejemplo.es",
     [("ROSA MARÍA DELGADO PEÑA", "PERSONA"), ("rosa.delgado@ejemplo.es", "EMAIL")], []),
    ("La reunión es a las 10:30 en la sala 3. El ticket INC-20345 sigue abierto al 85 %.",
     [], ["10:30", "INC-20345", "85"]),
    ("Contraseña del wifi: Verano2026!  Usuario: jlopez  Password: hT7#kP2q",
     [("Verano2026!", "SECRETO"), ("hT7#kP2q", "SECRETO")], []),
    ("Fecha de nacimiento: 03/11/1979. Alta en la empresa el 1 de septiembre.",
     [("03/11/1979", "FECHA")], []),
    ("Empresa: Talleres García Hermanos S.L. (CIF B-12345678), pedido nº 4500012345.",
     [("B-12345678", "CIF")], ["4500012345"]),
    ("Afiliación SS 28/12345678/40. Vehículo 1234-BCD.",
     [("28/12345678/40", "NSS"), ("1234-BCD", "MATRICULA")], []),
    ("Perfil en https://www.linkedin.com/in/marta-solis-ruiz y web corporativa https://www.ejemplo.com",
     [("linkedin.com/in/marta-solis-ruiz", "URL")], []),
    ("Hola Pablo, ¿puedes revisar el contrato de Inés? Gracias, Lucía.",
     [("Pablo", "PERSONA"), ("Inés", "PERSONA"), ("Lucía", "PERSONA")], []),
    ("El producto REF-88213 cuesta 49,90 € y llega en 3-5 días laborables. Código postal de envío 08001.",
     [], ["REF-88213", "49,90", "3-5"]),
    ("Cuando Marta Gil llame, pásale con recepción.",
     [("Marta Gil", "PERSONA")], ["llame"]),
    ("Si Andrés Molina pregunta, dile que vuelva mañana.",
     [("Andrés Molina", "PERSONA")], ["pregunta"]),
    ("PD: el número de pedido es 12345678A.",
     [], ["12345678A"]),
    ("Hola María, soy Íñigo. Ayer vi a Begoña y a Jesús en la oficina.",
     [("María", "PERSONA"), ("Íñigo", "PERSONA"), ("Begoña", "PERSONA"), ("Jesús", "PERSONA")], ["oficina"]),
    ("Firmado: JOSÉ ANTONIO NÚÑEZ, DNI 12345678Z",
     [("JOSÉ ANTONIO NÚÑEZ", "PERSONA"), ("12345678Z", "DNI_NIE")], []),
    ("El logo va en color rosa sobre fondo blanco. Fue una victoria del equipo comercial.",
     [], ["rosa", "victoria", "blanco"]),
    ("Nos vemos el lunes en la sede de Valencia para revisar el presupuesto P-2026-118.",
     [], ["P-2026-118"]),
    ("Gracias, Lucía.",
     [("Lucía", "PERSONA")], []),
    ("Vive en Avenida de la Constitución 45, 3ºB, 41001 Sevilla. Nació el 14 de febrero de 1987.\nUn saludo,\nAna\nPD: el número de pedido es 12345678A.",
     [("Constitución 45", "DIRECCION"), ("14 de febrero de 1987", "FECHA"), ("Ana", "PERSONA")], ["Nació", "PD", "12345678A"]),
    ("El envío tarda 48 horas, tiene un descuento del 20 % y cuesta 15 € más IVA. Garantía de 2 años.",
     [], ["48 horas", "20 %", "15 €", "2 años"]),
    ("Se llama Sergio Navarro Iglesias, con DNI 87654321X, y empieza el lunes 3 de noviembre. Nació el 22/07/1994 en Zaragoza.\n"
     "Su pareja, Nadia Benali (NIE Z1234567R), figura como contacto de emergencia.\nUn abrazo,\nJavi",
     [("Sergio Navarro Iglesias", "PERSONA"), ("87654321X", "DNI_NIE"), ("22/07/1994", "FECHA"),
      ("Nadia Benali", "PERSONA"), ("Z1234567R", "DNI_NIE"), ("Javi", "PERSONA")], ["Nació"]),
    ("Hola Marisa, se llama Sergio Navarro Iglesias, con DNI 87654321X. Nació el 22/07/1994.\n"
     "Cuenta: ES79 2100 0813 6101 2345 6789. Móvil: 678 901 234 / email: sergio.navarro94@ejemplo.es\n"
     "La contraseña provisional es Logist!2026. El albarán nº 77801234 llegó ayer.\nUn abrazo,\nJavi",
     [("Marisa", "PERSONA"), ("Sergio Navarro Iglesias", "PERSONA"), ("Javi", "PERSONA"), ("Logist!2026", "SECRETO")],
     ["Nació", "Móvil", "El albarán", "77801234"]),
    ("Saludos,\nEl CEO y RRHH revisarán lo de Raúl Ortega mañana.",
     [("Raúl Ortega", "PERSONA")], ["CEO", "RRHH"]),
    ("Contacto: Elena Vidal Soler (elena.vidal@ejemplo.es), móvil 699887766.",
     [("Elena Vidal Soler", "PERSONA"), ("elena.vidal@ejemplo.es", "EMAIL"), ("699887766", "TELEFONO")], []),
]


def detect(text):
    req = urllib.request.Request(URL, json.dumps({"text": text}).encode(), {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req))["entities"]


def main():
    misses = wrong = fps = total = 0
    for text, must, must_not in CASES:
        ents = detect(text)
        problems = []
        for value, typ in must:
            total += 1
            hit = [e for e in ents if value in e["text"] or e["text"] in value and len(e["text"]) > 2]
            if not hit:
                misses += 1
                problems.append(f"NO DETECTADO {value!r} ({typ})")
            elif not any(e["type"] == typ for e in hit):
                wrong += 1
                problems.append(f"TIPO {value!r}: {[e['type'] for e in hit]} (esperado {typ})")
        for value in must_not:
            total += 1
            bad = [e for e in ents if value in e["text"]]
            if bad:
                fps += 1
                problems.append(f"FALSO POSITIVO {value!r} -> {bad[0]['type']} ({bad[0]['source']}) en {bad[0]['text']!r}")
        if problems:
            print(ascii(text[:70]))
            for p in problems:
                print("   ", ascii(p))
    # Un texto largo se analiza por trozos: repetido N veces, cada dato debe salir N veces, caiga donde caiga el corte
    base = "Hola, soy Laura Martínez Ruiz, DNI 12345678Z, email laura.martinez@ejemplo.es, móvil 612 345 678. Vive en Calle Mayor 12, 28013 Madrid. "
    for reps in (30, 97):
        total += 1
        texts = [e["text"] for e in detect(base * reps)]
        counts = {v: texts.count(v) for v in ("Laura Martínez Ruiz", "12345678Z", "laura.martinez@ejemplo.es", "612 345 678")}
        if any(n != reps for n in counts.values()):
            misses += 1
            print(f"TEXTO LARGO x{reps}: {counts} (esperado {reps} de cada)".encode("ascii", "replace").decode())
    print(f"\n{total} comprobaciones: {misses} sin detectar, {wrong} tipo erróneo, {fps} falsos positivos".encode("ascii", "replace").decode())
    return misses + wrong + fps


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
